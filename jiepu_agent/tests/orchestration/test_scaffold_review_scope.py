from collections import defaultdict

import pytest

from macfin.orchestration.scaffold.scaffold_evidence_plan import _material_comparison_gaps


@pytest.mark.parametrize("bound_to_rival, expected", [(False, []), (True, ["flavanonol"])])
def test_missing_source_needs_an_observed_contrast_bound_to_the_competing_branch(bound_to_rival, expected):
    active = ("f1", "h1")
    other = ("f2", "h2")
    inspected = dict(subtype="flavone", observation_status="available", diagnostic_hits=[],
                     contrasting_channels=[dict(peak_id="p1", source_class="flavanonol")])
    missing = dict(subtype="flavanonol", observation_status="unavailable", diagnostic_hits=[], contrasting_channels=[])
    unrelated = dict(missing, subtype="chalcone")
    strict = dict(ppm_abs=2)
    fragments = {(*(active if bound_to_rival else other), "p1"): [strict]}

    gaps = _material_comparison_gaps({active: [inspected, missing, unrelated]}, {}, {}, fragments, {}, {})

    assert [row["subtype"] for row in gaps] == expected
    assert all((row["formula_candidate_id"], row["precursor_hypothesis_id"]) == active for row in gaps)


@pytest.mark.parametrize("shared_support, expected", [(False, ["chalcone"]), (True, [])])
def test_only_distinguishing_strict_unit_loss_makes_missing_source_material(shared_support, expected):
    branch = ("f1", "h1")
    indexed = dict(observation_status="available", diagnostic_hits=[], contrasting_channels=[])
    hypotheses = {"h1": {"mz": "300"}}
    peaks = {"p1": {"mz": "280", "relative_intensity_pct": "40"}}
    relations = {(*branch, "p1"): [dict(candidate_id="loss1", source_kind="precursor")]}
    match = {"loss_candidate_id": "loss1"}
    screen = {"rows": [dict(formula_candidate_id="f1", subtype="chalcone", direct_unit_loss_matches=[match]),
                       dict(formula_candidate_id="f1", subtype="flavone",
                            direct_unit_loss_matches=[match] if shared_support else [])]}
    comparisons = {branch: [dict(indexed, subtype="flavone"),
                            dict(indexed, subtype="chalcone", observation_status="unavailable")]}

    gaps = _material_comparison_gaps(comparisons, screen, relations, defaultdict(list), peaks, hypotheses)

    assert [row["subtype"] for row in gaps] == expected
