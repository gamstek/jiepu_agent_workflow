"""Offline C1 planner and merge tests with simulated S3 failure sequences."""

from copy import deepcopy
import json

from pydantic import ValidationError
import pytest

from macfin.orchestration.llm.model_client import normalize_scaffold_response_schema
from macfin.orchestration.core.real_nodes import ScaffoldChoice, ScaffoldKGChoice
from macfin.orchestration.llm.response_repair import parse_content
from macfin.orchestration.scaffold.scaffold_followup import (
    FOLLOWUP_VERSION,
    apply_s3_schema_patch,
    collect_s3_schema_errors,
    plan_s3_followup,
    s3_draft_is_unambiguous,
    s3_followup_digest,
)


def _error(draft, model):
    with pytest.raises(ValidationError) as failure:
        model.model_validate(draft)
    return {"kind": "schema", "issues": collect_s3_schema_errors(failure.value)}


def _inputs(*, local=False, model=ScaffoldChoice):
    candidate = {
        "candidate_id": "candidate-1",
        "formula_candidate_id": "formula-1",
        "family_id": "flavonoid",
        "subtype": "flavonol",
        "evidence_refs": ["ev-1"],
        "analysis": {"target_id": "candidate-1", "target_kind": "scaffold", "confidence_level": "weak"},
    }
    sibling = {
        "candidate_id": "sibling",
        "formula_candidate_id": "formula-1",
        "family_id": "flavonoid",
        "subtype": "flavone",
        "evidence_refs": ["ev-2"],
    }
    draft = {"candidates": [candidate, sibling], "unresolved": [{"question": "缺少碰撞能条件"}]}
    if local:
        candidate["analysis"]["uncertainty"] = "实验条件未知"
        draft["unresolved"][0]["missing_evidence"] = "  matched_collision_energy  "
    scope = {
        "run_id": "run",
        "formula_review_round": 0,
        "fact_card_hash": "fact-card-a",
        "active_branches": {"formula-1": "precursor-1", "formula-2": "precursor-2"},
        "closed_candidate_ids": ["previous-verified"],
        "analysis_context_key": "scope-a",
        "response_model": model.__name__,
        "schema_digest": s3_followup_digest(normalize_scaffold_response_schema(model.model_json_schema())),
        "delivered_packet_digest": "delivered-a",
        "branch_evidence": {
            "formula-1": {"ev-1": {"comparison": "条件未知"}, "ev-2": {"comparison": "缺对照谱"}},
            "formula-2": {"ev-other": {"comparison": "另一个前体"}},
        },
    }
    return {
        "previous": {
            "version": FOLLOWUP_VERSION,
            "stage": "S3",
            "purpose": "scaffold_evidence_first",
            "route": "evidence_first",
            "request_key": "main-call",
            "attempt_id": "run:S3:1",
            "response_complete": True,
            "draft_unambiguous": True,
            "draft": draft,
            "scope": deepcopy(scope),
        },
        "error": _error(draft, model),
        "targets": {
            "verified_candidate_ids": ["previous-verified"],
            "pending_ids": [["candidate", "formula-1", "precursor-1", "flavonol"]],
            "schema_target": {
                "anchor": {
                    "candidate_id": "candidate-1",
                    "formula_candidate_id": "formula-1",
                    "precursor_hypothesis_id": "precursor-1",
                    "subtype": "flavonol",
                },
                "options": [
                    {"value": "碰撞能未知，保留为假设。", "evidence_ids": ["ev-1"]},
                    {"value": "缺少对照谱，结构归属待核验。", "evidence_ids": ["ev-2"]},
                ],
            },
        },
        "scope": scope,
        # Simulated input cost, supplied by the caller after rendering.
        "remaining": {
            "attempt_id": "run:S3:2",
            "graph_attempt_authorized": True,
            "input_limit": 1200,
            "retry_input_tokens": 200,
            "full_input_tokens": 1000,
        },
    }


def _merge(inputs, plan, patch):
    return apply_s3_schema_patch(source=inputs["previous"]["draft"], plan=plan, patch=patch)


def _model_patch(plan):
    request = plan["fields"]["request"]
    return {"target_id": request["target_id"], "value": request["options"][0]["value"]}


@pytest.mark.parametrize("model", [ScaffoldChoice, ScaffoldKGChoice])
def test_repairs_single_string_locally_with_no_send_budget(model):
    inputs = _inputs(local=True, model=model)
    inputs["remaining"] = {"graph_attempt_authorized": False, "input_limit": 0}
    snapshot = deepcopy(inputs)
    draft = inputs["previous"]["draft"]
    assert inputs["error"]["issues"] == [
        {"loc": ["unresolved", 0, "missing_evidence"], "type": "tuple_type"}
    ]

    plan = plan_s3_followup(**inputs)
    assert plan["action"] == "schema_local"
    assert plan["keep_ids"] == ["previous-verified"]
    assert plan["pending_ids"] == inputs["targets"]["pending_ids"]
    patch = plan["fields"]["patch"]
    repaired = _merge(inputs, plan, patch)
    assert repaired["unresolved"][0]["missing_evidence"] == ["  matched_collision_energy  "]
    assert model.model_validate(repaired).unresolved[0].missing_evidence == ("matched_collision_energy",)
    assert repaired["candidates"] == draft["candidates"]
    assert list(repaired) == list(draft)
    assert inputs == snapshot


@pytest.mark.parametrize("value", ["", "   ", 5, {"ref": "ev-1"}])
def test_local_repair_only_wraps_a_nonempty_string(value):
    inputs = _inputs(local=True)
    draft = inputs["previous"]["draft"]
    draft["unresolved"][0]["missing_evidence"] = value
    inputs["error"] = _error(draft, ScaffoldChoice)
    assert plan_s3_followup(**inputs)["reason"] == "field_not_eligible"


def test_diagnostics_do_not_persist_values_or_messages():
    draft = {"candidates": "bad-secret-value"}
    assert _error(draft, ScaffoldChoice) == {
        "kind": "schema", "issues": [{"loc": ["candidates"], "type": "tuple_type"}]
    }


@pytest.mark.parametrize(("raw", "expected"), [
    ('{"unresolved":[{"question":"q","missing_evidence":"ref"}]}', True),
    ('{"candidates":[],"candidates":[{}]}', False),
    ('{"unresolved":[{"question":"q","missing_evidence":"r1","missing_evidence":"r2"}]}', False),
    ('{"candidates":[],"sample":NaN}', False),
    ('[]', False),
])
def test_draft_binding_requires_unambiguous_normalized_json(raw, expected):
    _, normalized, _ = parse_content(raw)
    assert s3_draft_is_unambiguous(normalized) is expected


def test_targeted_request_first_exposes_wire_fields_for_costing():
    inputs = _inputs()
    del inputs["remaining"]["retry_input_tokens"]
    baseline = deepcopy(inputs)
    first = plan_s3_followup(**inputs)
    assert (first["action"], first["reason"]) == ("pending", "retry_not_costed")
    fields = first["fields"]
    assert set(fields["request"]) == {"task", "target_id", "field", "anchor", "options", "evidence"}
    assert set(fields["request"]["evidence"]) == {"ev-1", "ev-2"}
    assert fields["response_schema"]["additionalProperties"] is False
    assert fields["response_schema"]["required"] == ["target_id", "value"]
    assert inputs == baseline

    inputs["remaining"]["retry_input_tokens"] = 200
    planned = plan_s3_followup(**inputs)
    assert (planned["action"], planned["reason"]) == ("schema_retry", "single_bound_field")
    assert planned["fields"] == fields


@pytest.mark.parametrize("model", [ScaffoldChoice, ScaffoldKGChoice])
def test_targeted_reply_adds_only_the_bound_leaf(model):
    inputs = _inputs(model=model)
    plan = plan_s3_followup(**inputs)
    assert plan["action"] == "schema_retry"
    patch = _model_patch(plan)
    result = _merge(inputs, plan, patch)
    validated = model.model_validate(result)
    assert validated.candidates[0].analysis.uncertainty == patch["value"]
    assert [row.candidate_id for row in validated.candidates] == ["candidate-1", "sibling"]
    assert plan["keep_ids"] == ["previous-verified"]
    del result["candidates"][0]["analysis"]["uncertainty"]
    assert json.dumps(result, ensure_ascii=False) == json.dumps(inputs["previous"]["draft"], ensure_ascii=False)


@pytest.mark.parametrize("change", [
    {"target_id": "other-target"},
    {"value": "引用未发送的证据 ev-other"},
    {"value": {"evidence_refs": ["ev-other"]}},
    {"candidates": [{"candidate_id": "new-sibling"}]},
    {"loc": ["candidates", 1, "analysis", "uncertainty"]},
])
def test_targeted_patch_rejects_wrong_target_unbound_value_and_sibling_mutation(change):
    inputs = _inputs()
    plan = plan_s3_followup(**inputs)
    before = deepcopy(inputs["previous"]["draft"])
    with pytest.raises(ValueError, match="schema patch"):
        _merge(inputs, plan, {**_model_patch(plan), **change})
    assert inputs["previous"]["draft"] == before


def test_local_patch_rejects_value_change():
    inputs = _inputs(local=True)
    plan = plan_s3_followup(**inputs)
    patch = {**plan["fields"]["patch"], "value": ["different"]}
    with pytest.raises(ValueError, match="preserve the original value"):
        _merge(inputs, plan, patch)


@pytest.mark.parametrize("part", [
    "run_id", "formula_review_round", "fact_card_hash", "active_branches", "closed_candidate_ids",
    "analysis_context_key", "response_model", "schema_digest", "delivered_packet_digest", "branch_evidence",
])
def test_change_in_context_or_delivered_scope_routes_to_original_handler(part):
    inputs = _inputs()
    inputs["scope"][part] = "changed"
    plan = plan_s3_followup(**inputs)
    assert (plan["action"], plan["reason"]) == ("existing_route", "scope_changed")


@pytest.mark.parametrize("mutation", [
    "missing_binding", "different_branch", "duplicate_candidate", "duplicate_pair", "closed_candidate",
])
def test_experimental_model_route_rejects_unsafe_binding(mutation):
    inputs = _inputs()
    target = inputs["targets"]["schema_target"]
    if mutation == "missing_binding":
        del inputs["targets"]["schema_target"]
    elif mutation == "different_branch":
        target["options"][0]["evidence_ids"] = ["ev-other"]
    elif mutation == "duplicate_candidate":
        inputs["previous"]["draft"]["candidates"][1]["candidate_id"] = "candidate-1"
    elif mutation == "duplicate_pair":
        inputs["previous"]["draft"]["candidates"][1]["subtype"] = "flavonol"
    else:
        inputs["scope"]["closed_candidate_ids"].append("candidate-1")
        inputs["previous"]["scope"] = deepcopy(inputs["scope"])
    plan = plan_s3_followup(**inputs)
    assert (plan["action"], plan["reason"]) == ("existing_route", "field_not_eligible")


@pytest.mark.parametrize("loc", [
    ["candidates", 2, "analysis", "uncertainty"],
    ["candidates", -1, "analysis", "uncertainty"],
    ["candidates", False, "analysis", "uncertainty"],
    ["candidates", 0, "evidence_refs", 0],
    ["candidates"],
    [],
])
def test_untrusted_locations_do_not_expand_repair_scope(loc):
    inputs = _inputs()
    inputs["error"]["issues"][0]["loc"] = loc
    assert plan_s3_followup(**inputs)["reason"] == "field_not_eligible"


def test_multiple_or_unstructured_errors_use_existing_route():
    inputs = _inputs()
    inputs["previous"]["draft"]["candidates"][1]["evidence_refs"] = []
    inputs["error"] = _error(inputs["previous"]["draft"], ScaffoldChoice)
    assert len(inputs["error"]["issues"]) == 2
    assert plan_s3_followup(**inputs)["reason"] == "field_not_eligible"
    del inputs["error"]["issues"]
    assert plan_s3_followup(**inputs)["action"] == "existing_route"


def test_merge_reruns_full_schema_and_rejects_stale_draft():
    inputs = _inputs()
    draft = inputs["previous"]["draft"]
    plan = plan_s3_followup(**inputs)
    draft["candidates"][1]["evidence_refs"] = []
    with pytest.raises(ValueError, match="source draft"):
        _merge(inputs, plan, _model_patch(plan))

    # Simulate an incomplete diagnostic where another invalid field was missed.
    plan = plan_s3_followup(**inputs)
    with pytest.raises(ValidationError) as failure:
        _merge(inputs, plan, _model_patch(plan))
    assert collect_s3_schema_errors(failure.value)[0]["loc"] == ["candidates", 1, "evidence_refs"]
    assert "uncertainty" not in draft["candidates"][0]["analysis"]


def test_key_order_is_bound_and_the_compact_response_patch_cannot_be_reapplied_to_the_merge():
    inputs = _inputs()
    source = inputs["previous"]["draft"]
    plan = plan_s3_followup(**inputs)
    patch = _model_patch(plan)
    merged = _merge(inputs, plan, patch)
    assert merged == _merge(inputs, plan, patch)
    for other in (merged, dict(reversed(list(source.items())))):
        with pytest.raises(ValueError, match="source draft"):
            apply_s3_schema_patch(source=other, plan=plan, patch=patch)


@pytest.mark.parametrize(("record", "kind", "action"), [
    ({}, "json_syntax", "format_repair"),
    ({"status": "truncated"}, "json_syntax", "existing_route"),
    ({"truncation_inferred": True}, "json_syntax", "existing_route"),
    ({"finish_reason": "length"}, "schema", "existing_route"),
    ({}, "format_content_changed", "existing_route"),
    ({}, "transport_error", "existing_route"),
    ({}, "cancelled", "existing_route"),
    ({"purpose": "scaffold_local_review"}, "schema", "existing_route"),
    ({"route": "legacy_table"}, "schema", "existing_route"),
    ({"response_complete": False}, "schema", "existing_route"),
    ({"draft_unambiguous": False}, "schema", "existing_route"),
    ({"version": 0}, "schema", "existing_route"),
])
def test_format_and_existing_paths_take_precedence(record, kind, action):
    inputs = _inputs()
    inputs["previous"].update(record)
    inputs["error"]["kind"] = kind
    assert plan_s3_followup(**inputs)["action"] == action


@pytest.mark.parametrize("route", ["candidate_reference_repair", "previous_combination_review", "legacy_table"])
def test_current_existing_route_takes_precedence(route):
    inputs = _inputs()
    inputs["scope"]["route"] = route
    assert plan_s3_followup(**inputs)["reason"] == "existing_handler"


def test_no_schema_failure_produces_no_call():
    inputs = _inputs()
    inputs["error"] = None
    assert plan_s3_followup(**inputs)["action"] == "none"


@pytest.mark.parametrize(("changes", "action", "reason"), [
    ({"graph_attempt_authorized": False}, "pending", "graph_attempt_unavailable"),
    ({"attempt_id": "run:S3:1"}, "pending", "graph_attempt_unavailable"),
    ({"input_limit": 0}, "pending", "budget_exhausted"),
    ({"input_limit": 199}, "pending", "budget_exhausted"),
    ({"input_limit": 200}, "schema_retry", "single_bound_field"),
    ({"retry_input_tokens": 1000}, "existing_route", "retry_not_smaller"),
])
def test_send_requires_authorized_attempt_and_smaller_affordable_packet(changes, action, reason):
    inputs = _inputs()
    inputs["remaining"].update(changes)
    plan = plan_s3_followup(**inputs)
    assert (plan["action"], plan["reason"]) == (action, reason)
    assert plan["pending_ids"] == inputs["targets"]["pending_ids"]


def _repair_record(plan, **state):
    fields = plan["fields"]
    return {
        "source_request_key": fields["source_request_key"],
        "target_id": fields["target_id"],
        "repair_key": fields["repair_key"],
        "request_key": "short-call",
        **state,
    }


def test_restart_only_replays_a_saved_reply_with_matching_plan_even_at_zero_budget():
    inputs = _inputs()
    sent = plan_s3_followup(**inputs)
    saved = _repair_record(sent, status="returned", response=_model_patch(sent))
    inputs["remaining"]["repair_calls"] = [saved]
    inputs["remaining"]["input_limit"] = 0

    restored = plan_s3_followup(**json.loads(json.dumps(inputs)))
    assert (restored["action"], restored["reason"]) == ("schema_retry", "saved_reply")
    assert restored["fields"]["replay_request_key"] == "short-call"
    assert _merge(inputs, restored, saved["response"]) == _merge(inputs, sent, saved["response"])

    inputs["targets"]["schema_target"]["options"].reverse()
    assert plan_s3_followup(**inputs)["reason"] == "repair_already_attempted"


def test_uncertain_send_and_truncated_reply_are_never_resent():
    inputs = _inputs()
    plan = plan_s3_followup(**inputs)
    call = _repair_record(plan, status="requesting")
    inputs["remaining"]["repair_calls"] = [call]
    assert plan_s3_followup(**inputs)["reason"] == "send_status_unknown"

    call.update(status="truncated", response="")
    assert plan_s3_followup(**inputs)["action"] == "existing_route"


def test_send_blocked_in_client_does_not_consume_a_repair_attempt():
    inputs = _inputs()
    first = plan_s3_followup(**inputs)
    inputs["remaining"]["repair_calls"] = [_repair_record(first, status="input_budget_exceeded")]
    inputs["remaining"]["input_limit"] = 199
    plan = plan_s3_followup(**inputs)
    assert (plan["action"], plan["reason"]) == ("pending", "budget_exhausted")


def test_simulated_second_failure_uses_next_full_attempt_and_counts_the_failed_short_call():
    inputs = _inputs()
    plan = plan_s3_followup(**inputs)
    bad = {**_model_patch(plan), "target_id": "not-the-requested-branch"}
    calls = [("primary", 1000), ("schema_retry", inputs["remaining"]["retry_input_tokens"])]
    with pytest.raises(ValueError, match="target"):
        _merge(inputs, plan, bad)
    inputs["remaining"].update(
        attempt_id="run:S3:3", repair_calls=[_repair_record(plan, status="returned", response=bad)],
    )
    next_step = plan_s3_followup(**inputs)
    assert (next_step["action"], next_step["reason"]) == ("existing_route", "repair_already_attempted")
    calls.append(("original_full_retry", inputs["remaining"]["full_input_tokens"]))
    assert len(calls) == 3 and sum(tokens for _, tokens in calls) == 2200
    assert next_step["keep_ids"] == ["previous-verified"]
    assert next_step["pending_ids"] == inputs["targets"]["pending_ids"]

    # A later failed main response can have a new request key in the same cycle.
    inputs["previous"]["request_key"] = "new-main-call"
    candidate = inputs["previous"]["draft"]["candidates"][0]
    candidate["candidate_id"] = candidate["analysis"]["target_id"] = "renamed"
    inputs["targets"]["schema_target"]["anchor"]["candidate_id"] = "renamed"
    assert plan_s3_followup(**inputs)["reason"] == "repair_already_attempted"
