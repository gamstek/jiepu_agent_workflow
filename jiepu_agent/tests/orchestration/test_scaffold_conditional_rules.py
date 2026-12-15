"""Conditional subtype signals use measured branches, never generic ion-only votes."""

from decimal import Decimal

import pytest

from macfin.orchestration.kg import rule_checks, scaffold_rule_execution as rules
from macfin.orchestration.scaffold.legacy_scaffold_table import recorded_request_payload
from macfin.orchestration.scaffold.scaffold_composition_evidence import program_composition_evidence
from macfin.orchestration.scaffold.scaffold_evidence_plan import missing_rule_signal_peaks
from macfin.orchestration.core.schemas import FactCard
from test_modification_counts import run_to_s4
from test_scaffold_composition_evidence import composition_card, exact
from test_scaffold_rule_execution import _candidates, _card, _check, _frag, _peak, _rivals


_RIVALS = ("flavone", "isoflavone", "flavonol")


def _check_signal(evaluated, plan, key, subtype):
    check = _check(evaluated, key)
    assert check["conditional_only"] and check["status"] == "conditional_support"
    assert check["supporting_subtypes"] == [subtype]
    assert set(check["required_structure"]) <= set(check["unverified_conditions"])
    [binding] = rules.prefetched_kg_findings(evaluated)
    assert binding["rule_key"] == key and binding["peak_id"] == check["signals"][0]["peak_id"]
    assert all(o["doi"] and o["paper_locator"] for o in binding["observations"])
    assert {o["relation"] for o in binding["observations"]} == {"reported_example", "specificity_counterexample"}
    assert not rules.rank_kg_targets(evaluated, plan, _candidates(*_RIVALS))
    # An ion-only model claim cannot bypass program intensity and structural checks.
    assert not rule_checks.catalog({"rule-test": evaluated["rule_sources"][key]})
    return check


def test_weak_strict_165_remains_referable_and_its_absence_never_vetoes_flavonol():
    plan = _rivals(*_RIVALS)
    card = _card([_frag("C8H5O4")], [_peak("p1", "165.0186", "2.89")], method="ESI-CID")
    result = rules.evaluate_scaffold_rules(card, plan, {}, ())
    check = _check_signal(result, plan, "DI-FLAVONOL-165", "flavonol")
    assert check["required_structure"] == {"c3_hydroxy": True}
    assert "6/8" in check["limits"]
    empty = dict(packet={"peaks": [], "fragments": []}, loss_candidate_ids=[])
    assert missing_rule_signal_peaks(empty, result) == {("f1", "h1"): {"p1"}}
    absent = rules.evaluate_scaffold_rules(_card(), plan, {}, ())
    assert "DI-FLAVONOL-165" in absent["evaluated_rule_ids"]
    assert not any(c["rule_key"] == "DI-FLAVONOL-165" for c in absent["checks"])
    assert plan == _rivals(*_RIVALS)


def test_three_conditions_reach_the_first_packet_and_downstream_receipt_without_ranking_call(tmp_path, monkeypatch):
    state, _, calls = run_to_s4(tmp_path, monkeypatch, "C15H10O6", ("C7H6O2", "C7H4O4", "C2O2", "CO"),
                               reference_tokens=0)
    first, *reviews = (row for row in calls if row["stage"] == "S3")
    wire = recorded_request_payload(first)["program_rule_execution"]
    expected = {"DI-FLAVONOL-165", "DI-BRING-135", "DI-ISOFLAVONE-2CO"}
    assert {row["rule_key"] for row in wire["checks"] if row.get("conditional_only")} == expected
    assert not first["scaffold_kg_rule_execution"]["lookup_targets"]
    assert all("kg_ranking_evidence" not in recorded_request_payload(call) for call in reviews)
    receipt = state.scaffold_assessment.kg_decision_evidence
    assert {source.rule_key for signal in receipt.signals for source in signal.sources
            if source.kind == "clause"} == expected


@pytest.mark.parametrize("adduct,ppm,fid,method", [
    ("[M-H]-", "1", "f1", None), ("[M+Na]+", "1", "f1", None), ("[M+H]+", "8", "f1", None),
    ("[M+H]+", "1", "f2", None), ("[M+H]+", "1", "f1", "ESI-UVPD")])
def test_165_requires_current_strict_ion_and_compatible_experiment(adduct, ppm, fid, method):
    card = _card([_frag("C8H5O4", ppm=Decimal(ppm), fid=fid)], [_peak("p1", "165.0182", "15")],
                 adduct=adduct, method=method)
    evaluated = rules.evaluate_scaffold_rules(card, _rivals(*_RIVALS), {}, ())
    assert not rules.prefetched_kg_findings(evaluated)
    assert not any(c["supporting_subtypes"] for c in evaluated["checks"])


@pytest.mark.parametrize("intensity,hid,counts,expected", [
    ("3", "h1", [2], "conditional_support"), ("2.999", "h1", [2], None),
    ("4", "h1", [1, 1], "condition_unverified"), ("4", "h2", [2], "condition_unverified")])
def test_135_checks_intensity_and_two_hydroxyls_in_one_current_option(intensity, hid, counts, expected):
    card = _card([_frag("C8H7O2")], [_peak("p1", "135.0441", intensity)], method="ESI-HCD")
    options = [dict(modifications=[dict(name="hydroxy", count=n)]) for n in counts]
    row = dict(formula_candidate_id="f1", precursor_hypothesis_id=hid, subtype="flavone", composition_options=options)
    plan = _rivals(*_RIVALS)
    result = rules.evaluate_scaffold_rules(card, plan, {"scaffold_screen": {"rows": [row]}}, ())
    if expected == "conditional_support":
        check = _check_signal(result, plan, "DI-BRING-135", "flavone")
        assert check["required_structure"] == {"b_ring_3_4_dihydroxy": True}
    else:
        assert not rules.prefetched_kg_findings(result)
        assert [c["status"] for c in result["checks"] if c["rule_key"] == "DI-BRING-135"] == (
            [expected] if expected else [])


def _verified_2co():
    # Replace the direct relation in this synthetic formula with C2O2 and
    # validate the measured difference through the normal FactCard verifier.
    data = composition_card().model_dump()
    loss = exact("C2O2")
    data["spectrum"]["peaks"][1]["mz"] = data["precursor_hypotheses"][0]["mz"] - loss
    data["fragment_formula_candidates"][1]["ion_formula"] = "C14H13O3"
    data["neutral_losses"][0]["delta_da"] = loss
    data["formula_loss_candidates"][0].update(loss_formula="C2O2", exact_mass=loss)
    card = FactCard.model_validate(data)
    [group] = program_composition_evidence(card, ("f",))
    return card, group


def test_2co_uses_strict_total_difference_and_preserves_counterexample():
    card, group = _verified_2co()
    plan = _rivals(*_RIVALS, fid="f", hid="h")
    result = rules.evaluate_scaffold_rules(card, plan, {}, [group])
    key = "DI-ISOFLAVONE-2CO"
    check = next(c for c in result["checks"] if c["rule_key"] == key)
    assert check["status"] == "conditional_support" and check["supporting_subtypes"] == ["isoflavone"]
    assert check["minimum_relative_intensity_pct"] == card.spectrum.peaks[1].relative_intensity_pct == 2
    [binding] = rules.prefetched_kg_findings(result)
    assert binding["loss_candidate_id"] == "floss-direct"
    assert any(o["relation"] == "specificity_counterexample" and o["compound"] == "Kaempferol"
               for o in binding["observations"])
    assert not rules.rank_kg_targets(result, plan, _candidates(*_RIVALS, fid="f"))


@pytest.mark.parametrize("change", [
    {"source_kind": "fragment"}, {"fragment_charge": -1}, {"source_mz": Decimal("350")},
    {"loss_formula": "C3H4O"}, {"loss_exact_mass": Decimal("56.0000")},
    {"precursor_hypothesis_id": "h2"}, {"formula_candidate_id": "other"},
    {"relative_intensity_pct": Decimal("1.999")}])
def test_2co_excludes_weak_nominal_cross_branch_or_fragment_losses(change):
    card, group = _verified_2co()
    [fact] = group.alternatives
    if "relative_intensity_pct" in change:
        data = card.model_dump()
        data["spectrum"]["peaks"][1].update(change, raw_intensity=change["relative_intensity_pct"])
        card = FactCard.model_validate(data)
    elif "formula_candidate_id" in change or "precursor_hypothesis_id" in change:
        group = group.model_copy(update=change)
    else:
        group = group.model_copy(update={"alternatives": (fact.model_copy(update=change),)})
    result = rules.evaluate_scaffold_rules(card, _rivals(*_RIVALS, fid="f", hid="h"), {}, [group])
    assert not rules.prefetched_kg_findings(result)
    assert not any(c["supporting_subtypes"] for c in result["checks"])


@pytest.mark.parametrize("floor", [-1, 101, True, "2"])
def test_invalid_engineering_threshold_fails_closed(monkeypatch, floor):
    book = rules._catalog()
    book["rules"]["DI-BRING-135"]["execution"]["minimum_relative_intensity_pct"] = floor
    monkeypatch.setattr(rules, "load_scaffold_rule_catalog", lambda: book)
    with pytest.raises(ValueError, match="DI-BRING-135"):
        rules._catalog()
