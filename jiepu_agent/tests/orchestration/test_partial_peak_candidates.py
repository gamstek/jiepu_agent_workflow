"""Candidate generation may retain peak gaps, never invalid chemistry or references."""
import json

import httpx
import pytest

from macfin.orchestration.spectrum.peak_coverage import peak_coverage
from macfin.orchestration.core.routing import usable_modification,usable_structure,assembly_admission
from macfin.orchestration.core.schemas import ModificationCandidate,Stage
from macfin.orchestration.reporting.prediction_records import build_prediction_record
from macfin.web.workflow_records import record_review
from test_real_integration import assert_program_assembly_fallback,ModelTransport,service,spectrum


def partial_candidate():
    return ModificationCandidate.model_validate(dict(candidate_id="m",scaffold_candidate_id="sc",core_formula="C15H10O2",
        evidence_refs=["audit"],consistency_checks=[dict(check_id="m:"+name,target_id="m",status=status,
            evidence_refs=["audit"],reason="constructed gate test") for name,status in (
            ("core_definition","pass"),("balance","pass"),("modification_identity","pass"),
            ("registered_composition","pass"),("parent_core_binding","pass"),("strong_peak_audit","unknown"))],
        peak_audit=dict(target_id="m",evidence_refs=["audit"],unexplained_strong_peak_ids=["missing"],rows=[
            dict(peak_id="explained",relative_intensity_pct=100,is_strong=True,status="proposed",
                assignment=dict(peak_id="explained",fragment_candidate_id="ff",channel="test hypothesis",rule_refs=["rule"]),
                evidence_layers=dict(ion_formula="pass")),
            dict(peak_id="missing",relative_intensity_pct=50,is_strong=True,status="unexplained")])))


def test_partial_peaks_allow_only_candidate_generation_and_preserve_coverage():
    c=partial_candidate()
    assert usable_modification(c)
    assert assembly_admission(c)["scope"]=="candidate_generation_with_peak_gaps"
    coverage=peak_coverage(c.peak_audit)
    assert coverage["explained_strong_peak_count"]==1 and coverage["strong_peak_count"]==2
    assert coverage["count_coverage_pct"]==50 and coverage["intensity_coverage_pct"]==66.67
    assert coverage["unexplained_strong_peak_ids"]==["missing"]
    assert c.consistency_checks[-1].status=="unknown"


@pytest.mark.parametrize("condition",["no_evidence","annotation_error","invalid_numeric","balance_fail","identity_unknown","core_fail","peak_audit_fail","unrelated_unknown"])
def test_partial_gate_keeps_necessary_checks(condition):
    raw=partial_candidate().model_dump(mode="json")
    if condition=="no_evidence":raw["peak_audit"]["evidence_refs"]=[]
    elif condition=="annotation_error":raw["peak_audit"]["annotation_errors"]=["invalid fragment reference"]
    elif condition=="invalid_numeric":raw["peak_audit"]["rows"][0]["evidence_layers"]["ion_formula"]="fail"
    elif condition=="unrelated_unknown":raw["consistency_checks"][-1]["check_id"]="m:unrelated"
    else:
        suffix,status={"balance_fail":("balance","fail"),"identity_unknown":("modification_identity","unknown"),
            "core_fail":("core_definition","fail"),"peak_audit_fail":("strong_peak_audit","fail")}[condition]
        next(c for c in raw["consistency_checks"] if c["check_id"]=="m:"+suffix)["status"]=status
    assert not usable_modification(ModificationCandidate.model_validate(raw))


def partial_transport(remote,seen=None,change_structure=None,false_report=False):
    def handle(request):
        response=remote(request);body=json.loads(request.content)
        title=json.loads(body["messages"][0]["content"].split("JSON Schema:\n",1)[1])["title"]
        payload=json.loads(body["messages"][1]["content"])
        data=response.json();answer=json.loads(data["choices"][0]["message"]["content"])
        if title=="ScaffoldChoice":
            for c in answer["candidates"]:c["peak_assignments"]=c["peak_assignments"][:1]
        if title in ("StructureChoice","ReportSynthesis") and seen is not None:seen.append((title,payload))
        if title=="StructureChoice" and change_structure:answer["candidates"][0]["smiles"]=change_structure
        if title=="ReportSynthesis" and false_report:answer["sections"][3]["statements"][0]["text"]="全部强峰已解释，峰解释覆盖率100%。"
        data["choices"][0]["message"]["content"]=json.dumps(answer)
        return httpx.Response(200,json=data)
    return handle


def test_partial_peaks_reach_s5_s6_and_keep_risks_in_exports_and_viewer(tmp_path):
    seen=[];run=service(tmp_path,partial_transport(ModelTransport(),seen))
    report=run.run(spectrum(),run_id="partial-candidate")
    assert [a.stage_id for a in run.latest.attempt_history]==list(Stage)
    assert run.latest.validation_report.decision=="candidate_set"
    mod=run.latest.modification_assessment.candidates[0]
    assert mod.peak_audit.unexplained_strong_peak_ids and not mod.peak_audit.annotation_errors
    assert mod.consistency_checks[-1].status=="unknown"
    assert run.latest.modification_assessment.branches[0].status=="ready"
    for title,payload in seen:
        assert payload["modifications"][0]["assembly_admission"]["scope"]=="candidate_generation_with_peak_gaps"
    assert "候选结构的峰证据范围" in report and "强峰强度覆盖率" in report
    record=build_prediction_record(run.latest)
    assert record["primary_candidate"]["spectrum_explanation_status"]=="partial"
    assert record["primary_candidate"]["assembly_admission"]["peak_explanation_coverage"]["unexplained_strong_peak_ids"]
    review=record_review(run.bundle())
    assert review["reviews"]["S5"]["peak_explanation_limits"][0]["coverage"]["status"]=="partial"
    assert "部分强峰待解释" in review["visualization"]["stages"][-1]["conclusion"][1]


@pytest.mark.parametrize("smiles",["CC","CC(","O=c1cc(-c2ccc(O)cc2)oc2ccc(O)cc12"])
def test_partial_peaks_do_not_waive_structure_formula_or_core_validation(tmp_path,smiles):
    run=service(tmp_path,partial_transport(ModelTransport(),change_structure=smiles))
    run.run(spectrum(),run_id="invalid-partial")
    assert any(a.stage_id==Stage.ASSEMBLY for a in run.latest.attempt_history)
    first=next(a for a in run.latest.attempt_history if a.stage_id==Stage.ASSEMBLY)
    rejected=first.result.candidates[0]
    assert not usable_structure(rejected)
    assert rejected.candidate_id not in run.latest.validation_report.selected_structure_ids
    assert_program_assembly_fallback(run.latest)


def test_false_full_explanation_is_rejected_and_fallback_keeps_risks(tmp_path):
    run=service(tmp_path,partial_transport(ModelTransport(),false_report=True))
    report=run.run(spectrum(),run_id="partial-report-truth")
    assert run.latest.validation_report.decision=="candidate_set"
    assert run.latest.validation_report.synthesis_status=="unavailable"
    assert "候选结构的峰证据范围" in report
    assert "全部强峰已解释，峰解释覆盖率100%" not in report


def test_local_coverage_requires_all_selected_structures_in_the_named_branch():
    from macfin.orchestration.reporting.reporting import _claims_full_coverage, _complete_subtypes

    full = dict(strong_peak_count=4, explained_strong_peak_count=4, count_coverage_pct=100,
                intensity_coverage_pct=100, unexplained_strong_peak_ids=[])
    partial = dict(full, explained_strong_peak_count=3, count_coverage_pct=75, unexplained_strong_peak_ids=["p1"])
    payload = dict(
        scaffolds=[dict(candidate_id="s1", subtype="flavonol"), dict(candidate_id="s2", subtype="flavone")],
        modifications=[dict(candidate_id=mid, scaffold_candidate_id=sid,
                            assembly_admission=dict(peak_explanation_coverage=cov))
                       for mid, sid, cov in (("m1", "s1", full), ("m2", "s2", partial), ("m3", "s1", partial))],
        structures=[dict(candidate_id="c"+n, modification_candidate_id="m"+n) for n in "123"])
    complete = _complete_subtypes(payload, {"c1", "c2"})
    assert complete == {"flavonol"}
    text = "flavonol分支4个强峰均有严格组成关系，强峰计数与强度覆盖率均为100%；flavone分支仍有未解释强峰。"
    assert not _claims_full_coverage(text, complete)
    assert _claims_full_coverage(text, _complete_subtypes(payload, {"c1", "c2", "c3"}))
    assert _claims_full_coverage("flavone分支的强峰覆盖率100%", complete)
    assert _claims_full_coverage("flavonol分支有结果，其他结构强峰覆盖率100%", complete)
    assert _claims_full_coverage("flavonol分支有结果，flavone强峰覆盖率100%", complete)
    assert _claims_full_coverage("flavonol分支有4个强峰。强峰覆盖率100%", complete)
    assert _claims_full_coverage("所有强峰均已解释", complete)
