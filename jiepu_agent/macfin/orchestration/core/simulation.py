"""Explicitly synthetic nodes for exercising control flow, never chemistry.

Real input peaks are preserved, but ALL calculations/checks below are mock data.
Do not connect these nodes to the production web service or score their answers.
"""
import argparse
from pathlib import Path

from .schemas import (
    CheckResult, Evidence, FactCard, FactsResult, FormulaAssessment, FormulaCandidate,
    ModificationAssessment, ModificationCandidate, ObservedIsotopes, PeakAssignment, PeakAudit,
    PeakAuditRow, PeakCoverage, PeakEvidenceLayers,
    PrecursorHypothesis, ScaffoldAssessment, ScaffoldCandidate, Stage,
    StructureCandidate, StructureCandidates, ValidationReport,RetrievalResult,LibrarySearch,
)
from .state import WorkflowState
from ..spectrum.validate_inputs import load_saved_prompt
from .workflow import Workflow


def mock_nodes(scenario="normal"):
    if scenario not in {"normal", "backtrack", "unknown"}:
        raise ValueError("unknown simulation scenario")

    def common(state):
        return dict(attempt_id=state.current_attempt_id, status="completed")

    def facts(state):
        card = FactCard(
            fact_card_id="mock-facts", input_hash=state.input_hash, spectrum=state.spectrum,
            evidence=(Evidence(evidence_id="mock-e1", kind="tool", reference="simulation:no-tools-executed"),),
            precursor_hypotheses=(PrecursorHypothesis(
                hypothesis_id="mock-h1", mz=state.spectrum.precursor_mz or "31.0542",
                adduct=state.spectrum.declared_adduct or "[M+H]+", neutral_mass="30.04695",
                source="computed", evidence_refs=("mock-e1",)),),
            formula_candidates=(FormulaCandidate(
                candidate_id="mock-f1", precursor_hypothesis_id="mock-h1", formula="C2H6",
                exact_mass="30.04695", dbe=0, ppm_abs=0, evidence_refs=("mock-e1",)),),
            isotope_observed=ObservedIsotopes(status="missing_input"),
            coverage=PeakCoverage(not_computed_peak_ids=tuple(p.peak_id for p in state.spectrum.peaks),
                                  reason="simulation only; no calculations executed"),
        )
        return FactsResult(**common(state), fact_card=card)

    def formula(state):
        return FormulaAssessment(**common(state), active_formula_ids=("mock-f1",))

    def retrieval(state):
        return RetrievalResult(**common(state),query_input_hash=state.input_hash,
            search=LibrarySearch(status="unavailable",sources=(),limitations=("synthetic; no library searched",),
                parameters=dict(precursor_ppm=5,fragment_ppm=5,min_matched_peaks=3,top_k=10,score_algorithm="sqrt_intensity_cosine_one_to_one_v1")))

    def scaffold(state):
        family = "mock-family-B" if state.backtrack_count else "mock-family-A"
        return ScaffoldAssessment(**common(state), candidates=(ScaffoldCandidate(
            candidate_id=f"mock-sc-{state.backtrack_count}", formula_candidate_id="mock-f1",
            family_id=family, applicability="applicable", tool_verdict="support",
            evidence_refs=("mock-e1",)),), alternative_family_ids=("mock-family-B",))

    def modification(state):
        status = "unknown" if scenario == "unknown" else (
            "fail" if scenario == "backtrack" and not state.backtrack_count else "pass")
        cid = f"mock-mod-{state.backtrack_count}"
        audit = None
        if status == "pass" and state.spectrum.peaks:
            peak = state.spectrum.peaks[0]
            row = PeakAuditRow(peak_id=peak.peak_id, relative_intensity_pct=10, is_strong=True,
                status="proposed", assignment=PeakAssignment(peak_id=peak.peak_id, channel="synthetic"),
                evidence_layers=PeakEvidenceLayers(ion_formula="pass"))
            audit = PeakAudit(target_id=cid, rows=(row,), evidence_refs=("mock-e1",))
        return ModificationAssessment(**common(state), candidates=(ModificationCandidate(
            candidate_id=cid, scaffold_candidate_id=state.scaffold_assessment.candidates[0].candidate_id,
            peak_audit=audit,
            consistency_checks=(CheckResult(check_id=f"mock-check-{state.backtrack_count}", target_id=cid,
                                            status=status, reason="synthetic consistency result", failure_scope="family",
                                            evidence_refs=("mock-e1",)),)),))

    def assembly(state):
        return StructureCandidates(**common(state), candidates=(StructureCandidate(
            candidate_id="mock-structure", modification_candidate_id=state.modification_assessment.candidates[0].candidate_id,
            smiles="CC", generation_source="simulation:not-a-real-structure-prediction",
            computed_formula="C2H6", smiles_validity="pass", formula_match="pass",
            evidence_refs=("mock-e1",)),))

    def report(state):
        if state.termination_reason:
            return ValidationReport(**common(state), decision="abstain", exit_reason=state.termination_reason,
                                    partial_findings=("synthetic partial findings; inspect upstream state",))
        return ValidationReport(**common(state), decision="candidate_set",
                                selected_structure_ids=tuple(c.candidate_id for c in state.structure_candidates.candidates),
                                exit_reason="simulation finished; not chemistry validation")

    return dict(zip(Stage, (facts, formula, retrieval, scaffold, modification, assembly, report)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path, nargs="+")
    parser.add_argument("--scenario", choices=("normal", "backtrack", "unknown"), default="normal")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    spectra = [load_saved_prompt(path) for path in args.inputs]
    args.output_dir.mkdir(parents=True, exist_ok=True)
    print("SIMULATION ONLY: mock calculations/checks, no API, no chemistry validation")
    for index, spectrum in enumerate(spectra, 1):
        initial = WorkflowState.from_spectrum(
            run_id=f"simulation-{index}-{args.scenario}", spectrum=spectrum,
            model_profile="mock:no-API-no-chemistry-validation")
        final = Workflow(mock_nodes(args.scenario)).run(initial)
        target = args.output_dir / f"simulation_{index:02d}_{args.scenario}.json"
        encoded = final.model_dump_json(indent=2)
        assert WorkflowState.model_validate_json(encoded) == final
        target.write_text(encoded, encoding="utf-8")
        trace = " -> ".join(a.stage_id.value for a in final.attempt_history)
        print(f"{spectrum.spectrum_id}: {trace}; backtracks={final.backtrack_count}; "
              f"decision={final.validation_report.decision} -> {target}")


if __name__ == "__main__":
    main()
