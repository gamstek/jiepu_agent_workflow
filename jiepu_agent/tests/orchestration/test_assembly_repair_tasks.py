"""Targeted S5 diagnostics and bounded retries; no external model calls."""
import copy
import json

from macfin.orchestration.calculations import validate_structure
from macfin.orchestration.structure_repair import syntax_hints
from macfin.orchestration.schemas import Stage
from test_real_integration import ModelTransport,SMILES,service,spectrum
from test_scaffold_definition_recovery import rewrite


BAD_RING="COc1cc(-c2ccc(OC)c(OC)c2)c2oc3c(O)c(O)c(O)cc3c(=O)c2"


def test_parse_failure_reports_ring_valence_and_aromaticity_diagnostics():
    result=validate_structure(BAD_RING,"C18H16O8")
    assert not result["smiles_valid"]
    assert any(d["kind"]=="unclosed_ring" and d["ring_label"]=="1" for d in result["validation_issues"])
    assert not syntax_hints("[13CH3]C1CC1")  # Isotope/map digits are not ring numbers.
    valence=validate_structure("C(C)(C)(C)(C)C","C6H14")
    issue=next(d for d in valence["validation_issues"] if d["kind"]=="AtomValenceException")
    assert issue["atom_indices"]==[0]
    aromatic=validate_structure("c1cccc1","C5H6")
    assert any(d["kind"]=="KekulizeException" for d in aromatic["validation_issues"])


def test_repair_reports_missing_elements_and_whole_structure_group_counts():
    result=validate_structure("COc1ccc(-c2cc(=O)c3c(O)c(O)c(O)cc3o2)cc1OC","C18H16O8",
        core_subtype="flavone",core_formula="C15H10O2",modifications=[dict(name="methoxy",count=3),dict(name="hydroxy",count=3)])
    issues=result["validation_issues"]
    formula=next(d for d in issues if d["kind"]=="formula_mismatch")
    assert formula["missing_elements"]=={"C":1,"H":2,"O":1} and not formula["excess_elements"]
    group=next(d for d in issues if d["kind"]=="group_count_mismatch")
    assert (group["group"],group["expected"],group["actual"],group["missing_count"])==("methoxy",3,2,1)
    assert result["core_match"]=="pass"  # Wrong group count is not a failed core.


def test_explicit_repairs_block_renamed_and_reserialized_failures_with_same_budget(tmp_path):
    count=0
    def change(title,payload,answer):
        nonlocal count
        if title!="StructureChoice":return
        count+=1;valid=copy.deepcopy(answer["candidates"][0])
        if count==1:
            valid.update(candidate_id="bad-ring",smiles=BAD_RING);answer["candidates"]=[valid]
        elif count==2:
            tasks=payload["assembly_repair_task"]
            assert not tasks["retry_budget_changed"] and tasks["additional_model_calls"]==0
            failures=tasks["targets"][0]["failed_structures"]
            assert any(i["kind"]=="unclosed_ring" for f in failures for i in f["issues"])
            bad=copy.deepcopy(valid);bad.update(candidate_id="renamed-ring",smiles=BAD_RING)
            valid.update(candidate_id="wrong-formula",smiles="CCO")
            answer["candidates"]=[bad,valid]
        else:
            assert count==3
            failures=payload["assembly_repair_task"]["targets"][0]["failed_structures"]
            assert {f["candidate_id"] for f in failures}=={"bad-ring","wrong-formula"}
            assert any(i["kind"]=="formula_mismatch" for f in failures for i in f["issues"])
            assert any(i.get("issue_type")=="repeated_failed_structure" for i in payload["previous_attempt"]["candidate_issues"])
            same=copy.deepcopy(valid);same.update(candidate_id="same-molecule-new-writing",smiles="OCC")
            answer["candidates"]=[same,valid]
    remote=ModelTransport();run=service(tmp_path,rewrite(remote,change))
    run.run(spectrum(),run_id="s5-explicit-repair")
    assert count==3 and run.latest.policy.max_retries_per_stage==2
    checks=[r for r in run.runner.records if r["tool"]=="validate_structure"]
    assert len(checks)==3 and sum(r["arguments"]["smiles"]==BAD_RING for r in checks)==1
    assert not any(r["arguments"]["smiles"]=="OCC" for r in checks)
    assert run.latest.validation_report.selected_structure_ids==("str1",)
    attempts=[a for a in run.latest.attempt_history if a.stage_id==Stage.ASSEMBLY]
    assert [a.outcome for a in attempts]==["failed","failed","partial"]
    records=[r for r in run.client.records if r["stage"]=="S5"]
    assert all(any(i.get("issue_type")=="repeated_failed_structure" for i in r["candidate_issues"]) for r in records[1:])


def test_failed_core_binding_does_not_block_same_structure_under_correct_parent(tmp_path):
    from test_branch_repair_v15 import branch_transport
    count=0
    def change(title,payload,answer):
        nonlocal count
        if title!="StructureChoice":return
        count+=1
        if count==1:
            wrong=copy.deepcopy(next(c for c in answer["candidates"] if c["modification_candidate_id"]=="mod-alt"))
            wrong["smiles"]=SMILES  # Isoflavone structure bound to flavone parent.
            answer["candidates"]=[wrong]
        else:
            assert payload["assembly_repair_task"]["targets"][0]["modification_candidate_id"]=="mod-alt"
    run=service(tmp_path,rewrite(branch_transport(),change));run.run(spectrum(),run_id="s5-parent-bound-failure")
    assert count==2 and set(run.latest.validation_report.selected_structure_ids)=={"str1","str-alt"}
    calls=[r for r in run.runner.records if r["tool"]=="validate_structure" and r["arguments"]["smiles"]==SMILES]
    assert len(calls)==2 and {r["output"]["core_match"] for r in calls}=={"fail","pass"}
