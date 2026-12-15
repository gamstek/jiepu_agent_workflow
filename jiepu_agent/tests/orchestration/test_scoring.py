import copy
import json
from types import SimpleNamespace

import pytest

from macfin.orchestration.scoring.scoring import load_scoring_config,score_candidates,finalize_score,_peaks
from macfin.orchestration.core.schemas import CheckResult, Evidence, PeakAssignment, PeakAudit, PeakAuditRow, PeakEvidenceLayers
from macfin.orchestration.scoring.candidate_ranking import rank_structures
from test_real_integration import ModelTransport,service,spectrum


@pytest.fixture(scope="module")
def scored_state(tmp_path_factory):
    run=service(tmp_path_factory.mktemp("scores"),ModelTransport())
    run.run(spectrum(),run_id="synthetic-scores")
    return run.latest


def test_missing_prediction_is_null_and_does_not_earn_unverified_points(scored_state):
    before=scored_state.model_dump_json();row=score_candidates(scored_state)[0]
    assert row["dimensions"]["predicted_spectrum"]["score"] is None
    assert row["evidence_coverage_pct"]==75 and row["overall_score"]<=75
    assert not row["calibrated"] and scored_state.model_dump_json()==before
    assert row["dimensions"]["model_self"]["score"]==40
    assert "真实标签" in row["dimensions"]["formula_accuracy"]["reason"]


def test_no_fabricated_self_rating_when_model_did_not_supply_one(scored_state):
    original=score_candidates(scored_state)[0];missing=finalize_score(original,None)
    assert missing["dimensions"]["model_self"]["score"] is None
    assert missing["evidence_coverage_pct"]==60
    assert missing["overall_score"]==pytest.approx(original["overall_score"]-6)


def test_library_or_untraceable_numbers_cannot_be_presented_as_predicted_spectrum(scored_state):
    refs=[scored_state.facts_result.fact_card.evidence[0].evidence_id]
    results={"str1":dict(status="available",metric="cosine",similarity=0.99,evidence_refs=refs)}
    assert score_candidates(scored_state,predicted_results=results)[0]["dimensions"]["predicted_spectrum"]["score"] is None


def test_actual_prediction_contract_can_add_only_its_declared_weight(scored_state):
    proof=Evidence(evidence_id="synthetic-prediction-proof",kind="tool",reference="synthetic-test-only",
        description="predict_spectrum")
    state=scored_state.validated_update(evidence_registry=scored_state.evidence_registry+(proof,))
    baseline=score_candidates(state)[0]
    results={"str1":dict(status="available",metric="entropy_similarity",similarity=0.8,evidence_refs=[proof.evidence_id])}
    actual=score_candidates(state,predicted_results=results)[0]
    assert actual["dimensions"]["predicted_spectrum"]["score"]==80
    assert actual["evidence_coverage_pct"]==100
    assert actual["overall_score"]==pytest.approx(baseline["overall_score"]+20)


def test_peak_credit_distinguishes_strict_expanded_and_unverified_clauses():
    assignment=PeakAssignment(peak_id="p1",channel="synthetic",confidence_level="weak")
    row=PeakAuditRow(peak_id="p1",is_strong=True,status="proposed",relative_intensity_pct=100,
                     assignment=assignment,mass_match_tier="strict",evidence_layers=PeakEvidenceLayers(ion_formula="pass"))
    def score(peak_row, *, formula_audits=()):
        audit=PeakAudit(target_id="mod",rows=(peak_row,),evidence_refs=("audit",))
        return _peaks(SimpleNamespace(peak_audit=audit),load_scoring_config(),
                      eligible_rule_refs={"rule"},formula_audits=formula_audits)["score"]
    assert score(row)==0
    composition = row.model_copy(update=dict(status="composition_supported",
        evidence_layers=PeakEvidenceLayers(ion_formula="pass", element_difference="pass")))
    assert score(composition)==40
    shared = PeakAudit(target_id="other",rows=(composition,),evidence_refs=("peer-audit",))
    assert score(row,formula_audits=(shared,))==40
    rule = CheckResult(check_id="p1:rule-0",target_id="p1",status="pass",reason="bound rule",evidence_refs=("rule",))
    strong=row.model_copy(update={"assignment":assignment.model_copy(update={"rule_refs":("rule",)}),
        "checks":(rule,), "evidence_layers":PeakEvidenceLayers(ion_formula="pass",rule_applicability="pass")})
    assert score(strong)==100 and score(strong.model_copy(update={"mass_match_tier":"expanded"}))==40
    assert score(row.model_copy(update={"mass_match_tier":"expanded"}))==0
    assert score(strong.model_copy(update={"mass_match_tier":"unverified"}))==0
    invalid=CheckResult(check_id="invalid",target_id="p1",status="fail",reason="synthetic failed annotation")
    assert score(strong.model_copy(update={"checks":(invalid,)}))==0


def test_formula_score_decreases_with_ppm_error_without_using_reference_labels(scored_state):
    original=score_candidates(scored_state)[0]["dimensions"]["formula_accuracy"]["score"]
    raw=scored_state.model_dump(mode="json")
    fid=scored_state.scaffold_assessment.candidates[0].formula_candidate_id
    for row in raw["facts_result"]["fact_card"]["formula_candidates"]:
        if row["candidate_id"]==fid:row["ppm_abs"]="4.9"
    altered=type(scored_state).model_validate(raw)
    assert score_candidates(altered)[0]["dimensions"]["formula_accuracy"]["score"]<original


@pytest.mark.parametrize("mutate",[
    lambda c:c["weights"].update(model_self=100),
    lambda c:c.update(fallback_ppm_tolerance=0),
    lambda c:c["assignment_factors"].update(weak=2),
])
def test_invalid_scoring_configuration_is_rejected(tmp_path,mutate):
    cfg=copy.deepcopy(load_scoring_config());mutate(cfg)
    path=tmp_path/"invalid.json";path.write_text(json.dumps(cfg),encoding="utf-8")
    with pytest.raises(ValueError):load_scoring_config(path)


def test_program_total_can_rank_above_a_higher_model_self_rating(scored_state):
    structures=[SimpleNamespace(candidate_id=k) for k in ["a","b"]]
    assessment=next(a for a in scored_state.validation_report.synthesis.candidate_assessments if a.target_kind=="structure")
    a=assessment.model_copy(update=dict(target_id="a",model_self_rating_pct=90))
    b=assessment.model_copy(update=dict(target_id="b",model_self_rating_pct=40))
    rows=rank_structures(structures,["a","b"],[a,b],program_scores={"a":50,"b":60})
    assert rows[0]["candidate"].candidate_id=="b" and rows[0]["self_score"]==40


def test_program_ranking_still_displays_when_s6_interpretation_is_unavailable(scored_state):
    from macfin.orchestration.core.service import render_report
    report=scored_state.validation_report.model_copy(update=dict(synthesis=None,synthesis_status="unavailable"))
    state=scored_state.validated_update(validation_report=report)
    text=render_report(state)
    assert "六维证据分" in text and "六维评分明细" in text
    assert "模型自评：未评分" in text and "综合分析未生成" in text
