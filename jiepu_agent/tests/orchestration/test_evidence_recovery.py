import copy
import json
from types import SimpleNamespace

import httpx

from macfin.orchestration.llm.reference_validation import reference_issues
from macfin.orchestration.core.schemas import Stage
from macfin.orchestration.llm.shared_context import retry_feedback
from macfin.orchestration.core.node_types import NodeOutput
from test_real_integration import ModelTransport,service,spectrum
from test_branch_repair_v15 import branch_transport
from test_scaffold_definition_recovery import rewrite


def add_bad_reference(answer,payload,cid="mod-bad"):
    bad=copy.deepcopy(answer["candidates"][0]);bad["candidate_id"]=cid
    rule=next(r["evidence_id"] for r in payload["rules"] if r["source"].startswith("skills/"))
    bad["analysis"]=dict(target_id=cid,target_kind="modification",confidence_level="weak",
        uncertainty="Synthetic proposal",supports=[dict(text="Synthetic support",evidence_refs=["call-"+rule[5:]])])
    answer["candidates"].append(bad)
    return rule


def test_reference_issue_locates_field_and_only_suggests_existing_id():
    data=dict(analysis=dict(supports=[dict(evidence_refs=["call-abcdef"])]))
    issues=reference_issues(data,["rule-abcdef"],["rule-abcdef"])
    assert issues==[dict(field_path="$.analysis.supports[0].evidence_refs[0]",reference_id="call-abcdef",
        reason="编号未在本轮可引用列表登记",suggested_id="rule-abcdef")]
    assert data["analysis"]["supports"][0]["evidence_refs"]==["call-abcdef"]
    assert reference_issues(data,[],[])[0]["suggested_id"] is None


def test_optional_rule_request_does_not_fail_a_usable_modification(tmp_path):
    remote=ModelTransport()
    def change(title,payload,answer):
        if title=="ModificationChoice":
            answer["requested_rule_topics"]=[next(t for t in ["position_limits","basic_fragmentation","scaffold_comparison"]
                if t not in payload["context_manifest"].get("requested_topics",[]))]
    run=service(tmp_path,rewrite(remote,change));run.run(spectrum(),run_id="optional-rule")
    attempts=[a for a in run.latest.attempt_history if a.stage_id==Stage.MODIFICATION]
    assert len(attempts)==1 and attempts[0].outcome=="partial"
    assert run.latest.validation_report.selected_structure_ids==("str1",)
    assert any("补充规则" in q.question for q in run.latest.modification_assessment.unresolved)


def test_reference_retry_preserves_good_candidate_and_accepts_incremental_repair(tmp_path):
    count=0
    rule=None

    def change(title,payload,answer):
        nonlocal count,rule
        if title!="ModificationChoice":
            return
        count+=1
        if count==1:
            alternate=answer["candidates"].pop()
            bad_only={"candidates":[alternate]}
            rule=add_bad_reference(bad_only,payload,cid="mod-alt")
            answer["candidates"].append(bad_only["candidates"][-1])
        else:
            assert payload["retained_modifications"][0]["candidate_id"]=="mod1"
            issue=payload["previous_attempt"]["reference_issues"][0]
            assert issue["suggested_id"]==rule and issue["field_path"].endswith("evidence_refs[0]")
            assert payload["previous_attempt"]["reference_repair_candidates"]
            answer["candidates"][0]["analysis"]=dict(target_id="mod-alt",target_kind="modification",
                confidence_level="weak",uncertainty="Synthetic repair",
                supports=[dict(text="Registered evidence",evidence_refs=[rule])])

    run=service(tmp_path,branch_transport(amend=change))
    run.run(spectrum(),run_id="reference-repair")
    attempts=[a for a in run.latest.attempt_history if a.stage_id==Stage.MODIFICATION]
    assert [a.outcome for a in attempts]==["failed","partial"]
    assert attempts[0].errors[0].error_type=="ReferenceValidationError"
    assert {c.candidate_id for c in run.latest.modification_assessment.candidates}=={"mod1","mod-alt"}
    assert set(run.latest.validation_report.selected_structure_ids)=={"str1","str-alt"}


def test_tool_facts_survive_invalid_node_output_and_are_citable_on_retry(tmp_path):
    remote=ModelTransport();run=None;old_call=None;count=0
    def change(title,payload,answer):
        if title=="ModificationChoice" and old_call:
            assert old_call in payload["allowed_evidence_ids"]
            assert any(r["call_id"]==old_call for r in payload["previous_attempt"]["program_outputs"])
            answer["candidates"][0]["analysis"]=dict(target_id="mod1",target_kind="modification",confidence_level="weak",
                uncertainty="Synthetic",supports=[dict(text="Actual previous check",evidence_refs=[old_call])])
    run=service(tmp_path,rewrite(remote,change));original=run.nodes.modification
    def node(state):
        nonlocal count,old_call
        count+=1;out=original(state)
        if count==1:
            old_call=next(r["call_id"] for r in run.runner.records if r["stage"]=="S4" and r["tool"]=="modification_plan_check")
            # Bypass the candidate checker to exercise the executor's final guard.
            return NodeOutput(out.result.model_copy(update=dict(evidence_refs=("invented-reference",))),out.evidence)
        return out
    run.nodes.modification=node
    run.run(spectrum(),run_id="independent-tool-facts")
    attempts=[a for a in run.latest.attempt_history if a.stage_id==Stage.MODIFICATION]
    assert attempts[0].outcome=="invalid_output"
    assert old_call in {e.evidence_id for e in run.latest.evidence_registry}
    assert "invented-reference" not in {e.evidence_id for e in run.latest.evidence_registry}
    assert run.latest.validation_report.selected_structure_ids==("str1",)


def test_later_malformed_retries_cannot_erase_a_passed_checkpoint(tmp_path):
    remote=branch_transport()
    count=0

    def handler(request):
        nonlocal count
        body=json.loads(request.content)
        title=json.loads(body["messages"][0]["content"].split("JSON Schema:\n")[1])["title"]
        if title=="ModificationChoice":
            count+=1
            if count>1:
                return httpx.Response(200,json=dict(choices=[dict(message=dict(content="{malformed"))]))
        return remote(request)

    run=service(tmp_path,handler)
    run.run(spectrum(),run_id="checkpoint-recovery")
    assert count==3 and run.latest.validation_report.selected_structure_ids==("str1",)
    assert run.latest.modification_assessment.attempt_id.endswith(":S4:1")
    assert next(r for r in run.latest.stages if r.stage_id==Stage.MODIFICATION).status=="partial"
    assert any("恢复此前" in e.reason for e in run.latest.events)
    assert not run.latest.excluded_family_ids


def test_invalid_revision_does_not_overwrite_previously_checked_candidate(tmp_path):
    count=0

    def change(title,payload,answer):
        nonlocal count
        if title!="ModificationChoice":
            return
        count+=1
        if count>1:
            revision=copy.deepcopy(answer["candidates"][0])
            revision.update(candidate_id="mod1",scaffold_candidate_id="sc1",core_formula="C15H10O4",modifications=[])
            answer["candidates"].append(revision)

    run=service(tmp_path,branch_transport(amend=change))
    run.run(spectrum(),run_id="valid-revision-checkpoint")
    assert set(run.latest.validation_report.selected_structure_ids)=={"str1","str-alt"}
    retained=next(c for c in run.latest.modification_assessment.candidates if c.candidate_id=="mod1")
    assert retained.core_formula=="C15H10O2"
    record=[r for r in run.client.records if r["stage"]=="S4"][-1]
    assert record["ignored_completed_modification_submissions"][0]["candidate_id"]=="mod1"


def test_feedback_cannot_advertise_an_unregistered_tool_reference():
    previous=SimpleNamespace(attempt_id="r:S4:1",errors=(),result=None)
    records=[dict(call_id="call-1",status="success",tool="peak_assignment_audit",invocation="r:S4:1:1",
        arguments={},output={})]
    assert not retry_feedback(previous,Stage.MODIFICATION,records,allowed_ids=["call-2"])["program_outputs"]
