import json
from copy import deepcopy
from dataclasses import replace

import httpx
import pytest
from tokenizers import Tokenizer, models, pre_tokenizers

from macfin.orchestration.llm import model_client
from macfin.orchestration.scaffold.legacy_scaffold_table import recorded_request_payload
from macfin.orchestration.llm.model_client import JsonModelClient
from macfin.orchestration.core.real_nodes import ScaffoldChoice
from macfin.orchestration.scaffold.scaffold_path_codec import (
    reference_branch_topology, reference_path_steps, restore_branch_topology, restore_path_steps,
)
from macfin.orchestration.core.schemas import Stage
from test_scaffold_factoring import SETTINGS, dump, short_packet


def relation(hypothesis, observation, candidate, source, target, formula="f1"):
    return dict(precursor_hypothesis_id=hypothesis, formula_candidate_id=formula, observation_id=observation,
                loss_formula="CO", candidate_id=candidate, from_fragment_id=source, to_fragment_id=target)


def test_visible_branch_key_disambiguates_while_hidden_and_pure_library_steps_stay_explicit():
    defaults = dict(precursor_hypothesis_id="h1", formula_candidate_ids=["f1"])
    relations = [
        relation("h1", "loss1", "floss-1", None, "ff1"),
        relation("h2", "loss1", "floss-2", None, "other"),
        relation("h1", "loss1", "floss-3", None, "other", formula="f2"),
        relation("h1", "loss2", "floss-4", "ff1", "ff2"),
        relation("h1", "loss2", "floss-5", "ff1", "different"),
    ]
    rows = [
        dict(path_id="p", formula_loss_candidate_ids=["floss-1", "floss-4", None, "hidden"],
             loss_ids=["loss1", "loss2", "loss3", "loss4"], fragment_candidate_ids=[None, "ff1", "ff2", "ff3", "ff4"],
             edge_evidence_kinds=["formula_difference", "formula_difference", "library_match", "library_and_formula"],
             possible_loss_formulas=[["CO"], ["CO"], ["CO", "H2O"], ["H2O"]]),
        dict(path_id="library", formula_loss_candidate_ids=[None], loss_ids=["loss5"], fragment_candidate_ids=[None, None],
             edge_evidence_kinds=["library_match"], possible_loss_formulas=[["CO"]], formula_candidate_ids=[]),
    ]
    packed, recipe, metrics = reference_path_steps(rows, relations, defaults, {})
    assert metrics == dict(referenced_steps=1, explicit_steps=4)
    assert recipe["exceptions"] == [
        [0, 1, "floss-4", "ff1", "ff2"], [0, 2, None, "ff2", "ff3"], [0, 3, "hidden", "ff3", "ff4"],
        [1, 0, None, None, None],
    ]
    assert "formula_loss_candidate_ids" not in packed[0]
    assert dump(restore_path_steps(packed, relations, defaults, {}, recipe)) == dump(rows)
    with pytest.raises(ValueError, match="Unresolved"):
        restore_path_steps(packed, relations[1:], defaults, {}, recipe)
    recipe["exceptions"][0][-2] = "conflicting-ion"
    with pytest.raises(ValueError, match="Inconsistent"):
        restore_path_steps(packed, relations, defaults, {}, recipe)


def test_branch_topology_delta_preserves_order_nulls_and_unlisted_pairs():
    topology = dict(branch_peak_ids=[None, "p0001", "p0002", "p0003"], convergence_peak_ids=["p0003"],
                    ambiguous_endpoint_pairs=[[None, "p0002"]])
    topology["branch_topology"] = [
        dict(formula_candidate_id=None, branch_peak_ids=topology["branch_peak_ids"], convergence_peak_ids=[],
             ambiguous_endpoint_pairs=[[None, "p0002"], ["p0001", "p0002"]]),
        dict(formula_candidate_id="f1", branch_peak_ids=["p0002", "p0001"], convergence_peak_ids=None),
    ]
    before = dump(topology)
    packed, count = reference_branch_topology(topology, lambda value: len(dump(value)))
    assert count == 1 and packed[0]["branch_peak_ids"] == {"except": []}
    assert packed[0]["ambiguous_endpoint_pairs"] == topology["branch_topology"][0]["ambiguous_endpoint_pairs"]
    assert packed[1] == topology["branch_topology"][1]
    assert dump(restore_branch_topology(topology, packed)) == dump(topology["branch_topology"])
    assert dump(topology) == before


@pytest.fixture
def tokenizer_file(tmp_path):
    alphabet = sorted(pre_tokenizers.ByteLevel.alphabet())
    tokenizer = Tokenizer(models.BPE({symbol: i for i, symbol in enumerate(alphabet)}, []))
    tokenizer.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False)
    path = tmp_path / "tokenizer.json"
    tokenizer.save(str(path))
    return str(path)


def send(tokenizer_file, *, review=False, compress=True, kg=False, layout=False, refs=False):
    data = short_packet()
    rows = data["strict_relations"]
    if refs:
        data["formula_candidates"][0]["precursor_hypothesis_id"] = "h1"
        rows[0].update(source_kind="precursor", from_fragment_id=None)
        data["observations"][0]["from_peak_id"] = None
    for observation, row in zip(data["observations"], rows):
        at = observation["to_peak_id"]
        data.setdefault("paths", []).append(dict(
            path_id=f"path-{observation['observation_id']}", peak_ids=[observation["from_peak_id"], at],
            loss_ids=[row["observation_id"]], possible_loss_formulas=[["CO"]], net_loss_da=observation["delta_da"],
            repeated_loss_formulas=[], edge_evidence_kinds=["formula_difference"],
            formula_loss_candidate_ids=[row["candidate_id"]],
            fragment_candidate_ids=[row["from_fragment_id"], row["to_fragment_id"]],
        ))
    # Match a short packet's projected evidence, where a previously computed
    # relation can be absent while its path is still visible.
    data["paths"].pop(0)
    data["path_defaults"] = dict(precursor_hypothesis_id="h1", formula_candidate_ids=["f1"])
    data["decision_evidence"] = {"scope": "strict projection"}
    peaks = [p["peak_id"] for p in data["peaks"]]
    data["path_context"] = dict(branch_peak_ids=peaks, branch_topology=[
        dict(precursor_hypothesis_id="h1", formula_candidate_id="f1", branch_peak_ids=peaks),
        dict(precursor_hypothesis_id="h1", formula_candidate_id=None, branch_peak_ids=peaks[1:]),
    ], search_stats={"expanded": 6000})
    matrix = [dict(formula_candidate_id="f1", precursor_hypothesis_id="h1", differences=[], pending=[])]
    payload = {"rules": []}
    plan = dict(packet=data, loss_candidate_ids=[row["candidate_id"] for row in rows[:-1]],
                candidate_evidence_matrix=matrix, required_records={"strict_relations": deepcopy(rows)})
    if kg:
        plan["kg_retrieval"] = "test retrieval"
    if review:
        paths = [dict(p, **data["path_defaults"]) for p in data["paths"]]
        required_rows = [dict(row, precursor_hypothesis_id="h1") for row in rows[:-1]]
        plan.update(full_review_reasons=["source_scope"], required_records={
            **data, "strict_relations": required_rows,
        })
        payload["fragment_relationships"] = dict(paths=paths, **data["path_context"], formula_loss_candidates=rows)
    else:
        data["strict_relations"] = rows[:-1]
        for branch in data["strong_peak_coverage"]:
            for peak in branch["peaks"]:
                peak["strict_loss_ids"] = [key for key in peak["strict_loss_ids"] if key != rows[-1]["candidate_id"]]
    sent = []

    def transport(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"candidates":[]}'}}]})

    settings = replace(SETTINGS, s3_tokenizer_file=tokenizer_file, s3_cache_layout=layout,
                       s3_assignment_refs=refs)
    client = JsonModelClient(settings, transport=httpx.MockTransport(transport))
    if not compress:
        client._path_compressed_input = lambda suffix, original: original
    try:
        client.attempt_id = "path-codec"
        for _ in range(2):
            client.request(Stage.SCAFFOLD, "review", payload, ScaffoldChoice, scaffold_plan=plan)
        assert len(sent) == 1 and client.records[0]["replay_count"] == 1
        assert sent[0] == client.records[0]["request"]
        return client.records[0]
    finally:
        client.close()


@pytest.mark.parametrize("layout", [False, True])
def test_path_decoder_does_not_disable_grouped_assignments(tokenizer_file, layout):
    original = send(tokenizer_file, compress=False, refs=True, layout=layout)
    packed = send(tokenizer_file, refs=True, layout=layout)
    assert packed["scaffold_context_encoding"]["path_compression"]["status"] == "applied"
    assert packed["scaffold_assignment_format"] == original["scaffold_assignment_format"]
    assert recorded_request_payload(packed) == recorded_request_payload(original)


@pytest.mark.parametrize("review", [False, True])
def test_configured_tokenizer_and_complete_request_round_trip(tokenizer_file, review):
    before = send(tokenizer_file, review=review, compress=False)
    result = send(tokenizer_file, review=review)
    audit = result["scaffold_context_encoding"]["path_compression"]
    assert audit["status"] == "applied" and audit["round_trip_verified"]
    assert audit["referenced_steps"] == 59 and audit["explicit_steps"] == 1
    assert audit["delta_fields"] == 2
    assert audit["before"] == before["input_budget"]["estimated_input_tokens"]
    assert audit["proposed"] == result["input_budget"]["estimated_input_tokens"]
    assert audit["saved"] == audit["before"] - audit["proposed"] > 0
    for key in ("scaffold_input_scope", "scaffold_evidence_matrix", "scaffold_evidence_preflight",
                "analysis_context_key", "context_manifest"):
        assert result[key] == before[key]
    assert dump(recorded_request_payload(result)) == dump(recorded_request_payload(before))
    messages = result["request"]["messages"]
    assert "path_step_references" in messages[0]["content"]
    assert messages[0]["content"].split("\nJSON Schema:\n")[1] == (
        before["request"]["messages"][0]["content"].split("\nJSON Schema:\n")[1])
    packet = json.loads(messages[-1]["content"])
    recipe = packet["$scaffold_review"] if review else packet["scaffold_short_tables"]
    assert recipe["path_step_references"]["exceptions"][0][:2] == [59, 0]
    if not review:
        assert recipe["grouped_relations"]


def test_round_trip_uses_final_wire_after_kg_signal_checks_are_added(tokenizer_file, monkeypatch):
    match = dict(verified_cells=["CO"], precursor_hypothesis_id="h1", formula_candidate_id="f1")

    def fit(retrieval, available, count, *, count_batch=None):
        assert retrieval == "test retrieval" and available > 0
        item = dict(source="fixture.md", lines=[1, 2], kind="table", matches=[match], excerpt="CO evidence")
        return dict(items=[item], review_status="source_extracted"), dict(status="ready", deferred=[])

    monkeypatch.setattr(model_client, "fit_references", fit)
    before = send(tokenizer_file, compress=False, kg=True)
    result = send(tokenizer_file, kg=True)
    assert result["scaffold_context_encoding"]["path_compression"]["status"] == "applied"
    assert result["scaffold_kg_retrieval"] == before["scaffold_kg_retrieval"]
    assert result["scaffold_kg_retrieval"]["status"] == "included"
    decoded = recorded_request_payload(result)
    assert dump(decoded) == dump(recorded_request_payload(before))
    assert decoded["program_rule_execution"]["source_signal_checks"] == [
        dict(source="fixture.md", lines=[1, 2], matches=[match]),
    ]
    assert decoded["kg_references"]["items"][0]["excerpt"] == "CO evidence"


@pytest.mark.parametrize("mode", ["not_smaller", "round_trip_mismatch", "encoding_error", "no_tokenizer"])
def test_unverifiable_or_costlier_path_compression_keeps_wire(tokenizer_file, monkeypatch, mode):
    configured = "" if mode == "no_tokenizer" else tokenizer_file
    before = send(configured, compress=False)
    if mode == "not_smaller":
        instructions = model_client.scaffold_path_reference_instructions
        monkeypatch.setattr(model_client, "scaffold_path_reference_instructions",
                            lambda *a, **kw: instructions(*a, **kw) + "x" * 50000)
    elif mode != "no_tokenizer":
        encode = model_client.compress_scaffold_path_tables

        def damage(packet, visible, *, review):
            if mode == "encoding_error":
                raise ValueError("broken")
            metrics = encode(packet, visible, review=review)
            packet["path_context"]["search_stats"]["expanded"] += 1
            return metrics

        monkeypatch.setattr(model_client, "compress_scaffold_path_tables", damage)
    result = send(configured)
    assert result["request"] == before["request"]
    assert result["input_budget"] == before["input_budget"]
    audit = result["scaffold_context_encoding"].get("path_compression")
    if configured:
        assert audit["status"] == mode and audit["saved"] == 0
    else:
        assert audit is None


def test_layout_keeps_path_decoder_and_candidate_matrix(tokenizer_file):
    from macfin.orchestration.scaffold.scaffold_evidence_matrix import MATRIX_INSTRUCTIONS

    baseline = send(tokenizer_file)
    record = send(tokenizer_file, layout=True)
    message = json.loads(record["request"]["messages"][1]["content"])
    assert MATRIX_INSTRUCTIONS in message["flags"]
    assert "path_step_references" in message["decoder"]
    assert record["scaffold_context_encoding"]["path_compression"]["status"] == "applied"
    assert dump(recorded_request_payload(record)) == dump(recorded_request_payload(baseline))
