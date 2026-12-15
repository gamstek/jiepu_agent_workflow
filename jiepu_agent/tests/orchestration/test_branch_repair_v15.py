import copy
import json
import threading

import httpx
import pytest

from macfin.orchestration.core.schemas import Stage
from macfin.orchestration.core.workflow import WorkflowInterrupted
from test_real_integration import ModelTransport,SMILES,service,spectrum
from test_scaffold_definition_recovery import rewrite


def branch_transport(*,repair=True,delayed_structure=False,amend=None):
    count=0;annotations=[];structure_count=0
    def change(title,payload,answer):
        nonlocal count,annotations,structure_count
        if title=="ScaffoldChoice":
            annotations=copy.deepcopy(answer["candidates"][0]["peak_assignments"])
            other=copy.deepcopy(answer["candidates"][0]);other.update(candidate_id="sc-alt",subtype="flavone",peak_assignments=[])
            answer["candidates"].append(other)
        if title=="ModificationChoice":
            count+=1
            other=copy.deepcopy(answer["candidates"][0]);other.update(candidate_id="mod-alt",scaffold_candidate_id="sc-alt",
                peak_assignments=annotations if count>1 and repair else [])
            if count==1:answer["candidates"].append(other)
            else:
                targets=payload["repair_task"]["targets"]
                assert targets[0]["scaffold_candidate_id"]=="sc-alt"
                assert targets[0]["candidate_id"] in ("mod-alt",None)
                assert payload["modification_task_scope"]["target_scaffold_ids"] == ["sc-alt"]
                assert any(m["candidate_id"]=="mod1" for m in payload["retained_modifications"])
                assert all(m["candidate_id"]!="mod1" for m in payload["modifications"])
                answer["candidates"]=[other]
        if title=="StructureChoice" and any(m["candidate_id"]=="mod-alt" for m in payload["modifications"]):
            structure_count+=1
            other=dict(candidate_id="str-alt",modification_candidate_id="mod-alt",smiles="O=c1cc(-c2ccc(O)cc2)oc2ccc(O)cc12")
            if delayed_structure:
                if structure_count>1:answer["candidates"]=[other]
            else:answer["candidates"].append(other)
        if amend:
            amend(title,payload,answer)
    return rewrite(ModelTransport(),change)


def test_pending_branch_gets_targeted_repair_even_with_a_passed_sibling(tmp_path):
    run=service(tmp_path,branch_transport());run.run(spectrum(),run_id="independent-branch")
    attempts=[a for a in run.latest.attempt_history if a.stage_id==Stage.MODIFICATION]
    assert [a.outcome for a in attempts]==["failed","partial"]
    assert {c.candidate_id for c in run.latest.modification_assessment.candidates}=={"mod1","mod-alt"}
    assert all(b.status=="ready" for b in run.latest.modification_assessment.branches)
    assert set(run.latest.validation_report.selected_structure_ids)=={"str1","str-alt"}
    assert sum(r["tool"]=="enumerate_formulas" for r in run.runner.records)==len(run.latest.facts_result.fact_card.precursor_hypotheses)


def test_failed_branch_budget_keeps_successful_sibling_and_audits_the_gap(tmp_path):
    run=service(tmp_path,branch_transport(repair=False));run.run(spectrum(),run_id="branch-budget")
    assert len([a for a in run.latest.attempt_history if a.stage_id==Stage.MODIFICATION])==3
    assert run.latest.validation_report.selected_structure_ids==("str1",)
    branch=next(b for b in run.latest.modification_assessment.branches if b.target_id=="sc-alt")
    assert branch.status=="budget_exhausted" and branch.missing_peak_ids
    assert not run.latest.excluded_family_ids


def test_missing_structure_branch_gets_diverse_validated_candidates_without_model_retry(tmp_path):
    run=service(tmp_path,branch_transport(delayed_structure=True));run.run(spectrum(),run_id="assembly-branch")
    assert [a.outcome for a in run.latest.attempt_history if a.stage_id==Stage.ASSEMBLY]==["partial"]
    retained = run.latest.structure_candidates.candidates
    assert retained[0].candidate_id == "str1"
    alternate = [c for c in retained if c.modification_candidate_id == "mod-alt"]
    assert len({c.smiles for c in alternate}) == 2
    assert all(c.generation_source == "program-registered-substituents" for c in alternate)
    assert [c.assembly_role for c in alternate] == ["coverage", "exploratory"]
    assert all(c.candidate_id in run.latest.validation_report.selected_structure_ids for c in alternate)
    assert all(b.status=="ready" for b in run.latest.structure_candidates.branches)


def test_bad_structure_parent_does_not_discard_the_other_valid_structure(tmp_path):
    def change(title,payload,answer):
        if title=="StructureChoice":
            answer["candidates"].insert(0,dict(candidate_id="bad-parent",modification_candidate_id="missing-mod",smiles=SMILES))

    run=service(tmp_path,rewrite(ModelTransport(),change))
    text=run.run(spectrum(),run_id="parent-isolation")
    records=[r for r in run.client.records if r["stage"]=="S5"]
    assert len(records)==1 and records[0]["candidate_issues"][0]["candidate_id"]=="bad-parent"
    assert run.latest.validation_report.selected_structure_ids==("str1",)
    assert sum(r["tool"]=="validate_structure" for r in run.runner.records)==1
    batch=json.loads(text.split("<batch_result>")[1].split("</batch_result>")[0])
    assert batch["substituent_count"]=="2×羟基"
    prediction=json.loads((tmp_path/"prediction_record.json").read_bytes())["primary_candidate"]
    assert prediction["substituent_counts"]=={"hydroxy":2,"methoxy":0,"methyl":0,"carboxylic_hydroxy":0}
    assert prediction["added_modifications"]==[{"name":"hydroxy","count":2}]


def test_later_malformed_structure_replies_restore_checked_checkpoint(tmp_path):
    def supply_invalid_branch(title, payload, answer):
        if title == "StructureChoice":
            answer["candidates"][-1]["smiles"] = "CC"

    remote=branch_transport(amend=supply_invalid_branch)
    count=0

    def handler(request):
        nonlocal count
        body=json.loads(request.content)
        title=json.loads(body["messages"][0]["content"].split("JSON Schema:\n")[1])["title"]
        if title=="StructureChoice":
            count+=1
            if count>1:
                return httpx.Response(200,json=dict(choices=[dict(message=dict(content="{bad-json"))]))
        return remote(request)

    run=service(tmp_path,handler)
    run.run(spectrum(),run_id="assembly-checkpoint")
    assert count==3
    assert run.latest.validation_report.selected_structure_ids==("str1",)
    assert run.latest.structure_candidates.attempt_id.endswith(":S5:1")
    assert any("S5补充尝试失败；恢复此前" in e.reason for e in run.latest.events)


@pytest.mark.parametrize("title,stage",[("ModificationChoice",Stage.MODIFICATION),("StructureChoice",Stage.ASSEMBLY)])
def test_one_schema_invalid_item_does_not_destroy_valid_siblings(tmp_path,title,stage):
    def change(actual,payload,answer):
        if actual==title:answer["candidates"].append(dict(candidate_id="schema-bad"))
    run=service(tmp_path,rewrite(ModelTransport(),change));run.run(spectrum(),run_id="schema-isolation-"+stage.value)
    assert run.latest.validation_report.selected_structure_ids==("str1",)
    records=[r for r in run.client.records if r["stage"]==stage.value]
    assert len(records)==1 and records[0]["partial_candidate_recovery"]
    assert all("schema-bad" in r["response"] for r in records)  # Never rewrite the original response.
    assert all(r["candidate_schema_issues"][0]["candidate_id"]=="schema-bad" for r in records)


def test_partial_schema_recovery_replays_received_response_after_cancel(tmp_path):
    remote=ModelTransport();cancelled=threading.Event()
    def handler(request):
        response=remote(request);body=json.loads(request.content)
        title=json.loads(body["messages"][0]["content"].split("JSON Schema:\n")[1])["title"]
        if title!="StructureChoice":return response
        data=response.json();answer=json.loads(data["choices"][0]["message"]["content"])
        answer["candidates"].append(dict(candidate_id="schema-bad"))
        data["choices"][0]["message"]["content"]=json.dumps(answer)
        cancelled.set()
        return httpx.Response(200,json=data)
    interrupted=service(tmp_path,handler,cancelled=cancelled.is_set)
    with pytest.raises(WorkflowInterrupted):interrupted.run(spectrum(),run_id="partial-schema-replay")
    calls=len(remote.calls)
    resumed=service(tmp_path,remote);resumed.resume(single_step=True)
    assert len(remote.calls)==calls and resumed.latest.structure_candidates.candidates[0].candidate_id=="str1"
    record=next(r for r in resumed.client.records if r["stage"]=="S5")
    assert record["partial_candidate_recovery"] and record["replay_count"]==1
    finished=service(tmp_path,remote);finished.resume()
    assert finished.latest.validation_report.selected_structure_ids==("str1",)
