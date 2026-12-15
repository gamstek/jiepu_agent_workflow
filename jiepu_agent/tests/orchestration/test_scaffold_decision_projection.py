from collections import defaultdict
from types import SimpleNamespace

import pytest

from macfin.orchestration.scaffold.scaffold_evidence_plan import (
    _material_comparison_gaps,
    with_scaffold_decision_projection,
)
from macfin.orchestration.spectrum.peak_relation_context import relation_view
from macfin.orchestration.core.schemas import FragmentRelationships


def _loss(key, source, target, target_peak):
    return dict(candidate_id=key, observation_id=f"obs-{key}", formula_candidate_id="f",
                source_kind="fragment" if source else "precursor", from_fragment_id=source, to_fragment_id=target,
                library_match_status="no_match", assignment_fields={"peak_id": target_peak})


def _fixture():
    direct_a = _loss("direct-a", None, "frag-a", "p-a")
    direct_b = _loss("direct-b", None, "frag-b", "p-b")
    secondary = _loss("secondary", "frag-a", "frag-b", "p-b")
    losses = [direct_a, direct_b, secondary]
    observations = [
        dict(observation_id=row["observation_id"], to_peak_id=row["assignment_fields"]["peak_id"])
        for row in losses
    ]
    candidates = [
        dict(formula_candidate_id="f", precursor_hypothesis_id="h", subtype=subtype, status="eligible")
        for subtype in ("flavone", "isoflavone")
    ]
    comparisons = [
        dict(formula_candidate_id="f", precursor_hypothesis_id="h", subtype="flavone",
             observation_status="available", template_status="eligible",
             diagnostic_hits=[{"peak_id": "unrelated"}], contrasting_channels=[])
    ]
    coverage = [dict(formula_candidate_id="f", precursor_hypothesis_id="h", peaks=[
        dict(peak_id="p-a", strict_loss_ids=["direct-a"]),
        dict(peak_id="p-b", strict_loss_ids=["direct-b", "secondary"]),
    ])]
    ledger = (SimpleNamespace(alternatives=[
        SimpleNamespace(loss_candidate_id=row["candidate_id"]) for row in losses
    ]),)
    packet = dict(strict_relations=losses, observations=observations, strict_relation_defaults={
        "precursor_hypothesis_id": "h"},
        fragments=[dict(candidate_id="frag-a", peak_id="p-a"), dict(candidate_id="frag-b", peak_id="p-b")],
        strong_peak_coverage=coverage, relation_selection={"displayed_strict_relations": 3}, paths=[])
    return dict(packet=packet, required_records=dict(strict_relations=losses, observations=observations,
                     raw_diagnostic_evidence=comparisons), candidates=candidates, full_review_reasons=[], ranking_gaps=[],
                loss_candidate_ids=[row["candidate_id"] for row in losses]), ledger


def test_projection_keeps_verified_endpoint_proofs_and_complete_ledger():
    plan, ledger = _fixture()
    projected = with_scaffold_decision_projection(plan, {}, composition_evidence=ledger)
    assert projected["loss_candidate_ids"] == ["direct-a", "direct-b"]
    assert projected["decision_projection"]["deferred_relation_ids"] == ["secondary"]
    witness = projected["decision_projection"]["arithmetic_witnesses"][0]
    assert (witness["source_direct_loss_id"], witness["target_direct_loss_id"]) == ("direct-a", "direct-b")
    assert projected["decision_projection"]["candidate_differences"][0]["diagnostic_peaks"] == ["unrelated"]
    assert projected["packet"]["strong_peak_coverage"][0]["peaks"][1]["strict_loss_ids"] == ["direct-b"]
    assert [row["observation_id"] for row in projected["packet"]["observations"]] == ["obs-direct-a", "obs-direct-b"]
    assert projected["required_records"] == plan["required_records"]
    assert projected["candidates"] == plan["candidates"]
    assert "decision_evidence" in projected["packet"]
    assert "decision_evidence" not in plan["packet"]
    assert plan["packet"]["strong_peak_coverage"][0]["peaks"][1]["strict_loss_ids"] == ["direct-b", "secondary"]


@pytest.mark.parametrize("protection", [
    "not_verified", "cross_branch", "rule_witness", "path", "library", "ambiguity",
    "unresolved_reference", "shadow",
])
def test_unverified_and_discriminating_rows_always_stay_in_input(protection):
    plan, ledger = _fixture()
    if protection == "not_verified":
        ledger[0].alternatives.pop()
    elif protection == "cross_branch":
        plan["packet"]["strict_relations"][0]["precursor_hypothesis_id"] = "another-hypothesis"
    elif protection == "rule_witness":
        plan["source_diagnostic_peaks"] = [("f", "h", "p-a")]
    elif protection == "path":
        plan["packet"]["paths"] = [{"loss_ids": ["obs-secondary"]}]
    elif protection == "library":
        plan["packet"]["strict_relations"][2]["library_match_status"] = "available"
    elif protection == "ambiguity":
        plan["packet"]["path_context"] = {"ambiguous_endpoint_pairs": [["p-a", "p-b"]]}
    elif protection == "unresolved_reference":
        plan["full_review_reasons"] = ["material_rival_diagnostic_source_unavailable"]
    result = with_scaffold_decision_projection(plan, {}, composition_evidence=ledger, enabled=protection != "shadow")
    assert result["packet"] == plan["packet"]
    assert result["loss_candidate_ids"] == plan["loss_candidate_ids"]
    assert result["decision_projection"]["deferred_relation_ids"] == []
    if protection == "shadow":
        assert result["decision_projection"]["projectable_relation_ids"] == ["secondary"]


@pytest.mark.parametrize("fid,hid,protected", [
    ("f", "h", True), (None, "h", True), ("f", "other", False), ("other", "h", False),
])
def test_ambiguity_only_protects_its_own_branch(fid, hid, protected):
    plan, ledger = _fixture()
    pairs = [["p-a", "p-b"]]
    plan["packet"]["path_context"] = dict(ambiguous_endpoint_pairs=pairs, branch_topology=[
        dict(formula_candidate_id=fid, precursor_hypothesis_id=hid, ambiguous_endpoint_pairs=pairs)])
    result = with_scaffold_decision_projection(plan, {}, composition_evidence=ledger)
    assert result["decision_projection"]["deferred_relation_ids"] == ([] if protected else ["secondary"])


@pytest.mark.parametrize("fid,expected", [("f", []), ("other", ["secondary"]), (None, [])])
def test_projection_checks_all_scoped_pairs_even_beyond_model_view(fid, expected):
    plan, ledger = _fixture()
    pairs = [[f"a{i:02}", "z"] for i in range(16)] + [["p-a", "p-b"]]
    relationships = FragmentRelationships(scope="full program record", branch_topology=[
        dict(formula_candidate_id=fid, precursor_hypothesis_id="h", branch_peak_ids=[],
             convergence_peak_ids=[], ambiguous_endpoint_pairs=pairs)],
        search_stats=dict(expanded=6000, expansion_limit_reached=True, paths_found=3000,
                          topology_complete=True, topology_transitions=42, topology_budget=60))
    context = relation_view(relationships)
    assert context["ambiguous_endpoint_count"] == 17 and context["ambiguous_endpoint_pairs"] == pairs[:16]
    assert "topology_transitions" not in context["search_stats"]
    assert len(relationships.branch_topology[0].ambiguous_endpoint_pairs) == 17
    plan["packet"]["path_context"] = context
    full = with_scaffold_decision_projection(plan, {}, composition_evidence=ledger, relationships=relationships)
    assert full["decision_projection"]["deferred_relation_ids"] == expected
    # A clipped view alone cannot prove the missing pair unambiguous.
    partial = with_scaffold_decision_projection(plan, {}, composition_evidence=ledger)
    assert partial["decision_projection"]["deferred_relation_ids"] == []
    assert partial["decision_projection"]["status"] == "kept_incomplete_topology"


@pytest.mark.parametrize("stats", [
    dict(expanded=6000, expansion_limit_reached=True, paths_found=100),
    dict(expanded=1000, expansion_limit_reached=False, paths_found=100, topology_complete=False),
])
def test_incomplete_topology_never_defers_secondary_relations(stats):
    plan, ledger = _fixture()
    relationships = FragmentRelationships(scope="bounded", search_stats=stats)
    plan["packet"]["path_context"] = relation_view(relationships)
    for source in (None, relationships):
        result = with_scaffold_decision_projection(plan, {}, composition_evidence=ledger, relationships=source)
        assert result["packet"] == plan["packet"]
        assert result["decision_projection"]["status"] == "kept_incomplete_topology"
        assert result["decision_projection"]["deferred_relation_ids"] == []


def test_material_gap_records_exact_peak_and_branch_bound_observation():
    active, other = ("f", "h"), ("other-formula", "other-hypothesis")
    comparison_rows = [
        dict(subtype="flavone", observation_status="available", diagnostic_hits=[],
             contrasting_channels=[dict(peak_id="p", source_class="flavanonol", channel="X")]),
        dict(subtype="flavanonol", observation_status="unavailable", diagnostic_hits=[], contrasting_channels=[]),
    ]
    branches = {(*active, "p"): [dict(candidate_id="active-frag", ppm_abs=1)],
                (*other, "p"): [dict(candidate_id="other-frag", ppm_abs=1)]}
    rel = defaultdict(list, {
        (*active, "p"): [_loss("bound", None, "active-frag", "p")],
        (*other, "p"): [_loss("wrong", None, "other-frag", "p")],
    })
    [gap] = _material_comparison_gaps({active: comparison_rows}, {}, rel, branches, {}, {})
    assert gap["witnesses"] == [
        dict(kind="contrasting_channel", peak_id="p", fragment_candidate_id="active-frag",
             loss_candidate_id="bound", observation_id="obs-bound", source_kind="precursor", channel="X",
             compared_subtype="flavone")
    ]
