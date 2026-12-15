from dataclasses import replace
import json

import httpx
import pytest

from macfin.orchestration.scaffold import scaffold_response_codec
from macfin.orchestration.scaffold.legacy_scaffold_table import recorded_request_payload
from macfin.orchestration.llm.model_client import JsonModelClient
from macfin.orchestration.core.real_nodes import ScaffoldChoice
from macfin.orchestration.core.schemas import Stage
from macfin.orchestration.core.workflow import RetryableNodeError
from test_scaffold_factoring import SETTINGS, short_packet
from test_scaffold_path_codec import tokenizer_file


def response(data):
    return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(data)}}]})


@pytest.mark.parametrize("route", ["short", "full"])
@pytest.mark.parametrize("mode", ["plain", "compact", "wrong_formula"])
def test_request_expands_only_visible_composition_references(route, mode):
    packet = short_packet()
    assignment = packet["strict_relations"][0]["assignment_fields"]
    ids = [r["candidate_id"] for r in packet["strict_relations"]]
    plan = dict(packet=packet, loss_candidate_ids=ids, required_records=packet)
    if route == "full":
        plan["full_review_reasons"] = ["test"]
    explicit = dict(assignment, channel="组成", evidence_refs=["call-0001"], confidence_level="weak")
    compact = dict(composition_loss_id=assignment["loss_candidate_id"], channel="组成",
                   evidence_refs=["call-0001"], confidence_level="weak")
    candidate = dict(candidate_id="c1", formula_candidate_id="f2" if mode == "wrong_formula" else "f1",
                     family_id="flavonoid", subtype="flavone", evidence_refs=["call-0001"],
                     peak_assignments=[explicit if mode == "plain" else compact])
    settings = replace(SETTINGS, s3_compact_response=mode != "plain")
    client = JsonModelClient(settings, transport=httpx.MockTransport(lambda req: response({"candidates":[candidate]})))
    try:
        if mode == "wrong_formula":
            with pytest.raises(RetryableNodeError):
                client.request(Stage.SCAFFOLD, "review", {"rules":[]}, ScaffoldChoice, scaffold_plan=plan)
            assert client.last_record["status"] == "invalid_output"
        else:
            choice = client.request(Stage.SCAFFOLD, "review", {"rules":[]}, ScaffoldChoice, scaffold_plan=plan)
            actual = choice.candidates[0].peak_assignments[0].model_dump(mode="json", exclude_defaults=True)
            expected = {k:v for k,v in explicit.items() if k != "region"}
            assert actual == expected
            assert client.last_record.get("expanded_composition_assignments") == (1 if mode == "compact" else None)
    finally:
        client.close()


def test_ambiguous_or_overridden_composition_reference_cannot_expand():
    data = short_packet()
    first = data["strict_relations"][0]
    duplicate = dict(first, precursor_hypothesis_id="h2")
    data["strict_relations"].append(duplicate)
    ref = {scaffold_response_codec.COMPOSITION_ID: first["candidate_id"], "channel":"CO"}
    invalid = dict(ref, peak_id="p9999")
    raw = {"candidates":[{"formula_candidate_id":"f1", "peak_assignments":[ref, invalid]}]}
    assert not scaffold_response_codec.expand_composition_assignments(raw, scaffold_response_codec.strict_assignment_index(data))
    data["strict_relations"].pop()
    assert scaffold_response_codec.expand_composition_assignments(raw, scaffold_response_codec.strict_assignment_index(data)) == 1
    assert raw["candidates"][0]["peak_assignments"][1] == invalid


def test_format_repair_expands_compact_reply_using_original_request():
    packet = short_packet()
    lid = packet["strict_relations"][0]["candidate_id"]
    plan = dict(packet=packet, loss_candidate_ids=[r["candidate_id"] for r in packet["strict_relations"]])
    candidate = dict(candidate_id="c1", formula_candidate_id="f1", family_id="flavonoid",
                     subtype="flavone", evidence_refs=["call-0001"],
                     peak_assignments=[dict(composition_loss_id=lid, channel="CO")])
    valid = json.dumps({"candidates": [candidate]})
    replies = iter([valid.replace('"candidates":', '"candidates"'), valid])
    def transport(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": next(replies)}}]})

    client = JsonModelClient(replace(SETTINGS, s3_compact_response=True), transport=httpx.MockTransport(transport))
    try:
        client.attempt_id = "case:S3:1"
        with pytest.raises(RetryableNodeError):
            client.request(Stage.SCAFFOLD, "review", {"rules":[]}, ScaffoldChoice, scaffold_plan=plan)
        original = client.last_record
        client.attempt_id = "case:S3:2"
        result = client.request(Stage.SCAFFOLD, "review", {"rules":[]}, ScaffoldChoice, scaffold_plan=plan)
        assert client.last_record["format_repair_for"] == original["request_key"]
        assert client.last_record["format_scalar_tokens_preserved"]
        assert result.candidates[0].peak_assignments[0].loss_candidate_id == lid
    finally:
        client.close()


@pytest.mark.parametrize("same_source", [True, False])
@pytest.mark.parametrize("layout", [False, True])
def test_rule_reference_preserves_conditions_and_provenance(tokenizer_file, same_source, layout):
    data = short_packet()
    excerpt = "比较前体和碎片时保留条件、反例和来源。\n" * 25 + "仪器条件未知时保留待核验。"
    excerpt = excerpt.rstrip()
    source = "skills/flavonoid/rules/limits.md"
    data["rules"] = [dict(source=source, evidence_id="rule-example", excerpt="前置记录\n\n" + excerpt)]
    item = dict(source=source if same_source else "skills/other/rules/limits.md", lines=[3, 29],
                excerpt=excerpt, conditions=[dict(lines=[32, 33], excerpt="保留这个独立反例。")])
    data["kg_references"] = dict(items=[item])
    settings = replace(SETTINGS, s3_tokenizer_file=tokenizer_file, s3_cache_layout=layout)
    client = JsonModelClient(settings, transport=httpx.MockTransport(lambda req: response({"candidates":[]})))
    try:
        plan = dict(packet=data, loss_candidate_ids=[r["candidate_id"] for r in data["strict_relations"]])
        client.request(Stage.SCAFFOLD, "review", {"rules":[]}, ScaffoldChoice, scaffold_plan=plan)
        call=client.last_record
        assert recorded_request_payload(call) == data
        assert ("scaffold_prompt_layout" in call) is layout
        audit=call["scaffold_context_encoding"].get("rule_factoring")
        if same_source:
            assert audit["status"]=="applied" and audit["excerpt_refs"]==1 and audit["saved"]>0
            actual=json.loads(call["request"]["messages"][1]["content"])
            if layout:
                assert any("skill_lines" in flag for flag in actual["flags"])
            assert actual["kg_references"]["items"][0]["excerpt"]=={"skill_lines":["rule-example",3,28]}
        else:
            assert audit is None
    finally:
        client.close()
