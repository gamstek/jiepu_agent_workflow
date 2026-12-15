import json

import pytest

from macfin.orchestration.spectrum.analysis_tools import peak_assignment_audit
from macfin.orchestration.kg.rule_checks import SOURCE,check_claims,unsupported_diagnostic_statement
from macfin.orchestration.core.schemas import ReportSynthesis
from macfin.orchestration.core.schemas import Evidence
from macfin.orchestration.scoring.scoring import load_scoring_config,score_candidates
from macfin.orchestration.reporting.reporting import validate_synthesis
from test_real_integration import ModelTransport,service,spectrum


def audit(*,formula="C7H5O4",mz="153.0182",claim=True,subtype="flavanone",
          peak_id="p1",rule_ref="rule-test",ppm_abs=0):
    assignment=dict(peak_id=peak_id,fragment_candidate_id="ff1",region="A_ring",channel="Synthetic DI-1 claim",
        rule_refs=[rule_ref],rule_claims=[dict(rule_ref=rule_ref,rule_key="DI-1")] if claim else [])
    return peak_assignment_audit(peaks=[dict(peak_id=peak_id,mz=mz,relative_intensity_pct=100)],precursor_mz=257.0801,
        computed_peak_ids=[peak_id],fragments=[dict(candidate_id="ff1",peak_id=peak_id,formula_candidate_id="f1",
            ion_formula=formula,charge=1,ppm_abs=ppm_abs,search_tolerance_ppm=20)],
        paths=[],assignments=[assignment],formula_candidate_id="f1",
        allowed_rule_ids=[rule_ref],rule_sources={rule_ref:SOURCE},core_subtype=subtype)


def test_explicit_rule_clause_checks_formula_polarity_core_and_region():
    result=audit()
    assert not result["unexplained_strong_peak_ids"]
    assert result["rows"][0]["checks"][0]["status"]=="pass"


def test_137_cannot_claim_the_153_double_hydroxy_rule():
    result=audit(formula="C7H5O3",mz="137.0233")
    assert result["unexplained_strong_peak_ids"]==["p1"]
    assert "DI-1要求C7H5O4" in result["invalid_assignments"][0]
    assert result["rows"][0]["assignment"] is None


def test_file_citation_alone_is_unknown_without_becoming_a_family_rejection():
    result=audit(claim=False)
    assert result["rows"][0]["status"]=="proposed"
    assert result["rows"][0]["checks"][0]["status"]=="unknown"
    assert not result["invalid_assignments"]


def test_wrong_core_fails_clause_and_unmapped_clause_stays_unknown():
    assert audit(subtype="flavan-3-ol")["unexplained_strong_peak_ids"]==["p1"]
    checks=check_claims(dict(peak_id="p1",rule_refs=["rule-test"],rule_claims=[dict(rule_ref="rule-test",rule_key="unmapped")]),
        None,{"rule-test":SOURCE},"flavanone")
    assert checks[0]["status"]=="unknown"


@pytest.mark.parametrize("text,invalid",[
    ("137.0232支持A环双羟基模式",True),
    ("A环二OH可由137.0232确认",True),
    ("137.0232不能确认A环双羟基",False),
    ("153.0182是A环双羟基的候选线索",False),
    ("A环5,7-二OH（1,3A+ 153.0181）、B环4'-OH（0,2B+ 137.0232）",False),
    ("B环4'-OH（0,2B+ 137.0232），A环二OH（1,3A+ 153.0181）",False),
    ("A环二OH（137.0232支持）、B环4'-OH（其它线索）",True),
    ("观测137.0232，支持A环双羟基",True),
])
def test_observed_citation_mismatch_has_a_narrow_guard(text,invalid):
    assert unsupported_diagnostic_statement(text,["rule-test"],{"rule-test":SOURCE}) is invalid


def test_s6_rejects_whole_structure_count_conflicting_with_tool_features(tmp_path):
    remote=ModelTransport();run=service(tmp_path,remote);run.run(spectrum(),run_id="count-guard")
    payload=json.loads(remote.calls[-1]["messages"][1]["content"])
    raw=run.latest.validation_report.synthesis.model_dump(mode="json")
    target=next(a for a in raw["candidate_assessments"] if a["target_kind"]=="structure")
    target["supports"][0]["text"]="当前候选整体4个羟基"
    with pytest.raises(ValueError,match="整体数量"):validate_synthesis(ReportSynthesis(**raw),payload)
    target["supports"][0]["text"]="当前候选整体2个羟基"
    validate_synthesis(ReportSynthesis(**raw),payload)


def test_chemical_rule_points_require_checked_clause_not_only_file_citation(tmp_path):
    run=service(tmp_path,ModelTransport());run.run(spectrum(),run_id="rule-score")
    state=run.latest
    baseline=score_candidates(state)[0]
    assert baseline["dimensions"]["chemical_evidence"]["components"]["rule_support"]=="not_recorded"
    proof=Evidence(evidence_id="synthetic-checked-rule",kind="rule",reference=SOURCE,description="Synthetic test-only clause")
    structure=state.structure_candidates.candidates[0]
    structure=structure.model_copy(update=dict(evidence_refs=structure.evidence_refs+(proof.evidence_id,)))
    mod=state.modification_assessment.candidates[0]
    peak_audit=mod.peak_audit
    index=next(i for i,row in enumerate(peak_audit.rows) if row.assignment)
    rows=list(peak_audit.rows)
    row=rows[index]
    subtype=state.scaffold_assessment.candidates[0].subtype
    def checked_row(ppm_abs):
        raw=audit(subtype=subtype,peak_id=row.peak_id,rule_ref=proof.evidence_id,ppm_abs=ppm_abs)["rows"][0]
        return type(row).model_validate({**raw,"relative_intensity_pct":row.relative_intensity_pct,"is_strong":row.is_strong})

    rows[index]=checked_row(10)
    assert rows[index].mass_match_tier=="expanded" and rows[index].evidence_layers.rule_applicability=="pass"
    mod=mod.model_copy(update=dict(peak_audit=peak_audit.model_copy(update=dict(rows=tuple(rows)))))
    state=state.validated_update(evidence_registry=state.evidence_registry+(proof,),
        structure_candidates=state.structure_candidates.model_copy(update=dict(candidates=(structure,))),
        modification_assessment=state.modification_assessment.model_copy(update=dict(candidates=(mod,))))
    checked=score_candidates(state)[0]
    config=load_scoring_config()
    weight=config["chemical_points"]["rule_support"]
    weak=config["assignment_factors"]["weak"]
    assert checked["dimensions"]["chemical_evidence"]["score"]==pytest.approx(
        baseline["dimensions"]["chemical_evidence"]["score"]+weight*weak)
    assert checked["dimensions"]["chemical_evidence"]["point_factors"]["rule_support"]==weak
    assert checked["dimensions"]["chemical_evidence"]["expanded_rule_peak_ids"]==[row.peak_id]
    assert row.peak_id not in checked["dimensions"]["peak_explainability"]["peak_credits"]
    rows[index]=checked_row(2)
    strict=mod.model_copy(update={"peak_audit":peak_audit.model_copy(update={"rows":tuple(rows)})})
    state=state.validated_update(modification_assessment=state.modification_assessment.model_copy(update={"candidates":(strict,)}))
    scored=score_candidates(state)[0]["dimensions"]["chemical_evidence"]
    assert scored["point_factors"]["rule_support"]==1
    assert scored["point_factors"]["diagnostic_channels"] == 0
    assert scored["allocated_peak_ids"] == {row.peak_id: "rule_support"}
    assert row.peak_id not in score_candidates(state)[0]["dimensions"]["peak_explainability"]["peak_credits"]
    assert scored["score"]==pytest.approx(sum(config["chemical_points"][key]*factor
                                             for key,factor in scored["point_factors"].items()))
