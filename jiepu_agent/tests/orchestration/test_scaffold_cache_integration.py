import json
from copy import deepcopy

import httpx
import pytest

from macfin.orchestration.scaffold.legacy_scaffold_table import recorded_request_payload
from macfin.orchestration.llm.model_client import JsonModelClient, ModelSettings
from macfin.orchestration.core.real_nodes import ScaffoldChoice
from macfin.orchestration.scaffold.scaffold_local_review import LOCAL_REVIEW_TASK, ScaffoldLocalReview
from macfin.orchestration.scaffold.scaffold_review_codec import pack_local_review, unpack_local_review
from macfin.orchestration.core.schemas import Stage
from macfin.orchestration.core.workflow import RetryableNodeError
from test_scaffold_followup import _inputs


def reply(content):
    return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(content)},
                                                 "finish_reason": "stop"}]})


def short_plan():
    source = "rule-source"
    packet = dict(task="scaffold_evidence_first", fact_card_ref="spec-a",
                  formula_candidates=[dict(candidate_id="formula-1", precursor_hypothesis_id="precursor-1")],
                  scaffold_candidates=[dict(formula_candidate_id="formula-1", precursor_hypothesis_id="precursor-1",
                                            subtype="flavonol", status="eligible")],
                  conditions=dict(collision_energy_status="unknown", instrument_status="unknown",
                                  hard_missing_peak_veto=False),
                  evidence_refs=[source], allowed_evidence_ids=[source],
                  rules=[dict(evidence_id=source, source="skill-a", excerpt="规则及必要条件")],
                  strict_relations=[], raw_diagnostic_evidence=[], peaks=[], fragments=[], observations=[])
    return dict(packet=packet, loss_candidate_ids=[],
                followup_context=dict(run_id="run", formula_review_round=0, closed_candidate_ids=[]))


def test_layout_split_round_trip_from_actual_request_with_metadata():
    plan = short_plan()
    calls = []

    def remote(request):
        calls.append(json.loads(request.content))
        return reply({"candidates": []})

    with httpx.MockTransport(remote) as transport:
        client = JsonModelClient(ModelSettings("https://mock.invalid", "unused", "model",
                                 s3_cache_layout=True, s3_kg_split=True), transport=transport)
        try:
            client.attempt_id = "run:S3:1"
            client.request(Stage.SCAFFOLD, "", {}, ScaffoldChoice, scaffold_plan=plan)
            record = client.records[0]
        finally:
            client.close()
    assert len(calls) == 1 and record["scaffold_prompt_layout"]["knowledge_split"]
    assert recorded_request_payload(record) == plan["packet"]
    damaged = deepcopy(record)
    damaged["request"]["messages"][0]["content"] += "modified"
    with pytest.raises(ValueError, match="system message"):
        recorded_request_payload(damaged)


def review_packet():
    observation = {"observation_id": "observed-1", "formula_candidate_id": "f1",
                   "precursor_hypothesis_id": "h1", "evidence_refs": ["strong-q-evidence-" + str(n) for n in range(10)],
                   "observation": "m/z 151.0038, positional evidence pending"}
    return dict(task=LOCAL_REVIEW_TASK, candidate_targets=[], kg_ranking_evidence=[
        dict(peak_id="peak-a", supported_candidate_id="a", observations=[observation]),
        dict(peak_id="peak-a", supported_candidate_id="b", observations=[deepcopy(observation)]),
        dict(peak_id="peak-a", supported_candidate_id="c", observations=[deepcopy(observation)]),
    ], peak_targets=[])


def test_local_review_pool_is_smaller_and_resumes_without_new_send():
    packet = review_packet()
    packed = pack_local_review(packet)
    assert unpack_local_review(packed) == packet
    assert len(packed["review_evidence_pool"]) == 1
    calls = []
    def remote(request):
        calls.append(json.loads(request.content))
        return reply({})
    client = JsonModelClient(ModelSettings("https://mock.invalid", "unused", "model", s3_review_pool=True),
                             transport=httpx.MockTransport(remote))
    try:
        client.attempt_id = "run:S3:1"
        for _ in range(2):
            client.request(Stage.SCAFFOLD, "compare", packet, ScaffoldLocalReview)
        record = client.records[0]
    finally:
        client.close()
    assert len(calls) == 1 and record["replay_count"] == 1
    assert record["scaffold_review_delivery"]["review_pool"]
    assert record["scaffold_review_delivery"]["compact_saved"] > 0
    assert recorded_request_payload(record) == packet


def test_invalid_review_is_saved_and_cannot_add_another_call_on_replay():
    received = []
    def remote(request):
        received.append(request.url.path)
        return reply({"peak_assignments": 1})

    packet = review_packet()
    client = JsonModelClient(ModelSettings("https://mock.invalid", "unused", "model", s3_review_pool=True),
                             transport=httpx.MockTransport(remote))
    try:
        client.attempt_id = "run:S3:1"
        for _ in range(2):
            with pytest.raises(RetryableNodeError):
                client.request(Stage.SCAFFOLD, "compare", packet, ScaffoldLocalReview)
        record, = client.records
    finally:
        client.close()
    assert len(received) == 1 and record["output_failure_kind"] == "schema"
    assert recorded_request_payload(record) == packet


def test_schema_retry_via_normal_client_keeps_the_original_evidence_scope():
    plan = short_plan()
    packet = plan["packet"]
    packet["rules"][0]["excerpt"] *= 600
    draft = _inputs()["previous"]["draft"]
    calls = []

    def remote(request):
        user = json.loads(json.loads(request.content)["messages"][-1]["content"])
        calls.append(user["task"])
        if user["task"] == "scaffold_schema_retry":
            return reply({"target_id": user["target_id"], "value": user["options"][0]["value"]})
        return reply(draft)

    client = JsonModelClient(ModelSettings("https://mock.invalid", "unused", "model",
                             s3_targeted_retry=True), transport=httpx.MockTransport(remote))
    try:
        client.attempt_id = "run:S3:1"
        with pytest.raises(RetryableNodeError):
            client.request(Stage.SCAFFOLD, "", {}, ScaffoldChoice, scaffold_plan=plan)
        client.attempt_id = "run:S3:2"
        result = client.request(Stage.SCAFFOLD, "", {}, ScaffoldChoice, scaffold_plan=plan)
        replay = client.request(Stage.SCAFFOLD, "", {}, ScaffoldChoice, scaffold_plan=plan)
        source, short = client.records
    finally:
        client.close()
    assert result == replay and len(result.candidates) == 2
    assert calls == ["scaffold_evidence_first", "scaffold_schema_retry"]
    assert short["scaffold_input_scope"] == source["scaffold_input_scope"]
    assert short["input_budget"]["estimated_input_tokens"] < source["input_budget"]["estimated_input_tokens"]
