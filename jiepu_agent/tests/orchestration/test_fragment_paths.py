"""Graph fixtures exercise set and binding semantics, not chemical feasibility."""
from itertools import combinations
from types import SimpleNamespace

import pytest

from macfin.orchestration.spectrum.analysis_tools import basic_peak_relationships, fragment_relationships, peak_assignment_audit
from macfin.orchestration.spectrum.fragment_paths import path_search_inputs
from macfin.orchestration.spectrum.peak_relation_context import relation_view
from macfin.orchestration.core.schemas import FragmentRelationships


def edge(key, source, target, *library, h="h1"):
    return dict(observation_id=key, precursor_hypothesis_id=h, from_peak_id=source, to_peak_id=target,
                delta_da=28, match_status="available" if library else "no_match",
                matches=[dict(formula=label) for label in library])


def diff(key, fid, label, source=None, target=None):
    return dict(candidate_id=f"{key}-{fid}-{source}-{target}", observation_id=key,
                formula_candidate_id=fid, loss_formula=label, from_fragment_id=source,
                to_fragment_id=target)


def test_two_single_edges_are_neither_a_fork_nor_a_merge_nor_ambiguous():
    losses = [edge("a", "p1", "p2", "CO"), edge("b", "p1", "p2", "CO", h="h2")]
    data = fragment_relationships(losses)
    assert data["branch_peak_ids"] == data["convergence_peak_ids"] == data["ambiguous_endpoint_pairs"] == []
    assert not fragment_relationships([losses[0], edge("c", "p2", "p3", "CO", h="h2")])["paths"]


def test_only_surviving_formula_supplies_labels_even_on_a_library_match():
    for library in ((), ("CO", "N2")):
        losses = [edge("a", "p1", "p2", *library), edge("b", "p2", "p3")]
        rows = [diff("a", "f1", "CO"), diff("a", "f2", "N2"), diff("b", "f1", "N2")]
        path, = fragment_relationships(losses, formula_losses=rows)["paths"]
        assert path["formula_candidate_ids"] == ["f1"]
        assert path["possible_loss_formulas"] == [["CO"], ["N2"]]
        assert path["repeated_loss_formulas"] == []
        assert path["formula_loss_candidate_ids"] == [rows[0]["candidate_id"], rows[2]["candidate_id"]]


def test_ion_continuity_filters_alternatives_and_keeps_distinct_bound_paths():
    losses = [edge("a", None, "p1"), edge("b", "p1", "p2"), edge("c", "p2", "p3")]
    rows = [diff("a", "f1", "CO", None, "x"), diff("a", "f1", "N2", None, "y"),
            diff("b", "f1", "N2", "x", "z"), diff("b", "f1", "CO", "y", "w"),
            diff("c", "f1", "CO", "z", "v"), diff("a", "f2", "N2", None, "u"),
            diff("b", "f2", "N2", "u", "t")]
    data = fragment_relationships(losses, formula_losses=rows)
    paths = data["paths"]
    assert len(paths) == len({p["path_id"] for p in paths}) == 5
    assert not data["ambiguous_endpoint_pairs"]
    triples = [p for p in paths if len(p["loss_ids"]) == 3]
    assert len(triples) == 1 and triples[0]["fragment_candidate_ids"] == [None, "x", "z", "v"]
    assert triples[0]["possible_loss_formulas"] == [["CO"], ["N2"], ["CO"]]
    assert triples[0]["repeated_loss_formulas"] == ["CO"]
    assert all(not p["repeated_loss_formulas"] for p in paths
               if p["formula_candidate_ids"] == ["f1"] and len(p["loss_ids"]) == 2)
    graph = basic_peak_relationships(losses, rows)
    graph["edges"].reverse()
    for item in graph["edges"]:
        item["formula_loss_candidate_ids"].reverse()
    assert fragment_relationships(basic_relationships=graph, formula_losses=rows[::-1]) == data
    FragmentRelationships.model_validate(data)


def test_topology_and_direct_vs_indirect_ambiguity_are_branch_local():
    losses = [edge("a", None, "p1"), edge("b", "p1", "p2"), edge("c", None, "p2")]
    rows = [diff("a", "f1", "CO"), diff("b", "f1", "N2"), diff("c", "f2", "X")]
    data = fragment_relationships(losses, formula_losses=rows)
    assert data["branch_peak_ids"] == data["convergence_peak_ids"] == data["ambiguous_endpoint_pairs"] == []
    rows.append(diff("c", "f1", "X"))
    data = fragment_relationships(losses, formula_losses=rows)
    assert data["branch_peak_ids"] == [None] and data["convergence_peak_ids"] == ["p2"]
    assert data["ambiguous_endpoint_pairs"] == [[None, "p2"]]
    scoped = relation_view(FragmentRelationships(**data), active_formula_ids=("f2",))
    assert scoped["paths"] == scoped["branch_peak_ids"] == scoped["ambiguous_endpoint_pairs"] == []


def test_library_step_does_not_clear_a_binding_or_claim_strict_composition():
    losses = [edge("a", None, "p1"), edge("b", "p1", "p2", "CO"), edge("c", "p2", "p3")]
    rows = [diff("a", "f1", "N2", None, "i1"), diff("c", "f2", "CO", "i2", "i3")]
    paths = fragment_relationships(losses, formula_losses=rows)["paths"]
    assert {tuple(p["loss_ids"]) for p in paths} == {("a", "b"), ("b", "c")}
    first = next(p for p in paths if p["loss_ids"][0] == "a")
    assert first["edge_evidence_kinds"] == ["formula_difference", "library_match"]
    assert first["formula_loss_candidate_ids"] == [rows[0]["candidate_id"], None]
    assert first["fragment_candidate_ids"] == [None, "i1", None]


def test_high_fan_out_and_small_budgets_leave_room_for_a_late_branch():
    losses = [edge("a", None, "hub")]
    rows = [diff("a", "many", "CO")]
    for i in range(110):
        losses.append(edge(str(i), "hub", f"b{i}"))
        rows.append(diff(str(i), "many", "CO"))
    losses += [edge("late", None, "x"), edge("tail", "x", "y")]
    rows += [diff("late", "rare", "N2"), diff("tail", "rare", "H2O")]
    intensities = {"hub": 100, "b109": 90}
    small = fragment_relationships(losses, intensities, formula_losses=rows, max_expansions=4, max_paths=2)
    assert [p["peak_ids"] for p in small["paths"]] == [[None, "hub", "b109"], [None, "x", "y"]]
    stats = small["search_stats"]
    assert (stats["expanded"], stats["expansion_limit_reached"], stats["paths_found"]) == (4, True, 2)
    assert stats["branches_with_paths"] == 2 and stats["stop_reason"] == "expansion_limit"
    data = fragment_relationships(losses, intensities, formula_losses=rows)
    assert len(data["paths"]) == 80 and data["search_stats"]["paths_found"] == 111
    view = relation_view(FragmentRelationships(**data))
    assert len(view["paths"]) == 16
    assert {p["formula_candidate_ids"][0] for p in view["paths"]} == {"rare", "many"}
    assert data == fragment_relationships(losses[::-1], intensities, formula_losses=rows[::-1])


def test_dense_graph_stops_at_the_global_budget_with_deterministic_top_paths():
    losses = [edge(f"{i}-{j}", str(i), str(j), "CO") for i in range(26) for j in range(i+1, 26)]
    intensities = {str(i): i for i in range(26)}
    data = fragment_relationships(losses, intensities, adaptive_search=False)
    assert data["search_stats"]["expanded"] == 6000 and data["search_stats"]["expansion_limit_reached"]
    assert len(data["paths"]) == 80 and max(len(p["loss_ids"]) for p in data["paths"]) == 3
    assert data["paths"][0]["peak_ids"] == ["22", "23", "24", "25"]
    assert data == fragment_relationships(losses[::-1], intensities, adaptive_search=False)
    assert not fragment_relationships(losses, max_depth=1)["paths"]
    assert not fragment_relationships(losses, max_expansions=0)["paths"]
    with pytest.raises(ValueError):
        fragment_relationships(losses, max_expansions=6001)


def test_proven_bound_matches_exhaustive_ranking_on_a_dense_graph():
    losses = [edge(f"{i}-{j}", str(i), str(j), "CO") for i in range(26) for j in range(i + 1, 26)]
    intensities = {str(i): i for i in range(26)}
    data = fragment_relationships(losses, intensities)
    stats = data["search_stats"]
    assert stats["stop_reason"] == "proven_bound" and not stats["expansion_limit_reached"]
    assert stats["expanded"] < 6000 and stats["bound_pruned"] and stats["topology_complete"]
    # Every interior peak is a junction, each route repeats CO, and the
    # graph has one formula-free branch. The remaining fields order by
    # strong peaks first, then junctions, intensity, depth and edge IDs.
    def rank(peaks):
        return (-sum(peak > 3 for peak in peaks), -len(peaks), -sum(peaks),
                tuple(f"{i}-{j}" for i, j in zip(peaks, peaks[1:])))

    exhaustive = sorted((*combinations(range(26), 3), *combinations(range(26), 4)), key=rank)
    assert [tuple(map(str, p)) for p in exhaustive[:80]] == [tuple(p["peak_ids"]) for p in data["paths"]]
    assert {tuple(map(int, pair)) for pair in data["ambiguous_endpoint_pairs"]} == {
        (i, j) for i in range(26) for j in range(i + 2, 26)
    }
    assert fragment_relationships(losses[::-1], intensities) == data


def test_adaptive_bounds_preserve_leaders_and_global_order_after_library_prefix():
    # A library-only prefix can enter either branch. The discriminating peaks
    # and strict steps differ, so shared bounds must account for both rankings.
    layers = [[f"{layer}{i}" for i in range(6)] for layer in "abcd"]
    losses, rows = [], []
    for layer, (sources, targets) in enumerate(zip(layers, layers[1:])):
        for i, source in enumerate(sources):
            for j, target in enumerate(targets):
                key = f"{source}-{target}"
                losses.append(edge(key, source, target, "CO"))
                if layer and (i + j) % 5:
                    for fid, label in (("f1", "CO"), ("f2", "N2")):
                        rows.append(diff(key, fid, label, fid + source, fid + target))
    kwargs = dict(peak_intensities={peak: i * i for group in layers for i, peak in enumerate(group)},
                  formula_losses=rows, strict_loss_candidate_ids=[r["candidate_id"] for r in rows[::3]],
                  distinguishing_peak_ids={"f1": ["a0", "b5"], "f2": ["b4", "d3"]})
    expected = fragment_relationships(losses, adaptive_search=False, **kwargs)
    adaptive = fragment_relationships(losses, **kwargs)
    assert expected["search_stats"]["stop_reason"] == "exhausted"
    assert adaptive["search_stats"]["stop_reason"] == "proven_bound"
    assert adaptive["search_stats"]["expanded"] < expected["search_stats"]["expanded"]
    assert adaptive["paths"] == expected["paths"]
    assert adaptive["branch_topology"] == expected["branch_topology"]
    assert {tuple(p["formula_candidate_ids"]) for p in adaptive["paths"][:3]} == {(), ("f1",), ("f2",)}


def test_topology_budget_preserves_positive_evidence_and_marks_incomplete_coverage():
    losses = [edge("a", None, "p1", "CO"), edge("b", "p1", "p2", "CO"), edge("c", None, "p2", "CO"),
              edge("x", None, "p3", "CO"), edge("y", None, "p3", "N2")]
    partial = fragment_relationships(losses, max_expansions=0, max_topology_transitions=0)
    assert not partial["paths"]
    assert not partial["search_stats"]["topology_complete"]
    assert partial["search_stats"]["topology_transitions"] == 0
    assert partial["ambiguous_endpoint_pairs"] == [[None, "p3"]]
    verified = fragment_relationships(losses, max_expansions=0)
    assert not verified["paths"]
    assert verified["search_stats"]["topology_complete"]
    assert verified["search_stats"]["topology_additions"] == 1
    assert verified["ambiguous_endpoint_pairs"] == [[None, "p2"], [None, "p3"]]

    ranked = fragment_relationships(losses, max_topology_transitions=0)
    assert ranked["search_stats"]["stop_reason"] == "exhausted"
    assert ranked["search_stats"]["topology_transitions"] == 0
    assert ranked["search_stats"]["topology_complete"]
    assert ranked["branch_topology"] == verified["branch_topology"]


def test_topology_additions_count_new_branch_pairs_when_library_ambiguity_becomes_shared():
    losses = [edge("a", None, "p1", "CO"), edge("b", "p1", "p3", "CO"),
              edge("c", None, "p2", "CO"), edge("d", "p2", "p3", "CO"), edge("direct", None, "p3")]
    rows = [diff("direct", fid, "N2") for fid in ("f1", "f2")]
    data = fragment_relationships(losses, formula_losses=rows, max_expansions=2)
    assert data["search_stats"]["paths_found"] == 1
    assert data["search_stats"]["topology_additions"] == 1
    ambiguous_branches = [(row["formula_candidate_id"], row["ambiguous_endpoint_pairs"])
                          for row in data["branch_topology"] if row["ambiguous_endpoint_pairs"]]
    assert ambiguous_branches == [(None, [[None, "p3"]])]


def test_active_hypotheses_filter_even_library_edges_before_spending_the_budget():
    losses = [edge("a", None, "x", "CO"), edge("b", "x", "y", "CO"),
              edge("c", None, "u", "N2", h="h2"), edge("d", "u", "v", "N2", h="h2")]
    data = fragment_relationships(losses, {"x": 100}, formula_hypotheses={"f2": "h2"}, max_expansions=2)
    path, = data["paths"]
    assert path["loss_ids"] == ["c", "d"] and not path["formula_candidate_ids"]


def test_incompatible_ion_branches_do_not_spend_the_remaining_expansion():
    losses = [edge("a", None, "p1"), edge("b", "p1", "p2"), edge("c", "p1", "p3")]
    rows = [diff("a", "f1", "CO", None, "x"), diff("b", "f1", "CO", "y", "z"),
            diff("c", "f1", "N2", "x", "v")]
    data = fragment_relationships(losses, {"p2": 100}, formula_losses=rows, max_expansions=2)
    assert data["paths"][0]["loss_ids"] == ["a", "c"]
    assert data["branch_peak_ids"] == []
    stats = data["search_stats"]
    assert (stats["expanded"], stats["expansion_limit_reached"], stats["paths_found"]) == (2, False, 1)
    assert stats["stop_reason"] == "exhausted"


def test_cycle_is_never_reported_or_used_as_a_repeat():
    losses = [edge("a", "x", "y", "CO"), edge("b", "y", "x", "CO")]
    data = fragment_relationships(losses)
    assert not data["paths"] and not data["search_stats"]["expansion_limit_reached"]


def test_library_topology_can_combine_with_one_formula_but_never_leaks_to_another():
    losses = [edge("a", None, "p1", "CO"), edge("b", "p1", "p2", "CO"), edge("c", None, "p2")]
    data = fragment_relationships(losses, formula_losses=[diff("c", "f1", "X")])
    assert data["ambiguous_endpoint_pairs"] == [[None, "p2"]]
    view = relation_view(FragmentRelationships(**data), active_formula_ids=("f2",))
    assert not view["ambiguous_endpoint_pairs"] and not view["branch_peak_ids"]
    assert view["paths"][0]["loss_ids"] == ["a", "b"]


def test_strict_ions_and_competing_subtypes_influence_order_without_changing_labels():
    def fragment(key, ppm):
        return SimpleNamespace(candidate_id=key, formula_candidate_id="f1",
                               model_dump=lambda: dict(ppm_abs=ppm, search_tolerance_ppm=20))

    def reference(subtype, peaks, h="h1"):
        return dict(formula_candidate_id="f1", precursor_hypothesis_id=h, subtype=subtype,
                    missing_peak_applicability={"status": "recorded"}, composition_option_count=1,
                    diagnostic_hits=[dict(peak_id=p, channel="A") for p in peaks])

    losses = [edge("start", None, "a"), edge("weak", "a", "b"), edge("strong", "a", "c")]
    rows = [diff("start", "f1", "X", None, "u"), diff("weak", "f1", "Y", "u", "v"),
            diff("strong", "f1", "Z", "u", "w")]
    card = SimpleNamespace(fragment_formula_candidates=[fragment("u", 1), fragment("v", 5), fragment("w", 6)])
    formulas = [dict(candidate_id="f1", precursor_hypothesis_id="h1", ppm_abs=1)]
    sources = [reference("r1", ["a", "c"]), reference("r2", ["a"]), reference("r3", ["b"], h="h2")]
    hints = path_search_inputs(card, formulas, rows, dict(rows=[], source_evidence=sources))
    assert set(hints["strict_loss_candidate_ids"]) == {r["candidate_id"] for r in rows[:2]}
    assert hints["distinguishing_peak_ids"] == {"f1": ["c"]}
    args = dict(losses=losses, formula_losses=rows, peak_intensities={"b": 20, "c": 90}, max_paths=1)
    assert fragment_relationships(**args, **hints)["paths"][0]["peak_ids"][-1] == "c"
    hints["distinguishing_peak_ids"] = {}
    path, = fragment_relationships(**args, **hints)["paths"]
    assert path["peak_ids"][-1] == "b" and path["possible_loss_formulas"] == [["X"], ["Y"]]


def test_peak_audit_rejects_different_ion_of_the_same_peak_and_formula():
    paths = fragment_relationships([edge("a", None, "p1"), edge("b", "p1", "p2")],
        formula_losses=[diff("a", "f1", "CO", None, "x"), diff("b", "f1", "N2", "x", "y")])["paths"]
    kwargs = dict(peaks=[dict(peak_id="p1", mz=123, relative_intensity_pct=50)], precursor_mz=200,
                  computed_peak_ids=["p1"], paths=paths, allowed_rule_ids=["rule"], formula_candidate_id="f1",
                  formulas=[dict(candidate_id="f1", precursor_hypothesis_id="h1")],
                  fragments=[dict(candidate_id=k, formula_candidate_id="f1", peak_id="p1", ppm_abs=1, charge=1)
                             for k in ("x", "wrong")])
    assignment = dict(peak_id="p1", path_id=paths[0]["path_id"], fragment_candidate_id="x", rule_refs=["rule"])
    assert not peak_assignment_audit(**kwargs, assignments=[assignment])["invalid_assignments"]
    assignment["fragment_candidate_id"] = "wrong"
    assert peak_assignment_audit(**kwargs, assignments=[assignment])["invalid_assignments"]
