"""Read the real scoped graph and check the boundaries of its reference layer."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

from macfin.orchestration.kg import scaffold_kg_retrieval as kg
from macfin.orchestration.llm.model_client import JsonModelClient, ModelSettings
from macfin.orchestration.llm.rule_context import RuleRetriever
from macfin.orchestration.core.schemas import Stage


LOSSES = "flavonoid-msms/rules/neutral-losses.md"
TABLE = "flavonoid-hram-diagnostics/rules/fragment-table.md"
ISOMERS = "flavonoid-hram-diagnostics/rules/isomer-discrimination.md"


def inputs(*paths, mz="299.0914", status="eligible", hid="h1"):
    payload = dict(formula_candidates=[dict(candidate_id="f1", precursor_hypothesis_id="h1",
                                           formula="C17H14O5", theoretical_precursor_mz=mz)],
                   context_manifest=dict(deferred_rules=[dict(path=p) for p in paths]))
    plan = dict(candidates=[dict(formula_candidate_id="f1", precursor_hypothesis_id="h1",
                                 status=status, subtype="flavone", family_id="a")], packet={})
    alternatives = [SimpleNamespace(loss_formula="CO", fragment_ion_formula="C7H5O3"),
                    SimpleNamespace(loss_formula="H2O", fragment_ion_formula="C8H7O2")]
    groups = [SimpleNamespace(formula_candidate_id="f1", precursor_hypothesis_id=hid, alternatives=alternatives)]
    return payload, plan, groups


def test_mixed_polarity_title_is_recovered_before_file_budget_and_filtered_per_section():
    retriever = RuleRetriever()
    retriever.retrieve(Stage.SCAFFOLD, ["flavone"], "[M+H]+")
    assert LOSSES in retriever.kg_mixed_polarity_files
    items, audit = kg.retrieve_references(*inputs(), "[M+H]+", retriever.kg_mixed_polarity_files)
    assert audit["eligible_documents"] and not audit["stale_sources"]
    assert any("NL-2" in r["excerpt"] for r in items)
    assert all("NL-3：" not in r["excerpt"] for r in items)
    negative, _ = kg.retrieve_references(*inputs(LOSSES), "[M-H]-")
    assert any("NL-3：" in r["excerpt"] for r in negative)
    assert all("NL-2：" not in r["excerpt"] for r in negative)


def test_only_eligible_paths_matching_branch_and_precursor_may_trigger():
    items, _ = kg.retrieve_references(*inputs(ISOMERS), "[M+H]+")
    assert not any("判别表：m/z 287" in r["excerpt"] for r in items)
    items, _ = kg.retrieve_references(*inputs(ISOMERS, mz="287.0550"), "[M+H]+")
    assert any("判别表：m/z 287" in r["excerpt"] for r in items)
    for args in [inputs(), inputs(TABLE, hid="h2"), inputs(TABLE, status="hard_conflict")]:
        assert not kg.retrieve_references(*args, "[M+H]+")[0]
    payload, plan, groups = inputs(TABLE)
    payload["excluded_families"] = ["a"]
    assert not kg.retrieve_references(payload, plan, groups, "[M+H]+")[0]


def test_whole_table_includes_conditions_and_does_not_grant_rule_ids():
    items, audit = kg.retrieve_references(*inputs(TABLE), "[M+H]+")
    table = next(item for item in items if item["lines"] == [14, 45])
    assert any("反例" in condition["excerpt"] for condition in table["conditions"])
    assert any("使用方式" in condition["excerpt"] for condition in table["conditions"])
    assert "evidence_id" not in table and "rule_refs" not in table
    small, detail = kg.fit_references(([table], audit), 128, len)
    assert not small["items"] and detail["deferred"] == [[table["source"], 14, 45]]
    large, _ = kg.fit_references((items, audit), 50000, len)
    assert table in large["items"] and large["review_status"] == "source_extracted"
    assert sum("## 反例" in i["excerpt"] for i in large["items"]) == 0


@pytest.mark.parametrize("full", [False, True])
def test_visible_sections_and_executed_rules_are_not_injected_twice(full):
    payload, plan, groups = inputs(LOSSES, "flavonoid-msms/rules/diagnostic-ions.md",
                                   "flavonoid-pmf-msms/rules/screening-table.md")
    plan["full_review_reasons"] = ["gap"] if full else []
    items, audit = kg.retrieve_references(payload, plan, groups, "[M+H]+")
    assert audit["skipped"]["dedicated_path"] >= 4
    seen = next(item for item in items if "NL-2：" in item["excerpt"])
    (payload if full else plan["packet"])["rules"] = [seen]
    new, audit = kg.retrieve_references(payload, plan, groups, "[M+H]+")
    assert audit["skipped"]["already_visible"] and seen not in new


def test_missing_source_cannot_fall_back_to_stale_kg(tmp_path, monkeypatch):
    monkeypatch.setattr(kg, "_ROOT", tmp_path)
    items, audit = kg.retrieve_references(*inputs(LOSSES), "[M+H]+")
    assert not items and audit["stale_sources"] == ["skills/" + LOSSES]


def test_main_request_kept_intact_when_no_room_or_zero_budget():
    references = kg.retrieve_references(*inputs(LOSSES), "[M+H]+")
    settings = ModelSettings("http://localhost", "unused", "offline")
    with pytest.raises(ValueError):
        replace(settings, s3_kg_reference_tokens=-1)
    original = ("system", "original", {}, {"estimated_input_tokens": 200})
    for tokens, limit in [(0, 20000), (1600, 200), (1600, 199)]:
        client = JsonModelClient(replace(settings, s3_kg_reference_tokens=tokens))
        try:
            encoded, audit = client._with_kg_references(references, {}, "", "", True, original, limit)
            assert encoded is original
            assert audit["status"] == "no_space" and audit["added_tokens"] == 0
        finally:
            client.close()
