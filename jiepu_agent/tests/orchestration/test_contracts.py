"""Offline contract tests. Synthetic chemistry values are not a validation run."""
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from macfin.orchestration.core.schemas import (
    CheckResult, CheckStatus, Evidence, FactCard, FactsResult, FormulaAssessment,
    FormulaCandidate, IsotopePeak, ModificationAssessment, ModificationCandidate,
    NeutralLossObservation, ObservedIsotopes, PeakCoverage, PrecursorHypothesis,
    ScaffoldAssessment, ScaffoldCandidate, SpectrumInput, Stage, StructureCandidate,
    StructureCandidates, ValidationReport,
)
from macfin.orchestration.core.state import (
    AttemptRecord, StageRuntime, WorkflowPolicy, WorkflowState, spectrum_input_hash,
)


@pytest.fixture
def spectrum():
    return SpectrumInput.from_peak_pairs(
        spectrum_id="synthetic-contract-test",
        pairs=(("255.0649871826172", "100"), ("199.0753173828125", "20")),
        precursor_mz="255.0649", declared_adduct="[M+H]+",
        precursor_source="user_declared",
    )


@pytest.fixture
def card(spectrum):
    return FactCard(
        fact_card_id="facts-test", input_hash=spectrum_input_hash(spectrum), spectrum=spectrum,
        evidence=(Evidence(evidence_id="e1", kind="input", reference="synthetic:test"),),
        precursor_hypotheses=(PrecursorHypothesis(
            hypothesis_id="h1", mz="255.0649", adduct="[M+H]+", neutral_mass="254.0576",
            source="user_declared", evidence_refs=("e1",)),),
        formula_candidates=(FormulaCandidate(
            candidate_id="f1", precursor_hypothesis_id="h1", formula="C15H10O4",
            exact_mass="254.05791", dbe=11, ppm_abs="1.12", evidence_refs=("e1",)),),
        isotope_observed=ObservedIsotopes(status="missing_input"),
        coverage=PeakCoverage(not_computed_peak_ids=("p0001", "p0002")),
    )


def populated_state(spectrum, card):
    return WorkflowState.from_spectrum(run_id="test", spectrum=spectrum).validated_update(
        facts_result=FactsResult(attempt_id="s1-1", status="completed", fact_card=card),
        formula_assessment=FormulaAssessment(attempt_id="s2-1", status="completed", active_formula_ids=("f1",)),
        scaffold_assessment=ScaffoldAssessment(attempt_id="s3-1", status="partial", candidates=(
            ScaffoldCandidate(candidate_id="sc1", formula_candidate_id="f1", family_id="test-family"),)),
        modification_assessment=ModificationAssessment(attempt_id="s4-1", status="partial", candidates=(
            ModificationCandidate(candidate_id="m1", scaffold_candidate_id="sc1"),)),
        structure_candidates=StructureCandidates(attempt_id="s5-1", status="partial", candidates=(
            StructureCandidate(candidate_id="st1", modification_candidate_id="m1", smiles="CC",
                               generation_source="synthetic:not-a-chemistry-test"),)),
    )


def test_peak_precision_and_scale(spectrum):
    assert spectrum.peaks[0].mz == Decimal("255.0649871826172")
    assert [p.peak_id for p in spectrum.peaks] == ["p0001", "p0002"]
    assert [p.relative_intensity_pct for p in spectrum.peaks] == [100, 20]
    assert spectrum.retention_time_unit == "unknown"
    assert spectrum.collision_energies_ev == ()


@pytest.mark.parametrize("pairs", [(), (("-1", "100"),), (("1", "0"),),
                                  (("NaN", "100"),), (("1", "Infinity"),)])
def test_invalid_peaks(pairs):
    with pytest.raises(ValueError):
        SpectrumInput.from_peak_pairs(spectrum_id="bad", pairs=pairs)


def test_wrong_intensity_scale_is_rejected(spectrum):
    payload = spectrum.model_dump()
    payload["peaks"][0]["relative_intensity_pct"] = Decimal("1")
    with pytest.raises(ValidationError, match="base-peak"):
        SpectrumInput.model_validate(payload)


def test_published_facts_are_deeply_frozen(card):
    with pytest.raises(ValidationError, match="frozen"):
        card.formula_candidates[0].formula = "C1"
    with pytest.raises(TypeError):
        card.spectrum.peaks[0] = card.spectrum.peaks[1]


def test_unknown_fields_are_not_silently_accepted(spectrum):
    with pytest.raises(ValidationError, match="extra_forbidden"):
        SpectrumInput.model_validate({**spectrum.model_dump(), "isotope_confirmed": True})


def test_missing_isotopes_cannot_include_a_measured_pattern():
    with pytest.raises(ValidationError, match="cannot contain peaks"):
        ObservedIsotopes(status="missing_input", peaks=(
            IsotopePeak(offset_da=0, relative_abundance_pct=100),))
    with pytest.raises(ValidationError, match="provenance"):
        ObservedIsotopes(status="available", peaks=(
            IsotopePeak(offset_da=0, relative_abundance_pct=100),))


def test_empty_loss_matches_are_not_an_execution_error():
    observation = NeutralLossObservation(
        observation_id="n1", precursor_hypothesis_id="h1", to_peak_id="p0002",
        delta_da="170.0213", tolerance_mda=5, match_status="no_match")
    assert observation.matches == ()
    with pytest.raises(ValidationError, match="non-empty"):
        NeutralLossObservation.model_validate({**observation.model_dump(), "match_status": "available"})


@pytest.mark.parametrize("target,field,value,expected", [
    ("formula_candidates", "precursor_hypothesis_id", "missing", "precursor"),
    ("formula_candidates", "evidence_refs", ("missing",), "evidence"),
])
def test_dangling_fact_references(card, target, field, value, expected):
    payload = card.model_dump()
    payload[target][0][field] = value
    with pytest.raises(ValidationError, match=expected):
        FactCard.model_validate(payload)


def test_peak_coverage_cannot_hide_or_double_count_peaks(card):
    for coverage in ({"computed_peak_ids": ["p0001"]},
                     {"computed_peak_ids": ["p0001"], "not_computed_peak_ids": ["p0001", "p0002"]}):
        with pytest.raises(ValidationError, match="partition"):
            FactCard.model_validate({**card.model_dump(), "coverage": coverage})


def test_state_json_roundtrip(spectrum, card):
    state = populated_state(spectrum, card)
    restored = WorkflowState.model_validate_json(state.model_dump_json())
    assert restored == state
    assert restored.structure_candidates.candidates[0].smiles_validity == CheckStatus.NOT_RUN


def test_candidate_lineage_cannot_cross_inputs(spectrum, card):
    state = populated_state(spectrum, card)
    with pytest.raises(ValidationError, match="active formula"):
        state.validated_update(formula_assessment=FormulaAssessment(
            attempt_id="s2-2", status="partial", active_formula_ids=()))
    with pytest.raises(ValidationError, match="input_hash"):
        state.validated_update(input_hash="wrong")


def test_published_fact_card_cannot_be_removed_or_replaced(spectrum, card):
    state = populated_state(spectrum, card)
    with pytest.raises(ValueError, match="cannot be replaced"):
        state.validated_update(facts_result=None)
    changed = FactCard.model_validate({**card.model_dump(), "fact_card_id": "replacement"})
    with pytest.raises(ValueError, match="cannot be replaced"):
        state.validated_update(facts_result=FactsResult(
            attempt_id="s1-2", status="completed", fact_card=changed))


def test_state_updates_reuse_only_frozen_facts_and_keep_evidence_checks(spectrum, card):
    state = populated_state(spectrum, card)
    now = datetime.now(timezone.utc)
    history = tuple(AttemptRecord(stage_id=result.stage_id, attempt_id=result.attempt_id,
                                  attempt_number=1, started_at=now, finished_at=now,
                                  outcome=result.status, result=result)
                    for result in (state.facts_result, state.scaffold_assessment))
    state = state.validated_update(attempt_history=history)
    updated = state.validated_update(run_status="running")
    assert updated == WorkflowState.model_validate(dict(state.model_dump(), run_status="running"))
    assert updated.facts_result.fact_card is state.facts_result.fact_card
    assert updated.attempt_history[0].result.fact_card is state.attempt_history[0].result.fact_card
    assert updated.attempt_history[1].result is not state.attempt_history[1].result
    with pytest.raises(ValidationError, match="evidence IDs must be unique"):
        updated.validated_update(evidence_registry=card.evidence)


def test_unvalidated_structure_cannot_be_selected(spectrum, card):
    state = populated_state(spectrum, card)
    report = ValidationReport(attempt_id="s6-1", status="completed", decision="candidate_set",
                              selected_structure_ids=("st1",), exit_reason="synthetic")
    with pytest.raises(ValidationError, match="must pass"):
        state.validated_update(validation_report=report)
    abstention = ValidationReport(attempt_id="s6-1", status="partial", decision="abstain",
                                  exit_reason="program validation not executed")
    assert state.validated_update(validation_report=abstention).validation_report.decision == "abstain"


def test_policy_budgets_and_initial_state(spectrum):
    first = WorkflowState.from_spectrum(run_id="a", spectrum=spectrum)
    second = WorkflowState.from_spectrum(run_id="b", spectrum=spectrum)
    assert len(first.stages) == len(Stage) and all(r.status == "not_run" for r in first.stages)
    assert first.input_hash == second.input_hash
    with pytest.raises(ValidationError):
        WorkflowPolicy(max_retries_per_stage=3)
    with pytest.raises(ValidationError, match="backtrack budget"):
        first.validated_update(backtrack_count=2)
    with pytest.raises(ValidationError, match="attempt budget"):
        first.validated_update(stages=tuple(StageRuntime(stage_id=s, attempts=4 if s == Stage.FACTS else 0)
                                          for s in Stage))
    assert second.backtrack_count == 0


def test_six_distinct_runtime_entries_required(spectrum):
    state = WorkflowState.from_spectrum(run_id="a", spectrum=spectrum)
    with pytest.raises(ValidationError, match="each stage"):
        state.validated_update(stages=(StageRuntime(stage_id=Stage.FACTS),) * 6)


def test_stage_evidence_and_rules_must_exist(spectrum, card):
    state = populated_state(spectrum, card)
    for fields, message in (({"evidence_refs": ("missing",)}, "evidence ID"),
                            ({"rule_refs": ("e1",)}, "rule ID")):
        result = FormulaAssessment(attempt_id="s2-2", status="partial",
                                   active_formula_ids=("f1",), **fields)
        with pytest.raises(ValidationError, match=message):
            state.validated_update(formula_assessment=result)


def test_a_failed_final_check_cannot_be_hidden_by_valid_smiles(spectrum, card):
    state = populated_state(spectrum, card)
    # These declared checks are synthetic; no RDKit or chemistry execution occurs.
    structure = StructureCandidate(
        candidate_id="st1", modification_candidate_id="m1", smiles="CC",
        generation_source="synthetic", computed_formula="C2H6",
        smiles_validity="pass", formula_match="pass")
    state = state.validated_update(structure_candidates=StructureCandidates(
        attempt_id="s5-2", status="completed", candidates=(structure,)))
    report = ValidationReport(
        attempt_id="s6-1", status="completed", decision="candidate_set",
        selected_structure_ids=("st1",), exit_reason="synthetic",
        checks=(CheckResult(check_id="c1", target_id="st1", status="fail", reason="synthetic conflict"),))
    with pytest.raises(ValidationError, match="failed validation"):
        state.validated_update(validation_report=report)
