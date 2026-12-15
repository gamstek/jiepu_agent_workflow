from decimal import Decimal
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest

from macfin.orchestration.kg import scaffold_kg_store, scaffold_rule_execution
from macfin.orchestration.kg.scaffold_rule_execution import (
    evaluate_scaffold_rules,
    lookup_scaffold_kg,
    prefetched_kg_findings,
    rank_kg_targets,
)
from macfin.orchestration.core.schemas import FragmentFormulaCandidate


def test_curated_catalog_preserves_json_order_and_requires_sqlite(tmp_path, monkeypatch):
    legacy_path = Path(scaffold_rule_execution.__file__).with_name("scaffold_rule_kg.json")
    legacy = json.loads(legacy_path.read_text(encoding="utf-8"))
    assert json.dumps(scaffold_rule_execution._catalog()) == json.dumps(legacy)

    absent_database = tmp_path / "absent.sqlite"
    monkeypatch.setattr(scaffold_kg_store, "SCAFFOLD_KG_PATH", absent_database)
    with pytest.raises(sqlite3.OperationalError):
        scaffold_rule_execution._catalog()
    assert not absent_database.exists()


def _card(fragments=(), peaks=(), *, adduct="[M+H]+", method=None):
    precursors = tuple(SimpleNamespace(hypothesis_id=hid, adduct=adduct, mz=Decimal("320"))
                       for hid in ("h1", "h2"))
    formulas = tuple(SimpleNamespace(candidate_id=fid, precursor_hypothesis_id=hid)
                     for fid, hid in (("f1", "h1"), ("f2", "h2")))
    spectrum = SimpleNamespace(instrument=method, collision_energy_description=None, peaks=peaks)
    return SimpleNamespace(spectrum=spectrum, precursor_hypotheses=precursors, formula_candidates=formulas,
                           fragment_formula_candidates=fragments)


def _peak(pid, mz, intensity):
    return SimpleNamespace(peak_id=pid, mz=Decimal(mz), relative_intensity_pct=Decimal(intensity))


def _frag(ion, *, peak="p1", ppm=Decimal("2"), fid="f1"):
    return FragmentFormulaCandidate(candidate_id=f"ff-{fid}-{peak}", formula_candidate_id=fid, peak_id=peak,
                                    ion_formula=ion, charge=1, ppm_abs=ppm, evidence_refs=("call-1",),
                                    search_tolerance_ppm=Decimal("20"))


def _rivals(*subtypes, fid="f1", hid="h1"):
    return {"candidates": [dict(formula_candidate_id=fid, precursor_hypothesis_id=hid, subtype=subtype,
                                family_id="flavonoid", status="eligible") for subtype in subtypes]}


def _candidates(*subtypes, fid="f1"):
    return [SimpleNamespace(formula_candidate_id=fid, subtype=subtype, candidate_id=f"sc-{fid}-{subtype}")
            for subtype in subtypes]


def _check(evaluation, key, fid="f1"):
    return next(row for row in evaluation["checks"] if row["rule_key"] == key and row["formula_candidate_id"] == fid)


def test_shared_strict_signal_and_unknown_conditions_keep_both_candidates_without_lookup():
    card = _card([_frag("C7H5O4")], [_peak("p1", "153.0182", "4")])
    plan = _rivals("flavone", "isoflavone")
    evaluated = evaluate_scaffold_rules(card, plan, {}, ())

    assert evaluated["evaluated_rule_ids"] == list(scaffold_rule_execution._catalog()["rules"])
    assert [check["rule_key"] for check in evaluated["checks"]] == ["DI-1", "DI-2", "DI-3", "FD-3"]
    assert _check(evaluated, "DI-1")["status"] == "conditional_support"
    assert _check(evaluated, "DI-1")["supporting_subtypes"] == ["flavone", "isoflavone"]
    assert "ionization" in _check(evaluated, "DI-1")["unverified_conditions"]
    assert rank_kg_targets(evaluated, plan, _candidates("flavone", "isoflavone")) == []


def test_targeted_counterexample_lookup_keeps_branch_and_exact_evidence():
    card = _card([_frag("C8H7O3")], [_peak("p1", "151.0390", "18")])
    plan = _rivals("flavone", "flavan-3-ol")
    evaluated = evaluate_scaffold_rules(card, plan, {}, ())

    [target] = rank_kg_targets(evaluated, plan, _candidates("flavone", "flavan-3-ol"))
    assert target["rule_key"] == "DI-3"
    assert (target["formula_candidate_id"], target["precursor_hypothesis_id"], target["peak_id"]) == ("f1", "h1", "p1")
    assert target["supported_candidate_id"] == "sc-f1-flavan-3-ol"
    assert target["competing_candidate_id"] == "sc-f1-flavone"
    assert not target["can_promote"]
    [loaded] = lookup_scaffold_kg([target])
    [record] = loaded["observations"]
    assert record["observation_id"] == "jiang2024-a4-rhamnetin-151"
    assert record["reported_channel"] == "179−CO"
    assert record["doi"] == "10.3390/molecules29225246"
    assert lookup_scaffold_kg([dict(target, observation_ids=["jiang2024-a5-isorhamnetin"])]) == []


def test_expanded_and_cross_branch_matches_do_not_trigger():
    card = _card([_frag("C8H7O3", ppm=Decimal("10")), _frag("C8H7O3", fid="f2")], [_peak("p1", "151.0390", "18")])
    plan = _rivals("flavone", "flavan-3-ol")
    plan["candidates"] += _rivals("flavone", "flavan-3-ol", fid="f2", hid="h2")["candidates"]
    evaluated = evaluate_scaffold_rules(card, plan, {}, ())

    assert _check(evaluated, "DI-3")["status"] == "no_signal"
    assert _check(evaluated, "DI-3", fid="f2")["status"] == "conditional_support"
    [finding] = prefetched_kg_findings(evaluated)
    assert (finding["formula_candidate_id"], finding["precursor_hypothesis_id"], finding["peak_id"]) == ("f2", "h2", "p1")
    assert rank_kg_targets(evaluated, plan, _candidates("flavone", "flavan-3-ol")) == []


def test_known_wrong_activation_keeps_ion_observation_without_support():
    card = _card([_frag("C8H7O3")], [_peak("p1", "151.0390", "18")], method="ESI-HCD")
    plan = _rivals("flavone", "flavan-3-ol")
    evaluated = evaluate_scaffold_rules(card, plan, {}, ())
    check = _check(evaluated, "DI-3")

    assert check["signals"][0]["peak_id"] == "p1"
    assert check["experiment_scope"]["activation"] == "conflict"
    assert check["status"] == "out_of_scope"
    assert not prefetched_kg_findings(evaluated)
    assert rank_kg_targets(evaluated, plan, _candidates("flavone", "flavan-3-ol")) == []


def test_rank_reassessment_requires_matched_scope_without_bound_alternative_channel():
    card = _card([_frag("C8H7O3")], [_peak("p1", "151.0390", "18")], method="ESI-CID")
    plan = _rivals("flavone", "flavan-3-ol")
    ranked = _candidates("flavone", "flavan-3-ol")
    [target] = rank_kg_targets(evaluate_scaffold_rules(card, plan, {}, ()), plan, ranked)
    assert target["can_promote"]

    co_step = SimpleNamespace(source_kind="fragment", source_mz=Decimal("179.0339"), loss_formula="CO",
                              fragment_ion_formula="C8H7O3", fragment_charge=1,
                              fragment_candidate_id="ff-f1-p1", loss_candidate_id="floss-alt")
    peak = SimpleNamespace(formula_candidate_id="f1", precursor_hypothesis_id="h1", peak_id="p1",
                           alternatives=(co_step,))
    [alternative] = rank_kg_targets(evaluate_scaffold_rules(card, plan, {}, [peak]), plan, ranked)
    assert not alternative["can_promote"]
    assert alternative["signal"]["competing_loss_candidate_ids"] == ["floss-alt"]


def _loss(pid, kind, nominal):
    facts = {33: ("CH5O", "33.03404"), 61: ("C2H5O2", "61.02895")}
    formula, exact = facts[nominal]
    return SimpleNamespace(formula_candidate_id="f1", precursor_hypothesis_id="h1", peak_id=pid,
                           alternatives=(SimpleNamespace(source_kind=kind, loss_formula=formula,
                               loss_exact_mass=Decimal(exact), fragment_candidate_id=f"ff-{pid}",
                               loss_candidate_id=f"floss-{pid}", source_mz=Decimal("320"),
                               fragment_ion_formula="C12H9O4", fragment_charge=1),))


def test_fd3_needs_verified_direct_base_peak_and_queries_same_loss_counterexample():
    peaks = [_peak("p1", "258.9710", "100"), _peak("p2", "286.9660", "100"),
             _peak("p3", "259.0000", "7"), _peak("parent", "320.0000", "100")]
    card = _card(peaks=peaks)
    plan = _rivals("flavone", "isoflavone")
    options = dict(scaffold_screen={"rows": [dict(formula_candidate_id="f1", subtype="flavone",
        composition_options=[{"modifications": [{"name": "methoxy", "count": 4}, {"name": "hydroxy", "count": 1}]}])]})
    relations = [_loss("p1", "precursor", 61), _loss("p2", "precursor", 33), _loss("p3", "precursor", 61),
                 _loss("parent", "precursor", 61), _loss("p1", "fragment", 61)]
    evaluated = evaluate_scaffold_rules(card, plan, options, relations)
    check = _check(evaluated, "FD-3")

    assert {(row["peak_id"], row["nominal_loss_da"]) for row in check["signals"]} == {("p1", 61), ("p2", 33)}
    assert {row["peak_id"]: {item["standard_number"] for item in row["observations"]}
            for row in prefetched_kg_findings(evaluated)} == {"p1": {4, 6}, "p2": {10}}
    assert not rank_kg_targets(evaluate_scaffold_rules(card, plan, {}, relations), plan, _candidates("isoflavone"))
    [target] = rank_kg_targets(evaluated, plan, _candidates("isoflavone"))
    assert target["supported_subtype"] == "flavone" and target["supported_candidate_id"] is None
    assert target["peak_id"] == "p1"
    [loaded] = lookup_scaffold_kg([target])
    assert {row["standard_number"] for row in loaded["observations"]} == {4, 6}
    assert all(row["free_hydroxy_count"] == 0 for row in loaded["observations"])


def test_preanswer_evidence_is_shared_between_every_matching_branch():
    card = _card([_frag("C8H7O3", fid="f1"), _frag("C8H7O3", fid="f2")], [_peak("p1", "151.0390", "18")])
    plan = _rivals("flavan-3-ol", "flavone")
    plan["candidates"] += _rivals("flavan-3-ol", "flavone", fid="f2", hid="h2")["candidates"]
    evaluation = evaluate_scaffold_rules(card, plan, {}, ())
    [channel] = evaluation["channel_evidence"]["channels"]
    assert channel["channel_id"] == "DI-3:ion"
    assert {(row["channel_id"], row["formula_candidate_id"], row["precursor_hypothesis_id"], row["peak_id"])
            for row in evaluation["channel_evidence"]["bindings"]} == {
                ("DI-3:ion", "f1", "h1", "p1"), ("DI-3:ion", "f2", "h2", "p1")}
    assert {row["observation_id"] for row in channel["observations"]} == {
        "jiang2024-table2-151", "jiang2024-a4-rhamnetin-151"}
