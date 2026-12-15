"""Synthetic context tests only; no chemical calculation or model request."""
from types import SimpleNamespace

from macfin.orchestration.core.real_nodes import RealNodes
from macfin.orchestration.core.schemas import (
    FactCard, FactsResult, FormulaCandidate, FragmentComputation, FragmentFormulaCandidate,
    ObservedIsotopes, PeakCoverage, PrecursorHypothesis, SpectrumInput, Stage,
)
from macfin.orchestration.llm.shared_context import FACT_SUMMARY_VERSION, compact_fact_card
from macfin.orchestration.core.state import WorkflowState


def example_state():
    spectrum = SpectrumInput.from_peak_pairs(spectrum_id="synthetic-context-only",
        pairs=(("20", "100"), ("21", "3"), ("22", "3.001"), ("23", "0.1"), ("24", "15")),
        precursor_mz="50", declared_adduct="[M+H]+")
    state = WorkflowState.from_spectrum(run_id="context-test", spectrum=spectrum)
    formulas = tuple(FormulaCandidate(candidate_id=f"f{i}", precursor_hypothesis_id="h1",
        formula=formula, exact_mass=mass, dbe=0, ppm_abs=1, evidence_refs=())
        for i, formula, mass in [(1, "C2H6O", 46), (2, "C2H4O", 44), (3, "C3H8O", 60)])
    # Multiple candidate assignments to the same peak count as one matched peak.
    fragments = tuple(FragmentFormulaCandidate(candidate_id=f"ff{i}", formula_candidate_id=fid,
        peak_id=pid, ion_formula="CH3", charge=1, ppm_abs=8 if i==4 else 1, evidence_refs=(),
        mass_match_tier="expanded" if i==4 else "strict")
        for i, (fid, pid) in enumerate([
            ("f1", "p0001"), ("f1", "p0001"), ("f1", "p0002"), ("f1", "p0003"),
            ("f2", "p0004")], 1))
    card = FactCard(schema_version="0.1", fact_card_id="synthetic-facts", input_hash=state.input_hash,
        spectrum=spectrum, precursor_hypotheses=(PrecursorHypothesis(hypothesis_id="h1", mz=50,
            adduct="[M+H]+", neutral_mass=49, source="user_declared", evidence_refs=()),),
        formula_candidates=formulas, fragment_formula_candidates=fragments,
        fragment_computations=(
            FragmentComputation(peak_id="p0001", formula_candidate_id="f1", status="available",
                                candidate_ids=("ff1","ff2"), reason="synthetic matches"),
            FragmentComputation(peak_id="p0005", formula_candidate_id="f1", status="no_match",
                                reason="synthetic computed without a match"),
            FragmentComputation(peak_id="p0005", formula_candidate_id="f3", status="not_run",
                                reason="synthetic not calculated"),
        ),
        isotope_observed=ObservedIsotopes(status="missing_input"),
        coverage=PeakCoverage(computed_peak_ids=tuple(p.peak_id for p in spectrum.peaks), reason="synthetic fixture"))
    return state.validated_update(current_stage=Stage.FORMULA,
        facts_result=FactsResult(attempt_id="context-test:S1:1", status="partial", fact_card=card))


def test_shared_summary_deduplicates_peaks_and_excludes_threshold_and_unmatched_peaks():
    card = example_state().facts_result.fact_card
    before = card.model_dump_json()
    summary = compact_fact_card(card)
    rows = {r["formula_candidate_id"]: r for r in summary["fragment_summary"]["by_formula"]}
    assert summary["summary_version"] == FACT_SUMMARY_VERSION
    assert summary["fragment_summary"]["strong_threshold_pct"] == 3
    assert rows["f1"]["matched_peak_count"] == 3 and rows["f1"]["candidate_count"] == 4
    assert rows["f1"]["strong_matched_peak_ids"] == ["p0001", "p0003"]
    assert rows["f1"]["strict_strong_matched_peak_ids"] == ["p0001"]
    assert rows["f1"]["expanded_strong_matched_peak_ids"] == ["p0003"]
    assert rows["f1"]["weak_matched_peak_ids"] == ["p0002"]
    assert rows["f2"]["weak_matched_peak_ids"] == ["p0004"]
    assert rows["f2"]["matched_peak_count"] == rows["f2"]["candidate_count"] == 1
    assert not rows["f3"]["matched_peak_count"] and not rows["f3"]["candidate_count"]
    assert not rows["f2"]["strong_matched_peak_ids"] and not rows["f3"]["strong_matched_peak_ids"]
    assert len(summary["peaks"]) == 5 and len(summary["fragment_candidates"]["rows"]) == 5
    assert card.model_dump_json() == before


def test_s2_receives_only_shared_fragment_support_without_tool_or_model_calls():
    state = example_state()
    def unexpected(*args, **kwargs):
        raise AssertionError("Context assembly must not request calculations or a model")
    node = RealNodes(SimpleNamespace(request=unexpected), SimpleNamespace(call=unexpected),
        memory_config={"mode": "disabled"})
    node.rules = SimpleNamespace(retrieve=lambda *args, **kwargs: (), last_selection={})
    payload, evidence = node._payload(state, Stage.FORMULA)
    assert "fragment_support_summary" not in payload
    assert payload["fact_card"] == compact_fact_card(state.facts_result.fact_card)
    assert payload["fact_card"]["fragment_summary"]["by_formula"][0]["strong_matched_peak_ids"] == ["p0001", "p0003"]
    assert not evidence
