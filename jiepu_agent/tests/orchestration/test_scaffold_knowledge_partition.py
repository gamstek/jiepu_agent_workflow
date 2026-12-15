"""Check the reversible boundary after S3 retrieval and rule execution."""

import json
from copy import deepcopy

import pytest

from macfin.orchestration.scaffold.legacy_scaffold_table import pack_scaffold_short_context, unpack_scaffold_short_context
from macfin.orchestration.scaffold.scaffold_knowledge_partition import (
    restore_selected_knowledge,
    split_selected_knowledge,
)


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def rule(evidence_id, *, source="skills/a/rules/a.md", excerpt="## 规则 DI-3：核验结果见 program_rule_execution。"):
    return dict(evidence_id=evidence_id, source=source, excerpt=excerpt)


def reference(peak):
    return dict(source="skills/a/references/a.md", lines=[12, 18], kind="source_clause", layer="comparison",
                matches=[dict(formula_candidate_id=f"f{peak}", precursor_hypothesis_id=f"h{peak}", peaks=[peak])],
                excerpt="## 本条正离子适用，按已观测关系比较条件。",
                conditions=[dict(lines=[5, 8], excerpt="## 反例：条件未知时待核验。")])


def packet(peak, *, reverse=False):
    base_id, other_id = f"rule-a-{peak}", f"rule-b-{peak}"
    rules = [rule(base_id), rule(other_id, source="skills/b/rules/b.md", excerpt="## 判据及例外")]
    ref = reference(peak)
    checked = dict(source=ref["source"], lines=[20, 21], kind="source_clause", layer="reference", excerpt="参考原文")
    matches = deepcopy(ref["matches"])
    matches[0]["verified_cells"] = [dict(line=20, kind="ion", formula="C7H5O4", charge=1, peaks=[peak])]
    return dict(
        task="scaffold_evidence_first", fact_card_ref=f"card-{peak}",
        formula_candidates=[dict(candidate_id=f"f{peak}"), dict(candidate_id="competing")],
        rules=rules[::-1] if reverse else rules, allowed_evidence_ids=[base_id, other_id],
        program_rule_execution=dict(
            replaced_rule_sections=["DI-3"],
            source_signal_checks=[dict(source=checked["source"], lines=[20, 21], matches=matches)],
            channel_evidence=dict(bindings=[dict(peak_id=peak, evidence_id=base_id)]),
        ),
        kg_references=dict(review_status="source_extracted", scope="原文须核对条件与反例。不得作为证据引用。",
                           items=[checked, ref] if reverse else [ref, checked]),
    )


def test_same_selected_knowledge_different_order_and_spectrum_bindings():
    left, right = packet("p1"), packet("p2", reverse=True)
    left_shared, left_body = split_selected_knowledge(left)
    right_shared, right_body = split_selected_knowledge(right)
    assert compact(left_shared) == compact(right_shared)
    assert b"rule-a-p1" not in compact(left_shared)
    assert b'"matches"' not in compact(left_shared)
    assert b'"peaks"' not in compact(left_shared)
    assert left_shared[0]["items"][0]["excerpt"] == left["rules"][0]["excerpt"]
    assert left_shared[1]["review_status"] == "source_extracted"
    assert left_shared[1]["scope"] == left["kg_references"]["scope"]
    assert left_shared[1]["items"][0]["conditions"] == left["kg_references"]["items"][0]["conditions"]
    assert left_body["rules"] == [
        {"knowledge_index": 0, "evidence_id": "rule-a-p1"}, {"knowledge_index": 1, "evidence_id": "rule-b-p1"},
    ]
    assert right_body["rules"] == [
        {"knowledge_index": 1, "evidence_id": "rule-b-p2"}, {"knowledge_index": 0, "evidence_id": "rule-a-p2"},
    ]
    assert left_body["kg_references"][1] == [1]
    for shared, body, original in [(left_shared, left_body, left), (right_shared, right_body, right)]:
        assert body["program_rule_execution"] == original["program_rule_execution"]
        assert body["allowed_evidence_ids"] == original["allowed_evidence_ids"]
        assert body["formula_candidates"] == original["formula_candidates"]
        restored = restore_selected_knowledge(*json.loads(compact([shared, body])))
        assert compact(restored) == compact(original)


def test_reuses_duplicate_text_without_merging_source_condition_clause_or_permission():
    ref = reference("p1")
    variant = dict(ref, conditions=[dict(lines=[5, 8], excerpt="另一个反例，适用范围不同。")])
    clause = dict(ref, rule="DI-5")
    old_permission = dict(ref, authorization="internal_only")
    no_lines = {key: value for key, value in ref.items() if key != "lines"}
    another_without_lines = dict(no_lines, excerpt="另一段无行号的原文。")
    base = rule("rule-a")
    original = dict(
        rules=[base, dict(base, evidence_id="rule-b"), dict(base, source="skills/b/rules/a.md")],
        kg_references=dict(review_status="source_extracted", scope="source only",
                           items=[ref, variant, old_permission, clause, ref, no_lines, another_without_lines]),
    )
    shared, body = split_selected_knowledge(original)
    assert len(shared[0]["items"]) == 2
    assert len(shared[1]["items"]) == 5
    assert body["rules"][0]["knowledge_index"] == body["rules"][1]["knowledge_index"]
    assert body["kg_references"][0] == body["kg_references"][4]
    assert body["kg_references"][2] == old_permission
    assert compact(restore_selected_knowledge(shared, body)) == compact(original)
    altered_scope = deepcopy(original)
    altered_scope["kg_references"]["scope"] = "different reference permission"
    assert split_selected_knowledge(altered_scope)[0][1] != shared[1]


def test_preserves_arbitrary_known_key_order_and_empty_fields_with_missing_matches():
    ref = dict(excerpt="", conditions=[], source="skills/a/rules/a.md", kind="section", lines=[], layer="reference")
    original = dict(kg_references=dict(items=[ref, dict(ref, matches=[])], scope="", review_status="source_extracted"),
                    rules=[dict(excerpt="", source="skills/a/rules/a.md", evidence_id="rule-a")])
    shared, body = split_selected_knowledge(original)
    assert len(shared[1]["items"]) == 1
    assert body["kg_references"]["items"][0][:2] == [0, None]
    assert body["kg_references"]["items"][1][:2] == [0, []]
    assert compact(restore_selected_knowledge(shared, body)) == compact(original)


@pytest.mark.parametrize("original", [{}, {"rules": []}, {"kg_references": {"items": []}},
                                      {"rules": [], "kg_references": None}])
def test_no_selected_knowledge_or_reference_budget(original):
    shared, body = split_selected_knowledge(original)
    assert shared == []
    assert compact(body) == compact(original)
    assert compact(restore_selected_knowledge(shared, body)) == compact(original)


def test_unknown_row_and_mixed_conditions_stay_in_original_positions():
    original = packet("p1")
    unknown = dict(rule("rule-unknown"), applicability={"precursor_hypothesis_id": "h1", "status": "pending"})
    original["rules"].insert(1, unknown)
    mixed = reference("p9")
    mixed["conditions"][0]["peak_id"] = "p9"
    original["kg_references"]["items"].insert(0, mixed)
    original["other_knowledge"] = {"knowledge_index": 17}
    shared, body = split_selected_knowledge(original)
    assert len(shared[0]["items"]) == len(shared[1]["items"]) == 2
    assert body["rules"][1] == unknown
    assert body["kg_references"][0] == mixed
    assert body["other_knowledge"] == original["other_knowledge"]
    assert compact(restore_selected_knowledge(shared, body)) == compact(original)


def test_unknown_kg_block_preserves_its_original_review_policy():
    original = packet("p1")
    original["kg_references"]["review_status"] = "future_policy"
    shared, body = split_selected_knowledge(original)
    assert [group["category"] for group in shared] == ["rules"]
    assert body["kg_references"] == original["kg_references"]
    assert compact(restore_selected_knowledge(shared, body)) == compact(original)


@pytest.mark.parametrize("compact_array", [False, True])
def test_marker_collision_falls_back_to_detached_original_packet(compact_array):
    original = packet("p1")
    if compact_array:
        original["kg_references"]["items"].insert(0, [3])
    else:
        original["kg_references"]["items"][0]["knowledge_index"] = "future field"
    shared, body = split_selected_knowledge(original)
    assert shared == []
    assert compact(body) == compact(original)
    assert compact(restore_selected_knowledge(shared, body)) == compact(original)
    body["kg_references"]["items"].clear()
    assert original["kg_references"]["items"]


@pytest.mark.parametrize("index", [True, -1, 2, "0", None, 1])
def test_bad_index_or_orphaned_shared_item_is_rejected(index):
    shared, body = split_selected_knowledge(packet("p1"))
    body["rules"][0]["knowledge_index"] = index
    with pytest.raises(ValueError, match=r"index|Unreferenced"):
        restore_selected_knowledge(shared, body)


def test_bad_key_order_and_binding_namespace_are_rejected():
    original = packet("p1")
    shared, body = split_selected_knowledge(original)
    body["rules"][0]["knowledge_key_order"] = ["evidence_id", "excerpt", "excerpt"]
    with pytest.raises(ValueError, match="key order"):
        restore_selected_knowledge(shared, body)
    shared, body = split_selected_knowledge(original)
    body["kg_references"][0] = {"knowledge_index": 0, "evidence_id": "rule-reference-only"}
    with pytest.raises(ValueError, match="binding layout"):
        restore_selected_knowledge(shared, body)


@pytest.mark.parametrize("binding", [[], [-1], [0, None], [0, "p1"], [0, [], "key order"], [0, [], [], None]])
def test_invalid_compact_kg_binding_is_rejected(binding):
    shared, body = split_selected_knowledge(packet("p1"))
    body["kg_references"][0] = binding
    with pytest.raises(ValueError, match=r"KG binding|knowledge"):
        restore_selected_knowledge(shared, body)


def test_partition_and_restore_do_not_share_mutable_data_with_callers():
    original = packet("p1")
    original["local_conditions"] = original["kg_references"]["items"][0]["conditions"]
    baseline = compact(original)
    shared, body = split_selected_knowledge(original)
    restored = restore_selected_knowledge(shared, body)
    restored["kg_references"]["items"][0]["conditions"][0]["lines"].clear()
    restored["kg_references"]["items"][0]["matches"].clear()
    assert compact(restore_selected_knowledge(shared, body)) == baseline
    shared[1]["items"][0]["conditions"].clear()
    assert body["local_conditions"]
    body["program_rule_execution"]["source_signal_checks"].clear()
    assert compact(original) == baseline


def test_bindings_round_trip_through_existing_short_table_encoder():
    original = packet("p1")
    original["strict_relations"] = []
    shared, body = split_selected_knowledge(original)
    packed = pack_scaffold_short_context(body)
    decoded = unpack_scaffold_short_context(json.loads(compact(packed)))
    assert compact(restore_selected_knowledge(shared, decoded)) == compact(original)
