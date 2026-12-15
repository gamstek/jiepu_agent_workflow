"""Plan and apply S3 main-response schema repairs without sending requests.

The caller supplies the scope of the actual delivered logical packet and the
parsed, cleaned draft. It owns transport, persistence, and all domain checks
after the full response schema has been revalidated.
"""

from copy import deepcopy
from hashlib import sha256
import json

from pydantic import ValidationError


FOLLOWUP_VERSION = 1
SCHEMA_RETRY_INSTRUCTIONS = (
    "只修复指定的单一字段。仅从 options 选择一个原值，"
    "按目标实际证据核对限制，逐字返回 target_id 和 value。"
)

_MAIN_MODELS = ("ScaffoldChoice", "ScaffoldKGChoice")
_SCOPE_FIELDS = (
    "run_id", "formula_review_round", "analysis_context_key", "fact_card_hash",
    "active_branches", "closed_candidate_ids", "response_model", "schema_digest",
    "delivered_packet_digest",
)
_DELEGATED_ROUTES = {
    "truncated", "transport_error", "http_error", "cancelled",
    "candidate_reference_repair", "previous_combination_review", "complete_review",
    "legacy_table",
}


def s3_followup_digest(value, *, ordered=False):
    """Hash JSON data. Use ordered=True for the cleaned response draft."""
    encoded = json.dumps(value, ensure_ascii=False, allow_nan=False,
                         sort_keys=not ordered, separators=(",", ":"))
    return sha256(encoded.encode("utf-8")).hexdigest()


def collect_s3_schema_errors(error: ValidationError) -> list[dict]:
    """Save machine-readable diagnostics without raw values or exception context."""
    return [
        {"loc": list(row["loc"]), "type": row["type"]}
        for row in error.errors(include_input=False, include_context=False, include_url=False)
    ]


def s3_draft_is_unambiguous(normalized: str) -> bool:
    """Check parse_content's JSON text before field cleanup or hashing a draft."""
    def unique_object(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("duplicate object key")
        return obj

    def reject_constant(value):
        raise ValueError("non-JSON constant: " + value)

    try:
        return isinstance(json.loads(normalized, object_pairs_hook=unique_object,
                                     parse_constant=reject_constant), dict)
    except (TypeError, ValueError, RecursionError):
        return False


def _main_schema(name):
    # Import lazily so the model client can use this module during integration.
    from ..core.real_nodes import ScaffoldChoice, ScaffoldKGChoice

    return {"ScaffoldChoice": ScaffoldChoice, "ScaffoldKGChoice": ScaffoldKGChoice}[name]


def _schema_digest(name):
    from ..llm.model_client import normalize_scaffold_response_schema

    schema = _main_schema(name).model_json_schema()
    return s3_followup_digest(normalize_scaffold_response_schema(schema))


def _scope_matches(saved, current):
    if not isinstance(saved, dict) or not all(key in current for key in _SCOPE_FIELDS):
        return False
    if (current["response_model"] not in _MAIN_MODELS
            or type(current["formula_review_round"]) is not int
            or current["formula_review_round"] < 0
            or not isinstance(current["active_branches"], dict)
            or not isinstance(current["closed_candidate_ids"], list)):
        return False
    string_keys = ("run_id", "analysis_context_key", "fact_card_hash", "schema_digest",
                   "delivered_packet_digest")
    if any(not isinstance(current[key], str) or not current[key] for key in string_keys):
        return False
    # Comparing the whole versioned scope also binds the optional evidence view.
    try:
        return (s3_followup_digest(saved) == s3_followup_digest(current)
                and current["schema_digest"] == _schema_digest(current["response_model"]))
    except (TypeError, ValueError):
        return False


def _leaf_parent(draft, loc):
    """Resolve an exact object field. Reject indices that can alias other rows."""
    if not loc or not isinstance(loc[-1], str):
        return None
    node = draft
    for part in loc[:-1]:
        if isinstance(part, str) and isinstance(node, dict) and part in node:
            node = node[part]
        elif type(part) is int and isinstance(node, list) and 0 <= part < len(node):
            node = node[part]
        else:
            return None
    return node if isinstance(node, dict) else None


def _local_value(loc, kind, parent):
    if (len(loc) == 3 and loc[0] == "unresolved" and type(loc[1]) is int
            and loc[2] == "missing_evidence" and kind == "tuple_type"):
        value = parent.get("missing_evidence")
        if isinstance(value, str) and value.strip():
            return [value]
    return None


def _uncertainty_anchor(draft, loc, parent):
    if (len(loc) != 4 or loc[0] != "candidates" or type(loc[1]) is not int
            or loc[2:] != ["analysis", "uncertainty"] or "uncertainty" in parent):
        return None
    proposals = draft["candidates"]
    if any(not isinstance(proposal, dict) for proposal in proposals):
        return None
    ids = [proposal.get("candidate_id") for proposal in proposals]
    if any(not isinstance(cid, str) or not cid for cid in ids) or len(ids) != len(set(ids)):
        return None
    proposal = proposals[loc[1]]
    anchor = {key: proposal.get(key) for key in ("candidate_id", "formula_candidate_id", "subtype")}
    if (not all(isinstance(value, str) and value for value in anchor.values())
            or parent.get("target_id") != anchor["candidate_id"]
            or parent.get("target_kind") != "scaffold"):
        return None
    related = [row for row in proposals if row.get("formula_candidate_id") == anchor["formula_candidate_id"]
               and row.get("subtype") == anchor["subtype"]]
    return anchor if len(related) == 1 else None


def _retry_request(draft, loc, parent, target, scope):
    # This experimental leaf is eligible only with a caller-supplied target
    # and a list of program-approved strings from the same delivered branch.
    anchor = _uncertainty_anchor(draft, loc, parent)
    if anchor is None or not isinstance(target, dict):
        return None
    formula = anchor["formula_candidate_id"]
    precursor = scope["active_branches"].get(formula)
    if (not isinstance(precursor, str) or not precursor
            or anchor["candidate_id"] in scope["closed_candidate_ids"]):
        return None
    anchor["precursor_hypothesis_id"] = precursor
    if target.get("anchor") != anchor:
        return None
    evidence_by_formula = scope.get("branch_evidence", {})
    if not isinstance(evidence_by_formula, dict):
        return None
    branch_evidence = evidence_by_formula.get(formula)
    if not isinstance(branch_evidence, dict):
        return None
    options = target.get("options")
    if not isinstance(options, list) or len(options) < 2:
        return None
    evidence = {}
    selected = []
    values = []
    for option in options:
        if not isinstance(option, dict):
            return None
        value = option.get("value")
        refs = option.get("evidence_ids")
        if (not isinstance(value, str) or not value.strip() or len(value) > 800
                or value in values or not isinstance(refs, list) or not refs
                or any(not isinstance(ref, str) or ref not in branch_evidence for ref in refs)):
            return None
        values.append(value)
        selected.append({"value": value, "evidence_ids": refs})
        for ref in refs:
            evidence[ref] = branch_evidence[ref]

    target_id = s3_followup_digest([
        scope["run_id"], scope["formula_review_round"], scope["fact_card_hash"],
        formula, precursor, anchor["subtype"], "analysis.uncertainty",
    ])
    return {
        "task": "scaffold_schema_retry",
        "target_id": target_id,
        "field": "analysis.uncertainty",
        "anchor": anchor,
        "options": selected,
        "evidence": evidence,
    }


def _saved_repair(remaining, fields):
    """Find an existing call for this source or this target in the same cycle."""
    target_id = fields["target_id"]
    source_key = fields["source_request_key"]
    for row in reversed(remaining.get("repair_calls", ())):
        if row.get("status") == "input_budget_exceeded":
            continue
        if row.get("source_request_key") == source_key or row.get("target_id") == target_id:
            return row
    return None


def uncertainty_repair_target(previous, logical, scope):
    """Offer only program-confirmed caveats from the delivered branch and conditions."""
    issues = previous.get("issues", ())
    if len(issues) != 1 or issues[0].get("type") != "missing":
        return None
    loc = issues[0]["loc"]
    draft = previous["draft"]
    parent = _leaf_parent(draft, loc)
    if parent is None or (anchor := _uncertainty_anchor(draft, loc, parent)) is None:
        return None
    fid = anchor["formula_candidate_id"]
    hid = scope["active_branches"].get(fid)
    candidates = logical.get("scaffold_candidates", ())
    branch = next((row for row in candidates if row["formula_candidate_id"] == fid
                   and row.get("precursor_hypothesis_id") == hid and row.get("status") == "eligible"
                   and row["subtype"] == anchor["subtype"]), None)
    if branch is None:
        return None
    refs = [key for key in logical.get("evidence_refs", ()) if key in logical.get("allowed_evidence_ids", ())]
    if not refs:
        return None
    limits = logical.get("conditions", {})
    options = []
    if limits.get("collision_energy_status") in ("unknown", "missing", "unavailable"):
        options.append("当前谱的碰撞能条件未核实，需保留母核判定的不确定性。")
    if limits.get("instrument_status") in ("unknown", "missing", "unavailable"):
        options.append("当前谱的仪器条件未核实，需保留母核判定的不确定性。")
    if limits.get("hard_missing_peak_veto") is False:
        options.append("当前实验条件下，缺峰不能单独排除该母核。")
    if len(options) < 2:
        return None
    anchor["precursor_hypothesis_id"] = hid
    return {"anchor": anchor, "options": [{"value": value, "evidence_ids": refs[:1]} for value in options]}


def plan_s3_followup(*, previous: dict | None, error: dict | None,
                     targets: dict, scope: dict, remaining: dict) -> dict:
    """Return a versioned C1 decision using trusted caller snapshots.

    previous: v1 S3 response record with request/attempt IDs, route, complete
    response flag and, for schema errors, a cleaned draft, the result of
    s3_draft_is_unambiguous() on the normalized reply, and the delivered scope.
    The scope carries formula-to-precursor bindings and,
    for the experimental route, the delivered branch_evidence by formula/ID.
    error: kind and issues from collect_s3_schema_errors().
    targets: verified_candidate_ids, pending_ids, and optional schema_target
    supplied by program policy. A previous raw response cannot authorize it.
    remaining: current graph attempt ID, graph_attempt_authorized, input_limit
    (after output reserve), full_input_tokens, retry_input_tokens, repair_calls.
    On retry_not_costed, render fields["request"] with the supplied instructions
    and response schema, count the complete messages, and call the planner again.
    repair_calls are persisted summaries with the logical repair key, source and
    target IDs, actual request_key, status, and the saved response if present.
    """
    def decision(action, reason, fields=None):
        return {
            "version": FOLLOWUP_VERSION,
            "action": action,
            "reason": reason,
            "fields": deepcopy(fields) if fields is not None else {},
            "keep_ids": list(targets.get("verified_candidate_ids", ())),
            "pending_ids": deepcopy(list(targets.get("pending_ids", ()))),
        }

    if error is None:
        return decision("none", "no_schema_failure")
    previous = previous or {}
    kind = error.get("kind")
    route = previous.get("route")
    if (kind in _DELEGATED_ROUTES or route in _DELEGATED_ROUTES
            or previous.get("status") in _DELEGATED_ROUTES
            or scope.get("route") in _DELEGATED_ROUTES
            or previous.get("finish_reason") in ("length", "max_tokens")
            or previous.get("truncation_inferred")):
        return decision("existing_route", "existing_handler")
    if (previous.get("version") != FOLLOWUP_VERSION or previous.get("stage") != "S3"
            or previous.get("purpose") != "scaffold_evidence_first"
            or route != "evidence_first" or previous.get("response_complete") is not True):
        return decision("existing_route", "main_reply_unavailable")
    if kind == "json_syntax":
        return decision("format_repair", "json_syntax")
    if kind != "schema":
        return decision("existing_route", "existing_handler")

    issues = error.get("issues")
    if not isinstance(issues, list) or len(issues) != 1 or not isinstance(issues[0], dict):
        return decision("existing_route", "field_not_eligible")
    loc = issues[0].get("loc")
    error_type = issues[0].get("type")
    draft = previous.get("draft")
    source_key = previous.get("request_key")
    source_attempt = previous.get("attempt_id")
    if (previous.get("draft_unambiguous") is not True or not isinstance(draft, dict)
            or not isinstance(source_key, str) or not source_key
            or not isinstance(source_attempt, str) or not source_attempt):
        return decision("existing_route", "main_reply_unavailable")
    if not _scope_matches(previous.get("scope"), scope):
        return decision("existing_route", "scope_changed")
    parent = _leaf_parent(draft, loc) if isinstance(loc, list) else None
    if parent is None:
        return decision("existing_route", "field_not_eligible")

    try:
        draft_digest = s3_followup_digest(draft, ordered=True)
    except (TypeError, ValueError):
        return decision("existing_route", "main_reply_unavailable")
    fields = {
        "loc": loc,
        "source_request_key": source_key,
        "source_attempt_id": source_attempt,
        "draft_digest": draft_digest,
        "scope_digest": s3_followup_digest(scope),
        "response_model": scope["response_model"],
        "schema_digest": scope["schema_digest"],
    }
    local_value = _local_value(loc, error_type, parent)
    if local_value is not None:
        fields["target_id"] = s3_followup_digest([source_key, loc])
        fields["patch"] = {"target_id": fields["target_id"], "value": local_value}
        return decision("schema_local", "lossless_shape_repair", fields)

    target = targets.get("schema_target")
    request = _retry_request(draft, loc, parent, target, scope) if error_type == "missing" else None
    if request is None:
        return decision("existing_route", "field_not_eligible")
    fields["target_id"] = request["target_id"]
    fields["request"] = request
    fields["instructions"] = SCHEMA_RETRY_INSTRUCTIONS
    fields["response_schema"] = {
        "type": "object",
        "required": ["target_id", "value"],
        "additionalProperties": False,
        "properties": {
            "target_id": {"const": request["target_id"]},
            "value": {"type": "string", "enum": [option["value"] for option in request["options"]]},
        },
    }
    attempt_id = remaining.get("attempt_id")
    fields["repair_key"] = s3_followup_digest([
        FOLLOWUP_VERSION, attempt_id, source_key, fields["draft_digest"], fields["scope_digest"],
        fields["instructions"], request, fields["response_schema"],
    ])
    saved = _saved_repair(remaining, fields)
    if saved is not None:
        if saved.get("status") == "requesting" and saved.get("response") is None:
            return decision("existing_route", "send_status_unknown")
        if saved.get("status") in _DELEGATED_ROUTES:
            return decision("existing_route", "existing_handler")
        if (saved.get("repair_key") == fields["repair_key"]
                and saved.get("response") is not None and saved.get("request_key")):
            fields["replay_request_key"] = saved["request_key"]
            return decision("schema_retry", "saved_reply", fields)
        return decision("existing_route", "repair_already_attempted")

    if (remaining.get("graph_attempt_authorized") is not True
            or not isinstance(attempt_id, str) or not attempt_id or attempt_id == source_attempt):
        return decision("pending", "graph_attempt_unavailable")
    limit = remaining.get("input_limit")
    short = remaining.get("retry_input_tokens")
    full = remaining.get("full_input_tokens")
    if type(limit) is not int or limit <= 0:
        return decision("pending", "budget_exhausted")
    if short is None or full is None:
        return decision("pending", "retry_not_costed", fields)
    if not (type(short) is type(full) is int and 0 < short < full):
        return decision("existing_route", "retry_not_smaller")
    if short > limit:
        return decision("pending", "budget_exhausted")
    return decision("schema_retry", "single_bound_field", fields)


def apply_s3_schema_patch(*, source: dict, plan: dict, patch: dict) -> dict:
    """Merge a single patch into the original draft and validate the full schema."""
    action = plan.get("action")
    if plan.get("version") != FOLLOWUP_VERSION or action not in ("schema_local", "schema_retry"):
        raise ValueError("plan does not authorize a schema patch")
    fields = plan["fields"]
    if s3_followup_digest(source, ordered=True) != fields["draft_digest"]:
        raise ValueError("source draft does not match the planned repair")
    if (not isinstance(patch, dict) or set(patch) != {"target_id", "value"}
            or patch["target_id"] != fields["target_id"]):
        raise ValueError("schema patch does not identify exactly one permitted target")

    loc = fields["loc"]
    candidate = deepcopy(source)
    parent = _leaf_parent(candidate, loc)
    if parent is None:
        raise ValueError("schema patch path no longer identifies a field")
    value = patch["value"]
    if action == "schema_local":
        expected = _local_value(loc, "tuple_type", parent)
        if expected is None or value != expected:
            raise ValueError("local schema patch must preserve the original value")
    else:
        anchor = _uncertainty_anchor(candidate, loc, parent)
        request = fields["request"]
        if (anchor is None or any(request["anchor"].get(key) != item for key, item in anchor.items())
                or not isinstance(value, str)
                or value not in fields["response_schema"]["properties"]["value"]["enum"]):
            raise ValueError("schema patch value is outside the evidence-bound choices")
    parent[loc[-1]] = deepcopy(value)

    model_name = fields["response_model"]
    if _schema_digest(model_name) != fields["schema_digest"]:
        raise ValueError("response schema changed since the patch was planned")
    _main_schema(model_name).model_validate(candidate)
    return candidate
