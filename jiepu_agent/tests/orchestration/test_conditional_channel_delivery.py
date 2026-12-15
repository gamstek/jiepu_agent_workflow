"""S3 presentation and S6 graph checks for conditional, non-vetoing channels."""
from copy import deepcopy
from decimal import Decimal
from types import SimpleNamespace

import pytest

from macfin.orchestration.scoring.candidate_ranking import structure_comparison
from macfin.orchestration.scoring.kg_contrast import _features, kg_context
from macfin.orchestration.kg.kg_decisions import _clause_matches
from macfin.orchestration.scaffold.legacy_scaffold_table import (
    factor_scaffold_tables, pack_scaffold_short_context, recorded_request_payload,
    scaffold_short_decoder, unpack_scaffold_short_context,
)
from macfin.orchestration.scaffold.scaffold_evidence_matrix import _rules
from macfin.orchestration.scaffold.scaffold_rule_codec import visible_execution
from test_kg_decisions import _compete, _score
from test_modification_counts import run_to_s4
from test_scaffold_factoring import short_packet, dump


def test_branch_links_round_trip_even_for_interleaved_conflicts():
    packet = short_packet()
    packet["incompatible_pairs"] = [
        dict(formula_candidate_id=f"f{j}", precursor_hypothesis_id=f"h{j%2}", subtype=f"class{i}",
             family_id="family", core_formula="C15H10O3", status="hard_conflict", evidence_refs=[f"call-{j}"],
             element_excess={"C": {"core": 15, "target": j}}, strong_reference_peak_count=0,
             weak_reference_peak_count=0)
        for i in range(8) for j in range(1, 7)]
    encoded = pack_scaffold_short_context(deepcopy(packet))
    before = dump(encoded)
    assert "conflict_links" in factor_scaffold_tables(encoded, review=False)
    assert "incompatible_pairs.links" in scaffold_short_decoder(encoded) and len(dump(encoded)) < len(before)
    assert dump(unpack_scaffold_short_context(encoded)) == dump(packet)
    encoded["incompatible_pairs"]["links"][0][0] = -1
    with pytest.raises(ValueError, match="incompatible pair reference"):
        unpack_scaffold_short_context(encoded)


def test_empty_checks_are_summarized_without_dropping_any_signal_or_mutating_audit():
    branch = dict(formula_candidate_id="f1", precursor_hypothesis_id="h")
    empty = dict(branch, rule_key="A", status="no_signal", signals=[], limits="no veto", rule_ref="rule-1")
    observed = dict(branch, rule_key="B", status="out_of_scope", signals=[{"peak_id": "p"}], limits="exception")
    original = dict(evaluated_rule_ids=["A", "B"], checks=[empty, observed], rule_sources={"A": "a", "B": "b"})
    audit = deepcopy(original)
    view = visible_execution(original)
    assert original == audit and visible_execution(view) == view
    assert view["checks"] == [observed] and view["rule_sources"] == {"B": "b"}
    assert view["inactive_checks"] == [dict(branch, rule_key="A", rule_ref="rule-1", status="no_signal")]


def test_program_only_matrix_support_needs_the_same_branch_binding(tmp_path, monkeypatch):
    state, _, records = run_to_s4(tmp_path, monkeypatch, "C15H10O6", ("C7H6O2", "CO", "H2O"),
                                  subtypes=("flavone", "flavonol"), reference_tokens=0)
    record = next(r for r in records if r["stage"] == "S3")
    packet = recorded_request_payload(record)
    execution = deepcopy(record["scaffold_kg_rule_execution"])
    name = "DI-FLAVONOL-165"
    match, = [row for group in packet["candidate_evidence_matrix"] for row in group["differences"]
              if row.get("rule_key") == name]
    assert match["conditional_only"] and match["support"] == ["flavonol"] and "rule_ref" not in match
    assert match["exception_refs"]
    check = next(c for c in execution["checks"] if c["rule_key"] == name)
    branch = check["formula_candidate_id"], check["precursor_hypothesis_id"]
    for item in execution["channel_evidence"]["bindings"]:
        item["precursor_hypothesis_id"] = "wrong-precursor"
    check["signals"] *= 2
    unbound = list(_rules(branch, {"flavonol"}, execution, {"diagnostic_rule_catalog": []}, set()))
    assert len([r for r in unbound if r["rule_key"] == name]) == 2
    assert all(not r["support"] for r in unbound)
    assert state.scaffold_assessment.kg_decision_evidence


def test_graph_compatibility_is_separate_from_mass_and_does_not_authorize_weak_135(tmp_path, monkeypatch):
    state, _, _ = run_to_s4(tmp_path, monkeypatch, "C15H10O6", ("C7H4O4", "CO", "H2O"), reference_tokens=0)
    graphs = ["O=c1cc(-c2ccc(O)c(O)c2)oc2cc(O)cc(O)c12", "O=c1cc(-c2ccccc2)oc2c(O)c(O)c(O)c(O)c12"]
    state = _compete(state, graphs)
    scores = _score(state)
    comparison = structure_comparison(scores)
    check, = comparison["conditional_channels"]
    assert check["rule_key"] == "DI-BRING-135" and check["graph_matches"] == {"g0": True, "g1": False}
    assert not structure_comparison(_score(state, False)).get("conditional_channels")
    receipt = state.scaffold_assessment.kg_decision_evidence
    signal = next(s for s in receipt.signals if s.peak_id == check["peak_id"])
    source = next(s for s in signal.sources if s.kind == "clause" and s.rule_key == check["rule_key"])
    hyp = next(h for h in state.facts_result.fact_card.precursor_hypotheses
               if h.hypothesis_id == signal.precursor_hypothesis_id)
    ion = SimpleNamespace(fragment_ion_formula="C8H7O2", fragment_charge=1)
    assert not _clause_matches(source, ion, hyp, {}, False, {}, Decimal("2.999"))
    assert _clause_matches(source, ion, hyp, {}, False, {}, Decimal("3"))


def test_precursor_2co_does_not_require_pmf_and_165_is_a_graph_hypothesis(tmp_path, monkeypatch):
    state, _, _ = run_to_s4(tmp_path, monkeypatch, "C15H10O6", ("C7H6O2", "C2O2", "CO"),
                            subtypes=("flavonol", "isoflavone"), reference_tokens=0)
    structures = {"flavonol": "O=c1c(O)c(-c2ccc(O)cc2)oc2cc(O)cc(O)c12",
                  "isoflavone": "O=c1c(-c2ccc(O)c(O)c2)coc2cc(O)cc(O)c12"}
    candidates = {sc.subtype: (SimpleNamespace(smiles=structures[sc.subtype]), sc)
                  for sc in state.scaffold_assessment.candidates}
    ctx = kg_context(state, candidates)
    for subtype, key in (("flavonol", "DI-FLAVONOL-165"), ("isoflavone", "DI-ISOFLAVONE-2CO")):
        assert any(r["rule_key"] == key and r["graph_matches"] for r in ctx[subtype]["conditional_channels"])
        assert any(row["clauses"].get(key) for row in ctx[subtype]["signals"].values())
    assert not _features("O=c1cc(-c2ccccc2)oc2ccccc12", "flavonol")[0]["c3_hydroxy"]
