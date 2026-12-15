"""Expand concise S3 composition assignments using only the delivered relations."""

COMPOSITION_ID = "composition_loss_id"
ASSIGNMENT_FIELDS = ("peak_id", "fragment_candidate_id", "loss_candidate_id", "loss_observation_id",
                     "explanation_basis", "region")
MODEL_FIELDS = ("channel", "path_id", "rule_refs", "evidence_refs", "confidence_level")
INSTRUCTIONS = (
    "\n同母式的严格组成归属优先在 peak_assignments 中只填 composition_loss_id（可见 strict_relations 的 candidate_id）"
    "和 channel。可保留 path_id、rule_refs、evidence_refs、confidence_level。其余字段由程序按该行恢复。"
    "规则假设、离子或归属不确定时使用完整对象，保留反证及未解决的问题。"
)


def compact_assignment_schema(schema):
    spec = schema["$defs"]["PeakAssignment"]
    fields = spec["properties"]
    schema["$defs"]["CompositionAssignmentReference"] = {
        "type": "object",
        "additionalProperties": False,
        "properties": {COMPOSITION_ID: fields["loss_candidate_id"]["anyOf"][0],
                       **{key: fields[key] for key in MODEL_FIELDS}},
        "required": [COMPOSITION_ID, "channel"],
    }
    items = schema["$defs"]["ScaffoldProposal"]["properties"]["peak_assignments"]["items"]
    items["anyOf"] = [{"$ref": items.pop("$ref")}, {"$ref": "#/$defs/CompositionAssignmentReference"}]
    return schema


def strict_assignment_index(payload):
    """Index only unambiguous, explicitly delivered composition assignments."""
    rows = payload.get("strict_relations", ())
    if "scaffold_required_records" in payload:
        rows = payload["scaffold_required_records"].get("strict_relations", ())
    seen, indexed = set(), {}
    for row in rows:
        key = row.get("formula_candidate_id"), row.get("candidate_id")
        if key in seen:
            indexed.pop(key, None)
            continue
        seen.add(key)
        assignment = row.get("assignment_fields") or {}
        if (all(isinstance(part, str) and part for part in key)
                and set(ASSIGNMENT_FIELDS) == assignment.keys()
                and assignment["loss_candidate_id"] == key[1]
                and assignment["explanation_basis"] == "composition_relation"
                and assignment["region"] == "unknown"):
            indexed[key] = assignment
    return indexed


def expand_composition_assignments(data, index):
    """Use the normal Pydantic and chemistry checks for expanded rows."""
    changed = 0
    if not isinstance(data, dict) or not isinstance(data.get("candidates"), list):
        return changed
    for candidate in data["candidates"]:
        if not isinstance(candidate, dict) or not isinstance(candidate.get("peak_assignments"), list):
            continue
        formula = candidate.get("formula_candidate_id")
        for i, row in enumerate(candidate["peak_assignments"]):
            if not isinstance(row, dict) or COMPOSITION_ID not in row:
                continue
            loss = row[COMPOSITION_ID]
            assignment = index.get((formula, loss)) if isinstance(loss, str) and isinstance(formula, str) else None
            # Leave malformed references for normal schema rejection.
            if assignment is None or row.keys() - {COMPOSITION_ID, *MODEL_FIELDS} or "channel" not in row:
                continue
            candidate["peak_assignments"][i] = {**assignment, **{k: v for k, v in row.items() if k != COMPOSITION_ID}}
            changed += 1
    return changed
