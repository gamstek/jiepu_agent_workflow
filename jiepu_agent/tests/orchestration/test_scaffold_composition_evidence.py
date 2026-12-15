"""Program evidence stays separate from model assignments and keeps its sources."""

from decimal import Decimal
from types import SimpleNamespace

import pytest

from macfin.orchestration.spectrum.calculations import calc, formula_counts
from macfin.orchestration.scaffold.scaffold_composition_evidence import (
    preserve_rule_hypothesis_compositions, program_composition_evidence,
)
from macfin.orchestration.scaffold.scaffold_evidence_plan import build_scaffold_evidence_plan
from macfin.orchestration.core.schemas import FactCard, PeakAssignment, PeakAudit, ScaffoldAssessment, SpectrumInput


def exact(formula):
    return Decimal(str(calc._cf.calc_exact_mass(formula_counts(formula))))


def composition_card():
    neutral_mass = exact("C16H12O5")
    precursor_mz = neutral_mass + Decimal(str(calc.ADDUCTS_POS["[M+H]+"]))
    source_mz = precursor_mz - exact("CH2")
    target_mz = precursor_mz - exact("CH3")
    spectrum = SpectrumInput.from_peak_pairs(spectrum_id="fixture", precursor_mz=precursor_mz,
        declared_adduct="[M+H]+", pairs=((str(source_mz), "100"), (str(target_mz), "2")))
    source_peak, target_peak = (peak.peak_id for peak in spectrum.peaks)
    fragments = [
        dict(candidate_id=fragment_id, formula_candidate_id="f", peak_id=peak_id, ion_formula=ion_formula,
             charge=1, ppm_abs="0", mass_match_tier="strict", evidence_refs=["fragment-evidence"])
        for fragment_id, peak_id, ion_formula in (("ff-source", source_peak, "C15H11O5"),
                                                  ("ff-target", target_peak, "C15H10O5"))
    ]
    observations = [
        dict(observation_id=identifier, precursor_hypothesis_id="h", from_peak_id=from_peak_id,
             to_peak_id=target_peak, delta_da=delta, tolerance_mda="5", match_status="no_match",
             evidence_refs=["observation-evidence"])
        for identifier, from_peak_id, delta in (("obs-direct", None, precursor_mz - target_mz),
                                                ("obs-fragment", source_peak, source_mz - target_mz))
    ]
    losses = [
        dict(candidate_id=identifier, observation_id=observation_id, formula_candidate_id="f",
             from_fragment_id=source_id, to_fragment_id="ff-target", loss_formula=formula,
             exact_mass=exact(formula), error_mda=abs(delta - exact(formula)) * 1000,
             library_match_status="no_match", evidence_refs=["loss-evidence"])
        for (identifier, observation_id, source_id, formula), delta in zip(
            (("floss-direct", "obs-direct", None, "CH3"),
             ("floss-fragment", "obs-fragment", "ff-source", "H")),
            (precursor_mz - target_mz, source_mz - target_mz))
    ]
    return FactCard(fact_card_id="card", input_hash="input", spectrum=spectrum,
        evidence=[dict(evidence_id=key, kind="tool", reference=key)
                  for key in ("fragment-evidence", "observation-evidence", "loss-evidence", "formula-evidence")],
        precursor_hypotheses=[dict(hypothesis_id="h", mz=precursor_mz, adduct="[M+H]+",
            neutral_mass=neutral_mass, source="computed", evidence_refs=["formula-evidence"])],
        formula_candidates=[dict(candidate_id="f", precursor_hypothesis_id="h", formula="C16H12O5",
            exact_mass=neutral_mass, dbe="11", ppm_abs="0", evidence_refs=["formula-evidence"])],
        fragment_formula_candidates=fragments, neutral_losses=observations, formula_loss_candidates=losses,
        isotope_observed=dict(status="missing_input"), coverage=dict(computed_peak_ids=(source_peak, target_peak)))


def test_preserves_computed_weak_peak_alternatives_with_original_facts():
    card = composition_card()
    assert card.spectrum.peaks[1].relative_intensity_pct == 2
    groups = program_composition_evidence(card, ("f",))
    (group,) = groups
    assert (group.formula_candidate_id, group.precursor_hypothesis_id, group.peak_id, group.observed_mz) == (
        "f", "h", card.spectrum.peaks[1].peak_id, card.spectrum.peaks[1].mz)
    direct, indirect = group.alternatives
    assert (direct.source_kind, direct.source_mz, direct.loss_formula, direct.error_mda) == (
        "precursor", card.precursor_hypotheses[0].mz, "CH3", card.formula_loss_candidates[0].error_mda)
    assert (indirect.source_kind, indirect.from_peak_id, indirect.from_fragment_id, indirect.source_mz) == (
        "fragment", card.spectrum.peaks[0].peak_id, "ff-source", card.spectrum.peaks[0].mz)
    assert indirect.observation_id == "obs-fragment"
    assert all(set(alt.evidence_refs) == {"fragment-evidence", "observation-evidence", "loss-evidence",
                                        "formula-evidence"} for alt in group.alternatives)
    result = ScaffoldAssessment(attempt_id="S3-fixture", status="partial", program_composition_evidence=groups)
    assert not result.peak_audits and not result.candidates
    assert ScaffoldAssessment.model_validate_json(result.model_dump_json()) == result


def test_requires_strict_source_and_active_formula_and_checks_the_composition():
    card = composition_card()
    revised = card.model_dump()
    revised["fragment_formula_candidates"][0].update(ppm_abs="7", search_tolerance_ppm="20",
                                                    mass_match_tier="expanded")
    card = FactCard.model_validate(revised)
    (group,) = program_composition_evidence(card, ("f",))
    assert [alternative.loss_candidate_id for alternative in group.alternatives] == ["floss-direct"]
    assert program_composition_evidence(card, ("inactive-f",)) == ()
    revised["formula_loss_candidates"][0]["loss_formula"] = "H2O"
    assert program_composition_evidence(FactCard.model_validate(revised), ("f",)) == ()


@pytest.mark.parametrize(("source_ppm", "target_ppm", "expected_ids"), [
    ("5", "5", {"floss-direct", "floss-fragment"}),
    ("7", "5", {"floss-direct"}),
    ("5", "7", set()),
    ("7", "7", set()),
])
def test_short_and_full_review_select_strict_relations_from_the_ledger(source_ppm, target_ppm, expected_ids):
    revised = composition_card().model_dump()
    for fragment, ppm in zip(revised["fragment_formula_candidates"], (source_ppm, target_ppm)):
        fragment.update(ppm_abs=ppm, search_tolerance_ppm="20", mass_match_tier="strict" if ppm == "5" else "expanded")
    card = FactCard.model_validate(revised)
    ledger = program_composition_evidence(card, ("f",))
    definition = dict(subtype="flavone", family_id="flavonoid", core_formula="C15H10O2")
    screen = dict(evidence_refs=["formula-evidence"], catalog=[definition], source_evidence=[dict(
        definition, formula_candidate_id="f", precursor_hypothesis_id="h", adduct="[M+H]+",
        composition_option_count=1, diagnostic_hits=[], contrasting_channels=[],
        missing_peak_applicability=dict(status="available"))])
    plan = build_scaffold_evidence_plan(card, card.formula_candidates, screen,
        {"allowed_evidence_ids": [item.evidence_id for item in card.evidence]}, composition_evidence=ledger,
        additional_diagnostic_peaks={("f", "h"): tuple(peak.peak_id for peak in card.spectrum.peaks)})

    assert not plan["full_review_reasons"]
    assert {alt.loss_candidate_id for group in ledger for alt in group.alternatives} == expected_ids
    for view in (plan["packet"], plan["required_records"]):
        assert {row["candidate_id"] for row in view["strict_relations"]} == expected_ids
        assert {fragment["candidate_id"] for fragment in view["fragments"] if fragment["mass_match_tier"] == "expanded"} == {
            name for name, ppm in (("ff-source", source_ppm), ("ff-target", target_ppm)) if ppm == "7"
        }


@pytest.mark.parametrize("binding_changes", [
    {}, {"loss_observation_id": "another-observation"}, {"fragment_candidate_id": "ff-unbound"},
])
def test_keeps_program_composition_separate_from_same_peak_rule_hypothesis(binding_changes):
    (group,) = program_composition_evidence(composition_card(), ("f",))
    direct = group.alternatives[0].model_copy(update={"loss_candidate_id": "floss-000000000001"})
    group = group.model_copy(update={"alternatives": (direct,)})
    assignment = PeakAssignment(peak_id=group.peak_id, loss_candidate_id=direct.loss_candidate_id,
        fragment_candidate_id=direct.fragment_candidate_id, loss_observation_id=direct.observation_id,
        channel="条款待核", rule_refs=("r",), explanation_basis="rule_hypothesis")
    assignment = assignment.model_copy(update=binding_changes)
    audit = PeakAudit(target_id="candidate", rows=[dict(peak_id=group.peak_id, relative_intensity_pct=2,
        is_strong=False, status="proposed", assignment=assignment, evidence_layers={"rule_applicability": "unknown"})])
    audits = [audit]
    candidate = SimpleNamespace(candidate_id="candidate", formula_candidate_id="f")
    effects = preserve_rule_hypothesis_compositions([candidate], audits, (group,))
    actual = audits[0].rows[0]
    assert actual.assignment == assignment and actual.status == "proposed"
    assert actual.evidence_layers.rule_applicability.value == "unknown"
    if binding_changes:
        assert effects == []
        assert actual.program_composition_assignment is None
    else:
        assert effects == [dict(candidate_id="candidate", peak_id=group.peak_id,
                                loss_candidate_id=direct.loss_candidate_id)]
        assert actual.program_composition_assignment.explanation_basis == "composition_relation"
        assert actual.program_composition_assignment.rule_refs == ()
        assert actual.program_composition_assignment.loss_observation_id == direct.observation_id
