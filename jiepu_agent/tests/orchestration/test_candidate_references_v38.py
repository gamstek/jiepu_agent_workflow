"""Three offline regressions for candidate-local references and audit-note quarantine."""
from copy import deepcopy

import pytest

from macfin.orchestration.core.real_nodes import ModificationChoice
from macfin.orchestration.llm.response_repair import quarantine_program_audit_fields
from macfin.orchestration.core.schemas import Stage
from test_real_integration import service
from test_scaffold_definition_recovery import rewrite
from test_template_fallback import NitrogenModel, nitrogen_spectrum


def test_program_audit_notes_are_preserved_but_cannot_replace_real_audit(tmp_path):
    remote=NitrogenModel()
    def change(title,payload,answer):
        if title in ("ScaffoldChoice","ModificationChoice","StructureChoice"):
            answer["candidates"][0]["annotation_errors"]=["model-only note; not a computed result"]
    run=service(tmp_path,rewrite(remote,change))
    run.run(nitrogen_spectrum(),run_id="audit-notes")
    assert run.latest.validation_report.selected_structure_ids==("str-N",)
    assert all(stage.attempts==1 for stage in run.latest.stages)
    records=[r for r in run.client.records if r.get("model_audit_annotations")]
    assert {r["stage"] for r in records}=={"S3","S4","S5"}
    for record in records:
        note=record["model_audit_annotations"][0]
        assert note["value"]==["model-only note; not a computed result"] and note["trusted"] is False
        assert '"annotation_errors"' in record["response"]
        assert '"annotation_errors"' not in record["normalized_response"]
    assert any(r["tool"]=="peak_assignment_audit" for r in run.runner.records)
    assert "model-only note" not in run.latest.modification_assessment.candidates[0].peak_audit.model_dump_json()
    # The compatibility rule is a typed allowlist, not blanket extra-field removal.
    for extra in [dict(annotation_errors="invalid type"),dict(unknown_audit_field=["not allowed"])]:
        data=dict(candidates=[dict(candidate_id="m",scaffold_candidate_id="s",evidence_refs=["call-1"],**extra)])
        assert not quarantine_program_audit_fields(data,"ModificationChoice")
        with pytest.raises(ValueError):ModificationChoice.model_validate(data)


def invalid_sibling(candidate):
    bad=deepcopy(candidate);bad["candidate_id"]="sc-bad-reference"
    bad["analysis"]=dict(target_id=bad["candidate_id"],target_kind="scaffold",confidence_level="weak",
        supports=[dict(text="Synthetic unverified support",evidence_refs=[candidate["evidence_refs"][0],"call-not-in-this-run"])],
        uncertainty="Synthetic fixture")
    return bad


def run_through_s3(tmp_path, remote, change, run_id):
    run=service(tmp_path,rewrite(remote,change));run.run(nitrogen_spectrum(),run_id=run_id,single_step=True)
    for _ in range(8):
        if run.latest.scaffold_assessment is not None:return run
        run=service(tmp_path,rewrite(remote,change));run.resume(single_step=True)
    raise AssertionError("S3 did not complete inside the existing attempt budget")


def test_nested_unknown_reference_repairs_only_bad_candidate_and_inherits_sibling(tmp_path):
    remote=NitrogenModel();calls=[]
    def change(title,payload,answer):
        if title!="ScaffoldChoice":return
        calls.append(payload);good=answer["candidates"][0];bad=invalid_sibling(good)
        if len(calls)==1:answer["candidates"]=[good,bad]
        else:
            task=payload["scaffold_reference_repair_task"]
            assert task["target_candidate_ids"]==["sc-bad-reference"]
            assert task["retained_candidate_ids"]==["sc-N"]
            issue=task["reference_issues"][0]
            assert issue["candidate_id"]=="sc-bad-reference"
            assert issue["field_path"]=="$.analysis.supports[0].evidence_refs[1]"
            assert issue["reference_id"]=="call-not-in-this-run"
            assert not payload["scaffold_repair_task"]["require_different_combination"]
            bad["analysis"]["supports"][0]["evidence_refs"]=[good["evidence_refs"][0]]
            good["core_formula"]="C99H99"  # Unrequested closed submission must be ignored.
            answer["candidates"]=[good,bad]
    run=run_through_s3(tmp_path,remote,change,"reference-repair")
    attempts=[a for a in run.latest.attempt_history if a.stage_id==Stage.SCAFFOLD]
    assert [a.outcome for a in attempts]==["failed","partial"]
    assert attempts[0].errors[0].error_type=="ScaffoldReferenceError"
    before=attempts[0].result.candidates[0]
    after=next(c for c in run.latest.scaffold_assessment.candidates if c.candidate_id=="sc-N")
    assert before==after
    evaluations=[r for r in run.runner.records if r["tool"]=="evaluate_scaffold"]
    assert len(evaluations)==2 and len([r for r in evaluations if r["arguments"]["candidate"]["candidate_id"]=="sc-N"])==1
    assert run.client.records[-1]["ignored_completed_scaffold_submissions"]
    assert not run.client.records[-1]["reference_issues"]


def test_exhausted_reference_repair_preserves_good_candidate_and_original_issue(tmp_path):
    remote=NitrogenModel();calls=[]
    def change(title,payload,answer):
        if title!="ScaffoldChoice":return
        calls.append(payload);good=answer["candidates"][0];bad=invalid_sibling(good)
        answer["candidates"]=[good,bad] if len(calls)==1 else [bad] if len(calls)==2 else []
        if len(calls)==2:answer["unexpected_schema_field"]=True
    run=run_through_s3(tmp_path,remote,change,"reference-exhausted")
    attempts=[a for a in run.latest.attempt_history if a.stage_id==Stage.SCAFFOLD]
    assert [a.outcome for a in attempts]==["failed","failed","partial"]
    assert [c.candidate_id for c in run.latest.scaffold_assessment.candidates]==["sc-N"]
    assert len([r for r in run.runner.records if r["tool"]=="evaluate_scaffold"])==1
    assert calls[-1]["scaffold_reference_repair_task"]["retained_candidate_ids"]==["sc-N"]
    assert run.client.records[-1]["reference_issues"][0]["reference_id"]=="call-not-in-this-run"
    assert any("预算耗尽" in q.question for q in run.latest.scaffold_assessment.unresolved)
    # Unknown ID is kept in the repair ledger, never registered as usable evidence.
    assert all(e.evidence_id!="call-not-in-this-run" for e in run.latest.evidence_registry)
    assert all(a.outcome!="invalid_output" for a in attempts)


def test_wrong_analysis_binding_can_be_repaired_without_replacing_the_candidate(tmp_path):
    remote = NitrogenModel()
    seen = []

    def change(title, payload, answer):
        if title != "ScaffoldChoice":
            return
        candidate = answer["candidates"][0]
        seen.append(payload)
        if len(seen) == 1:
            candidate["analysis"] = dict(target_id="different", target_kind="structure", confidence_level="weak",
                                         uncertainty="Synthetic fixture")

    run = service(tmp_path, rewrite(remote, change))
    run.run(nitrogen_spectrum(), run_id="repair-analysis-binding")

    assert len(seen) == 2
    repair = seen[1]["scaffold_reference_repair_task"]
    assert repair["target_candidate_ids"] == ["sc-N"]
    assert {issue["field_path"]: issue["suggested_id"] for issue in repair["reference_issues"]} == {
        "$.analysis.target_kind": "scaffold", "$.analysis.target_id": "sc-N",
    }
    assert run.latest.validation_report.selected_structure_ids == ("str-N",)
