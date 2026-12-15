"""S3 dispatch is determined by the graph, not the identities of pilot rules."""
from decimal import Decimal
import json
import sqlite3
from types import SimpleNamespace

import pytest

from macfin.orchestration.kg import scaffold_kg_store, scaffold_rule_execution as executor
from macfin.orchestration.scaffold.scaffold_evidence_plan import with_scaffold_rule_execution
from macfin.orchestration.kg.scaffold_kg_retrieval import retrieve_references
from test_scaffold_rule_execution import _card, _peak, _rivals


def _direct(kind="precursor", hid="h1"):
    return SimpleNamespace(formula_candidate_id="f1", precursor_hypothesis_id=hid, peak_id="p2",
        alternatives=(SimpleNamespace(source_kind=kind, loss_formula="CO", loss_exact_mass=Decimal("27.99491462"),
            loss_candidate_id="floss-2", fragment_ion_formula="C14H9O4", fragment_candidate_id="ff-2",
            fragment_charge=-1, source_mz=Decimal("320")),))


def _data(adduct="[M-H]-"):
    card = _card(peaks=[_peak("p1", "250.02", "100"), _peak("p2", "292.0051", "8")], adduct=adduct)
    payload = dict(formula_candidates=[dict(candidate_id="f1", precursor_hypothesis_id="h1",
                   formula="C15H10O5", theoretical_precursor_mz="320")])
    return card, payload, dict(_rivals("flavone", "isoflavone"), packet={})


def test_new_registry_rule_compiles_and_matches_nonbase_product_without_pmf(tmp_path, monkeypatch):
    # Synthetic registry lives only in this temporary graph. No production rule is added.
    monkeypatch.syspath_prepend(str(scaffold_kg_store.SCAFFOLD_KG_PATH.parent))
    import build_kg
    book = json.loads(build_kg.REGISTRY.read_text(encoding="utf-8"))
    book["sources"]["neutral"] = dict(path="jiepu_agent/skills/flavonoid-msms/rules/neutral-losses.md",
                                      publication_id=next(iter(book["publications"])))
    book["sections"]["NL-3"] = dict(source_id="neutral", heading_prefix="规则 NL-3：")
    book["rules"]["NL-3"] = dict(
        type="neutral_loss", title="Synthetic test for an ordinary negative-ion loss",
        execution=dict(peak="product", minimum_modifications={}, caution="test scope"),
        scope=dict(polarity=["negative"], adduct=["[M-H]-"], subtype=["flavone", "isoflavone"]),
        structural_conditions={}, conditions=[], paper_locator="fixture", source_sections=["NL-3"],
        neutral_losses=[dict(nominal_da=28, theoretical_da="27.9949", components=["CO"])],
        related_rules=[], observation_links=[])
    old_source = build_kg.Graph.source

    def source(self, path, **kwargs):
        if path == build_kg.REGISTRY:
            kwargs["raw"] = json.dumps(book, ensure_ascii=False).encode()
        return old_source(self, path, **kwargs)

    monkeypatch.setattr(build_kg.Graph, "source", source)
    path = tmp_path / "test-kg.sqlite"
    with sqlite3.connect(path) as db:
        build_kg.build(db)
    monkeypatch.setattr(scaffold_kg_store, "SCAFFOLD_KG_PATH", path)
    card, payload, plan = _data()
    result = executor.evaluate_scaffold_rules(card, plan, payload, [_direct()])
    assert result["evaluated_rule_ids"] == ["NL-3"]
    assert result["checks"][0]["status"] == "conditional_support"
    assert result["checks"][0]["signals"][0]["peak_id"] == "p2"
    assert result["channel_evidence"]["bindings"][0]["channel_id"] == "NL-3:loss:28"
    assert executor.evaluate_scaffold_rules(card,plan,payload,[_direct("fragment")])["checks"][0]["status"] == "no_signal"
    assert executor.evaluate_scaffold_rules(card,plan,payload,[_direct(hid="h2")])["checks"][0]["status"] == "no_signal"


@pytest.mark.parametrize("adduct,expected,opposite", [("[M-H]-", "NL-3", "NL-2"), ("[M+H]+", "NL-2", "NL-3")])
def test_catalog_beyond_markdown_budget_handles_both_polarities(adduct, expected, opposite):
    card, payload, plan = _data(adduct)
    items, audit = retrieve_references(payload, plan, [_direct()], adduct, card=card)
    assert audit["scanned"]["packages"] == 17 and audit["scanned"]["documents"] > 77
    checked = {i["rule"]: i for i in audit["fact_checks"]}
    assert expected in checked and opposite not in checked
    match = checked[expected]
    assert match["status"] == "signal_only" and not match["visible_in_rules"]
    assert match["matches"][0]["verified_cells"][0]["peaks"] == ["p2"]
    assert all("evidence_id" not in item for item in items)
    assert all("ms3-annotation" not in item["source"] for item in items)
    assert all("dart-msms" not in item["source"] for item in items)
    assert any(expected in item["excerpt"] and item["layer"] == "diagnostic" for item in items)
    if adduct.endswith("-"):
        assert not executor.evaluate_scaffold_rules(card, plan, payload, [_direct()])["evaluated_rule_ids"]


def test_retrieval_skips_forbidden_and_missing_evidence_branches():
    card, payload, plan = _data()
    for group in [_direct("fragment"), _direct(hid="h2")]:
        _,audit = retrieve_references(payload, plan, [group], "[M-H]-", card=card)
        assert all(c["rule"] != "NL-3" for c in audit["fact_checks"])
    payload["allowed_backtrack_families"] = ["not-flavonoids"]
    items,audit = retrieve_references(payload, plan, [_direct()], "[M-H]-", card=card)
    assert not items and not audit["fact_checks"]


def test_same_code_in_two_sources_only_replaces_its_own_heading():
    rules = [dict(source=p, excerpt="## 规则 AC-1：title\ntext\n", evidence_id=p) for p in ("one","two")]
    plan = dict(packet=dict(rules=rules, allowed_evidence_ids=["one", "two"]), required_records=dict(rules=rules))
    _, request = with_scaffold_rule_execution(plan, dict(rules=rules,allowed_evidence_ids=["one","two"]),
            dict(evaluated_rule_ids=["AC-1"], rule_sources={"AC-1":"two"}))
    assert request["rules"][0] == rules[0]
    assert "program_rule_execution" in request["rules"][1]["excerpt"]


def test_unsupported_execution_policy_rejected(monkeypatch):
    book = executor._catalog()
    next(iter(book["rules"].values()))["execution"]["peak"] = "unknown"
    monkeypatch.setattr(executor,"load_scaffold_rule_catalog",lambda:book)
    with pytest.raises(ValueError, match="执行条件"):
        executor._catalog()
