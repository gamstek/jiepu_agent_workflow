import copy
import json
import threading

import httpx
import pytest

from macfin.orchestration.schemas import Stage
from macfin.orchestration.workflow import WorkflowInterrupted
from test_real_integration import ModelTransport,SMILES,service,spectrum
from test_scaffold_definition_recovery import rewrite


def branch_transport(*,repair=True,delayed_structure=False):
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
                assert payload["repair_task"]["targets"][0]["candidate_id"]=="mod-alt"
                assert any(m["candidate_id"]=="mod1" for m in payload["modifications"])
                answer["candidates"]=[other]
        if title=="StructureChoice" and any(m["candidate_id"]=="mod-alt" for m in payload["modifications"]):
            structure_count+=1
            other=dict(candidate_id="str-alt",modification_candidate_id="mod-alt",smiles="O=c1cc(-c2ccc(O)cc2)oc2ccc(O)cc12")
            if delayed_structure:
                if structure_count>1:answer["candidates"]=[other]
            else:answer["candidates"].append(other)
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


def test_missing_structure_branch_retries_incrementally_without_losing_first_result(tmp_path):
    run=service(tmp_path,branch_transport(delayed_structure=True));run.run(spectrum(),run_id="assembly-branch")
    assert [a.outcome for a in run.latest.attempt_history if a.stage_id==Stage.ASSEMBLY]==["failed","partial"]
    assert set(run.latest.validation_report.selected_structure_ids)=={"str1","str-alt"}
    assert all(b.status=="ready" for b in run.latest.structure_candidates.branches)


def test_bad_structure_parent_does_not_discard_the_other_valid_structure(tmp_path):
    count=0
    def change(title,payload,answer):
        nonlocal count
        if title!="StructureChoice":return
        count+=1
        bad=dict(candidate_id="bad-parent",modification_candidate_id="missing-mod",smiles=SMILES)
        if count==1:answer["candidates"].insert(0,bad)
        else:
            assert payload["accepted_structures"][0]["candidate_id"]=="str1"
            assert payload["previous_attempt"]["candidate_issues"][0]["candidate_id"]=="bad-parent"
            answer["candidates"]=[bad]
    run=service(tmp_path,rewrite(ModelTransport(),change));text=run.run(spectrum(),run_id="parent-isolation")
    assert count==3 and run.latest.validation_report.selected_structure_ids==("str1",)
    assert sum(r["tool"]=="validate_structure" for r in run.runner.records)==1
    batch=json.loads(text.split("<batch_result>")[1].split("</batch_result>")[0])
    assert batch["substituent_count"]=="2×羟基"  # Current user-facing label is localized; JSON counts below retain stable keys.
    assert batch["candidate_results"][0]["substituent_counts"]=={"hydroxy":2,"methoxy":0,"methyl":0,"carboxylic_hydroxy":0}
    assert batch["candidate_results"][0]["added_modifications"]==[{"name":"hydroxy","count":2}]


def test_later_malformed_structure_replies_restore_checked_checkpoint(tmp_path):
    remote=ModelTransport();count=0
    def handler(request):
        nonlocal count
        body=json.loads(request.content);title=json.loads(body["messages"][0]["content"].split("JSON Schema:\n")[1])["title"]
        if title!="StructureChoice":return remote(request)
        count+=1
        if count>1:return httpx.Response(200,json=dict(choices=[dict(message=dict(content="{bad-json"))]))
        response=remote(request).json();answer=json.loads(response["choices"][0]["message"]["content"])
        answer["candidates"].append(dict(candidate_id="bad",modification_candidate_id="missing",smiles="CC"))
        response["choices"][0]["message"]["content"]=json.dumps(answer)
        return httpx.Response(200,json=response)
    run=service(tmp_path,handler);run.run(spectrum(),run_id="assembly-checkpoint")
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
    assert len(records)==3 and all(r["partial_candidate_recovery"] for r in records)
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
