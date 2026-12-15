"""Branch-bound preordering and reference filtering, before any model response."""

from copy import deepcopy

import pytest

from macfin.orchestration.spectrum.analysis_tools import MAX_CORE_DECOMPOSITIONS, excludes_methyl, scaffold_screen
from macfin.orchestration.scaffold.scaffold_channel_alignment import methyl_loss_channel, scope_reference_source
from macfin.orchestration.scaffold.scaffold_evidence_matrix import build_candidate_matrix, with_relative_channels
from macfin.orchestration.scaffold.scaffold_evidence_plan import _branch_sources, _order_candidates, build_scaffold_evidence_plan
from macfin.orchestration.core.schemas import FactCard, SpectrumInput


def test_priority_counts_distinct_strict_products_and_aligned_named_losses_only():
    branch = dict(formula_candidate_id="f", precursor_hypothesis_id="h")
    candidates = [dict(branch, status="eligible", subtype=name) for name in ("C", "B", "A")]
    candidates.extend([dict(branch, status="hard_conflict", subtype="before"),
                       dict(branch, status="template_gap", subtype="after")])
    peaks = [dict(peak_id=key, is_strong=key.startswith("s"), strict_fragment_ids=["ion"] if key != "s2" else [])
             for key in ("s1", "s2", "s3", "w1", "w2", "w3")]
    ref = dict(branch, adduct="[M+H]+", observation_status="available")
    observations = [
        dict(ref, subtype="C", diagnostic_hits=[dict(peak_id="s1", channel="1,3B+")] * 2),
        dict(ref, subtype="B", diagnostic_hits=[dict(peak_id=key, channel="0,2A+")
                                                for key in ("w1", "w1", "w2", "w3", "s2")]),
        dict(ref, subtype="A", diagnostic_hits=[dict(peak_id="s3", channel="[M-CO+H]+")]),
    ]
    relations = {("f", "h", "s3"): [dict(source_kind="precursor", loss_formula="H2O"),
                                     dict(source_kind="fragment", loss_formula="CO")],
                 ("f", "other", "s3"): [dict(source_kind="precursor", loss_formula="CO")]}
    coverage = [dict(branch, peaks=peaks)]
    _order_candidates(candidates, observations, coverage, relations)
    assert [(c["subtype"], c["strong_reference_peak_count"], c["weak_reference_peak_count"])
            for c in candidates] == [("C", 1, 0), ("A", 0, 0), ("B", 0, 3), ("after", 0, 0), ("before", 0, 0)]
    relations["f", "h", "s3"][0]["loss_formula"] = "CO"
    _order_candidates(candidates, observations, coverage, relations)
    assert [c["subtype"] for c in candidates][:3] == ["A", "C", "B"]
    assert candidates[0]["strong_reference_peak_count"] == 1


def test_only_explicit_methyl_losses_are_filtered_and_missing_composition_is_not_a_veto():
    hydroxy = dict(modifications=[dict(name="hydroxy", count=3)])
    assert excludes_methyl([hydroxy])
    for options in ([], [hydroxy] * MAX_CORE_DECOMPOSITIONS, [{}], [hydroxy, dict(modifications=[
            dict(name="other", count=1)])]):
        assert not excludes_methyl(options)
    for name in ("methoxy", "methyl"):
        assert not excludes_methyl([hydroxy, dict(modifications=[dict(name=name, count=1)])])
    for channel in ("[M-CH3+H]+", "[M-CH3-CO-H]-", "[M−CH₃+H]⁺", "[M-CO-2CH3+H]+"):
        assert methyl_loss_channel(channel)
    for channel in ("[M-CH3OH+H]+", "[M-CH4+H]+", "[M-COCH3+H]+", "0,2A+", None):
        assert not methyl_loss_channel(channel)


def test_cross_table_contrast_uses_the_originating_table_and_does_not_mutate_a_cached_source():
    hit = dict(peak_id="product", channel="[M-CH3+H]+")
    source = dict(subtype="A", diagnostic_hits=[hit],
                  contrasting_channels=[dict(hit, source_class="table_B"), dict(hit, source_class="table_C")],
                  missing_peak_applicability=dict(reference_table="table_A", rows=[]))
    original = deepcopy(source)
    filtered = scope_reference_source(source, {"table_B"})
    assert filtered["diagnostic_hits"] == source["diagnostic_hits"]
    assert filtered["contrasting_channels"] == [dict(hit, source_class="table_C")]
    assert filtered["composition_inapplicable"]["contrasting_channels"] == [dict(hit, source_class="table_B")]
    assert source == original


def test_filter_is_branch_local_before_ratios_and_limits_and_legacy_keeps_original_rows():
    formulas = [dict(candidate_id=fid, precursor_hypothesis_id=hid, formula=formula)
                for fid, hid, formula in (("f", "h", "C15H10O5"), ("g", "i", "C16H12O5"),
                                          ("k", "j", "C16H12O5"))]
    peaks = [dict(peak_id=pid, mz=mz, intensity=pct) for pid, mz, pct in (
        ("p0", "270.0522", ".21"), ("p1", "242.0578", ".07"), ("p2", "197.0599", ".31"),
        ("p3", "268.0376", "1"))]
    adducts = {"h": "[M+H]+", "i": "[M+H]+", "j": "[M-H]-"}
    screen = scaffold_screen(formulas, peaks, "[M+H]+", capture_source=True, precursor_adducts=adducts)
    legacy = scaffold_screen(formulas, peaks, "[M+H]+")
    f, g, k = [r for r in screen["rows"] if r["subtype"] == "isoflavone"]
    original = next(r for r in legacy["rows"] if r["subtype"] == "isoflavone" and r["formula_candidate_id"] == "f")
    assert original["diagnostic_reference_hit_count"] == g["diagnostic_reference_hit_count"] == 3
    assert original["intensity_ratios"] == g["intensity_ratios"]
    assert g["intensity_ratios"] and not f["intensity_ratios"]
    assert f["diagnostic_reference_hit_count"] == f["weak_diagnostic_peak_count"] == 1
    assert [h["peak_id"] for h in f["diagnostic_hits"]] == ["p2"]
    assert f["weak_diagnostic_hits"] == f["diagnostic_hits"]
    assert [h["peak_id"] for h in k["diagnostic_hits"] if h["channel"] == "[M-CH3-H]-"] == ["p3"]
    assert all(h["channel"].endswith("-") for h in k["diagnostic_hits"])
    source = next(r for r in screen["source_evidence"] if r["subtype"] == "isoflavone"
                  and r["formula_candidate_id"] == "f")
    assert {h["peak_id"] for h in source["composition_inapplicable"]["diagnostic_hits"]} == {"p0", "p1"}
    assert source["missing_peak_applicability"]["hard_veto_allowed"] is False


def test_replayed_screen_needs_all_options_from_same_branch():
    formula = dict(candidate_id="f", precursor_hypothesis_id="h", formula="C15H10O5")
    definition = dict(family_id="flavonoid", subtype="isoflavone", core_formula="C15H10O2")
    hit = dict(peak_id="p", channel="[M-CH3-CO+H]+")
    source = dict(definition, formula_candidate_id="f", precursor_hypothesis_id="h", adduct="[M+H]+",
                  diagnostic_hits=[hit], contrasting_channels=[], composition_option_count=1,
                  missing_peak_applicability=dict(reference_table="isoflavone", status="recorded", rows=[]))
    row = dict(definition, formula_candidate_id="f", composition_options=[
        dict(modifications=[dict(name="hydroxy", count=3)])])

    def projected(option):
        screen = dict(source_evidence=[source], catalog=[definition], rows=[option])
        _, sources = _branch_sources(screen, [formula], {"h": {"adduct": "[M+H]+"}}, [], [])
        return sources["f", "h", "isoflavone"]["diagnostic_hits"]

    assert projected(row) == []
    assert projected(dict(row, precursor_hypothesis_id="other")) == [hit]
    assert projected(dict(row, composition_options_truncated=True)) == [hit]
    source["composition_option_count"] = 2
    assert projected(row) == [hit]


@pytest.mark.parametrize("full", [False, True])
def test_raw_request_matrix_and_relative_channels_exclude_unavailable_methyl_steps(full):
    spectrum = SpectrumInput.from_peak_pairs(spectrum_id="coverage", precursor_mz="271.0601",
        declared_adduct="[M+H]+", pairs=(("271.0601", "100"), ("270.0522", ".21"), ("242.0578", ".07")))
    card = FactCard(fact_card_id="card", input_hash="input", spectrum=spectrum,
        evidence=[dict(evidence_id="screen", kind="tool", reference="screen")],
        precursor_hypotheses=[dict(hypothesis_id="h", mz="271.0601", adduct="[M+H]+",
            neutral_mass="270.0528", source="computed", evidence_refs=["screen"])],
        formula_candidates=[dict(candidate_id="f", precursor_hypothesis_id="h", formula="C15H10O5",
            exact_mass="270.0528", dbe="11", ppm_abs="0", evidence_refs=["screen"])],
        isotope_observed=dict(status="missing_input"), coverage=dict(not_computed_peak_ids=[
            p.peak_id for p in spectrum.peaks]))
    formulas = [f.model_dump(mode="json") for f in card.formula_candidates]
    screen = scaffold_screen(formulas, [p.model_dump(mode="json") for p in spectrum.peaks],
                             "[M+H]+", capture_source=True)
    payload = dict(allowed_evidence_ids=["screen"], rules=[], scaffold_screen=dict(
        rows=screen["rows"], evidence_refs=["screen"]))
    plan = build_scaffold_evidence_plan(card, formulas, screen, payload, composition_evidence=())
    assert len(plan["composition_inapplicable"][0]["diagnostic_hits"]) == 2
    # A non-methyl contrast may still match the co-observed precursor peak.
    assert all(pid == spectrum.peaks[0].peak_id for _, _, pid in plan["source_diagnostic_peaks"])
    for view in (plan["packet"], plan["required_records"]):
        assert "M-CH3" not in str(view["raw_diagnostic_evidence"])
        assert not view["conditions"]["hard_missing_peak_veto"]
    plan["full_review_reasons"] = ["test"] if full else []
    group, = with_relative_channels(build_candidate_matrix(plan, payload), plan)
    assert "isoflavone" in group["subtypes"]
    assert not group["differences"] and not group["pending"]
