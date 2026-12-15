"""Reference packing must preserve the exact S3 request, its budget and its evidence ledger."""
from copy import deepcopy
from dataclasses import replace

import httpx
import pytest

from macfin.orchestration.llm import model_client as mc
from macfin.orchestration.scaffold.legacy_scaffold_table import recorded_request_payload
from macfin.orchestration.core.real_nodes import ScaffoldChoice
from macfin.orchestration.kg.scaffold_kg_retrieval import fit_references
from macfin.orchestration.core.schemas import Stage
from test_scaffold_factoring import SETTINGS, short_packet


def reference(line, *, checked=False):
    match = dict(formula_candidate_id="f1", precursor_hypothesis_id="h1")
    if checked:
        match["verified_cells"] = [dict(line=line, kind="ion", formula="C7H5O3", charge=1, peaks=["p0002"])]
    return dict(source="skills/test/rules/example.md", lines=[line, line], kind="numbered_rule",
                excerpt=f"第{line}行，组成一致仍需核对条件", matches=[match],
                conditions=[dict(lines=[99, 100], excerpt="反例：碰撞能未知时保留竞争母核")])


def test_batch_pricing_keeps_rank_guard_coverage_and_whole_sections():
    items = [reference(i, checked=i % 3 == 0) for i in range(1, 38)]
    items[0]["excerpt"] *= 100
    items.insert(3, dict(reference(99), lines=[99, 100]))
    retrieval = (items, dict(status="ready"))
    saved = deepcopy(retrieval)
    batches = []

    def count(text):
        # Whole JSON strings, including boundaries, must be counted again after removing a guard.
        return len(text.encode()) - 7 * text.count('"conditions":[]')

    def batch(texts):
        batches.append(texts)
        assert len(set(texts)) == len(texts) <= 32
        return list(map(count, texts))

    for budget in (0, 300, 1300, 2100, 4300, 12000, 99000):
        expected = fit_references(retrieval, budget, count)
        result = fit_references(retrieval, budget, count, count_batch=batch)
        assert result == expected and retrieval == saved
        if budget == 0:
            assert not batches
        if budget == 4300:
            block, audit = result
            assert block["items"][0]["lines"] == [2, 2]
            assert block["items"][0]["conditions"] and not block["items"][1]["conditions"]
            assert audit["covered_by_conditions"] == 1
    assert batches


def send(items, *, review=False, factoring=True):
    packet = short_packet()
    plan = dict(packet=packet, loss_candidate_ids=[r["candidate_id"] for r in packet["strict_relations"]],
                kg_retrieval=(items, dict(status="ready")))
    payload = {"rules": []}
    if review:
        plan.update(full_review_reasons=["missing_source"], required_records=packet)
        payload.update(program_rule_execution=packet["program_rule_execution"],
                       fragment_relationships=dict(formula_loss_candidates=packet["strict_relations"]))
    saved = deepcopy((plan, payload))

    def reply(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"candidates":[]}'}}]})

    settings = replace(SETTINGS, s3_evidence_factoring=factoring, s3_kg_reference_tokens=9000)
    client = mc.JsonModelClient(settings, transport=httpx.MockTransport(reply))
    try:
        client.request(Stage.SCAFFOLD, "review", payload, ScaffoldChoice, scaffold_plan=plan)
        assert (plan, payload) == saved
        return client.records[0]
    finally:
        client.close()


@pytest.mark.parametrize("factoring", [True, False])
@pytest.mark.parametrize("review", [False, True])
def test_same_request_as_full_repack_with_peaks_conditions_and_counterexamples(monkeypatch, factoring, review):
    items = [reference(1, checked=True), reference(2, checked=True), reference(3)]
    with monkeypatch.context() as patch:
        patch.setattr(mc, "_extend_scaffold_table", lambda *args, **kwargs: None)
        baseline = send(items, review=review, factoring=factoring)
    calls = []
    for function in ("pack_scaffold_short_context", "pack_scaffold_review_context", "factor_scaffold_tables"):
        original = getattr(mc, function)

        def counted(*args, fn=original, name=function, **kwargs):
            calls.append(name)
            return fn(*args, **kwargs)

        monkeypatch.setattr(mc, function, counted)
    record = send(items, review=review, factoring=factoring)
    assert record == baseline
    assert calls.count("pack_scaffold_short_context") == int(not review)
    assert calls.count("pack_scaffold_review_context") == int(review)
    assert calls.count("factor_scaffold_tables") == int(factoring)
    decoded = recorded_request_payload(record)
    refs = decoded["kg_references"]["items"]
    checks = decoded["program_rule_execution"]["source_signal_checks"]
    assert refs[0]["conditions"] == items[0]["conditions"] and not refs[1]["conditions"]
    assert [row["matches"] for row in checks] == [item["matches"] for item in items[:2]]
    assert all("matches" not in row for row in refs[:2]) and refs[2]["matches"] == items[2]["matches"]
    assert record["scaffold_kg_retrieval"]["added_tokens"] <= 9000


@pytest.mark.parametrize("damage", ["signal", "guard", "error"])
def test_invalid_reused_table_is_rebuilt_from_the_original_evidence(monkeypatch, damage):
    items = [reference(1, checked=True)]
    expected = send(items)
    extend = mc.extend_scaffold_context
    attempted = []

    def damaged(*args, **kwargs):
        attempted.append(True)
        packet = extend(*args, **kwargs)
        if damage == "error":
            raise ValueError("malformed table")
        if damage == "signal":
            packet["program_rule_execution"].pop("source_signal_checks")
        else:
            packet["kg_references"]["items"][0]["conditions"].clear()
        return packet

    monkeypatch.setattr(mc, "extend_scaffold_context", damaged)
    assert send(items) == expected
    assert attempted


def test_review_rechecks_layout_when_the_peak_table_changes_its_cost(monkeypatch):
    item = reference(1, checked=True)
    item["matches"][0]["verified_cells"][0]["peaks"] = [
        dict(peak_id=f"p{i:04d}", precursor_hypothesis_id="h1", measured_mz=300.01 + i) for i in range(16)]
    with monkeypatch.context() as patch:
        patch.setattr(mc, "_extend_scaffold_table", lambda *args, **kwargs: None)
        baseline = send([item], review=True)
    repacked = []
    pack = mc.pack_scaffold_review_context

    def track(payload):
        repacked.append("kg_references" in payload)
        return pack(payload)

    monkeypatch.setattr(mc, "pack_scaffold_review_context", track)
    record = send([item], review=True)
    assert repacked == [False, True]
    assert record == baseline
    checks = recorded_request_payload(record)["program_rule_execution"]["source_signal_checks"]
    assert checks[0]["matches"] == item["matches"]


def test_overflow_drops_only_last_reference_and_its_own_signal_checks(monkeypatch):
    items = [reference(1), dict(reference(2, checked=True), excerpt="budget-overflow")]
    counts = mc.JsonModelClient._s3_batch_counts

    def extra_cost(client, *pairs):
        result = counts(client, *pairs)
        for (_, user), cost in zip(pairs, result, strict=True):
            if "budget-overflow" in user:
                cost["estimated_input_tokens"] += 10000
        return result

    monkeypatch.setattr(mc.JsonModelClient, "_s3_batch_counts", extra_cost)
    record = send(items)
    assert record["request"] == send(items[:1])["request"]
    assert record["scaffold_kg_retrieval"]["deferred"] == [[items[1]["source"], 2, 2]]
    assert "source_signal_checks" not in recorded_request_payload(record)["program_rule_execution"]


@pytest.mark.parametrize("padding", [False, True])
def test_batch_token_counts_equal_pairwise_counts_with_real_local_tokenizer(padding):
    tokenizers = pytest.importorskip("tokenizers")
    tokenizer = tokenizers.Tokenizer(tokenizers.models.WordLevel({"?": 0}, unk_token="?"))
    tokenizer.pre_tokenizer = tokenizers.pre_tokenizers.Whitespace()
    if padding:
        tokenizer.enable_padding()
    client = mc.JsonModelClient(replace(SETTINGS, s3_tokenizer_file="in-memory"))
    client._s3_tokenizer = tokenizer
    try:
        pairs = [("short", "x"), ("system", "longer message with Chinese 条件 and English punctuation !")]
        counts = client._s3_batch_counts(*pairs)
        for pair, budget in zip(pairs, counts, strict=True):
            old = [len(e.ids) for e in tokenizer.encode_batch(list(pair), add_special_tokens=False)]
            assert [budget["system"], budget["user"]] == old
            assert budget["estimated_input_tokens"] == sum(old) + 64
    finally:
        client.close()
