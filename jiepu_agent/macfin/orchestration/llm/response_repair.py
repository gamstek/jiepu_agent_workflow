"""Audited grammar-only repairs; never invent chemistry, fields or evidence IDs."""
import json
import hashlib
import re


_CANDIDATE_RESPONSES = ("ScaffoldChoice", "ScaffoldKGChoice", "ModificationChoice", "StructureChoice")


def unfence(text):
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    return text


def scalar_tokens(text, *, include_containers=False, allow_unclosed_final_string=False):
    """Preserve every key/value token and its order across grammar-only repairs."""
    text = unfence(text); result = []; i = 0
    decoder = json.JSONDecoder()
    while i < len(text):
        char = text[i]
        if char in "{}[]":
            if include_containers:result.append(("container",char))
            i += 1; continue
        if char.isspace() or char in ":,":
            i += 1; continue
        if text[i:i+2] in (r"\n", r"\r", r"\t"):
            i += 2; continue
        if char == '"':
            try:
                value, end = decoder.raw_decode(text[i:])
            except json.JSONDecodeError:
                # Only an EOF-terminated string body can be closed by adding
                # punctuation; any other syntax failure still cannot be checked.
                if not allow_unclosed_final_string:
                    raise
                value = json.loads('"' + text[i+1:] + '"')
                result.append(("string", value)); i = len(text); continue
            if not isinstance(value, str):
                raise ValueError("not a JSON string")
            result.append(("string", value)); i += end; continue
        match = re.match(r"-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null", text[i:])
        if not match:
            raise ValueError("non-JSON token; grammar-only repair cannot preserve values")
        result.append(("literal", match[0])); i += len(match[0])
    return result


def _balance_containers(text):
    """Close containers only where an existing closer proves they already ended."""
    out = []; stack = []; quoted = False; escaped = False; repairs = []; i = 0
    while i < len(text):
        char = text[i]
        if quoted:
            out.append(char)
            if escaped: escaped = False
            elif char == "\\": escaped = True
            elif char == '"': quoted = False
            i += 1; continue
        if char == '"':
            quoted = True; out.append(char); i += 1; continue
        if char in "{[":
            stack.append(char); out.append(char); i += 1; continue
        if char in "}]":
            match = "[" if char == "]" else "{"
            if stack and stack[-1] == match:
                stack.pop(); out.append(char); i += 1; continue
            if match in stack:
                while stack and stack[-1] != match:
                    opener = stack.pop()
                    out.append("]" if opener == "[" else "}")
                    repairs.append("inserted_container_closer")
                stack.pop(); out.append(char)
                repairs.append("inserted_container_closer"); i += 1; continue
            out.append(char); i += 1; continue
        out.append(char); i += 1
    if stack and not quoted:
        while stack:
            opener = stack.pop()
            out.append("]" if opener == "[" else "}")
        repairs.append("eof_container_closers")
    return "".join(out), list(dict.fromkeys(repairs))


def _insert_missing_commas(text):
    """Insert a comma only where a completed value must be followed by a member."""
    out = []; repairs = []; stack = []; i = 0
    decoder = json.JSONDecoder()
    def current(): return stack[-1] if stack else None
    while i < len(text):
        char = text[i]
        if char.isspace():
            out.append(char); i += 1; continue
        if char == '"':
            try:
                value, end = decoder.raw_decode(text[i:])
            except json.JSONDecodeError:
                out.append(text[i:]); i = len(text); continue
            token = text[i:i+end]
            node = current()
            if node and node["kind"] == "object":
                if node["state"] == "key_or_end":
                    node["state"] = "colon"
                elif node["state"] == "comma_or_end":
                    out.append(","); repairs.append("missing_comma"); node["state"] = "colon"
                elif node["state"] == "value":
                    node["state"] = "comma_or_end"
            elif node and node["kind"] == "array":
                if node["state"] == "value_or_end":
                    node["state"] = "comma_or_end"
                elif node["state"] == "comma_or_end":
                    out.append(","); repairs.append("missing_comma")
            out.append(token); i += end; continue
        if char in "{[":
            node = current()
            if node and node["kind"] == "array" and node["state"] == "comma_or_end":
                out.append(","); repairs.append("missing_comma")
            stack.append(dict(kind="object" if char == "{" else "array",
                              state="key_or_end" if char == "{" else "value_or_end"))
            out.append(char); i += 1; continue
        if char in "}]":
            if stack: stack.pop()
            node = current()
            if node: node["state"] = "comma_or_end"
            out.append(char); i += 1; continue
        if char == ",":
            node = current()
            if node and node["kind"] == "object" and node["state"] == "comma_or_end":
                node["state"] = "key_or_end"
            elif node and node["kind"] == "array" and node["state"] == "comma_or_end":
                node["state"] = "value_or_end"
            out.append(char); i += 1; continue
        if char == ":":
            node = current()
            if node and node["kind"] == "object" and node["state"] == "colon":
                node["state"] = "value"
            out.append(char); i += 1; continue
        match = re.match(r"-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null", text[i:])
        if not match:
            out.append(char); i += 1; continue
        node = current()
        if node and node["kind"] == "array":
            if node["state"] == "value_or_end":
                node["state"] = "comma_or_end"
            elif node["state"] == "comma_or_end":
                out.append(","); repairs.append("missing_comma")
        elif node and node["kind"] == "object" and node["state"] == "value":
            node["state"] = "comma_or_end"
        out.append(match[0]); i += len(match[0])
    return "".join(out), repairs


def parse_content(text):
    """Repair only unambiguous punctuation: missing commas, unclosed strings/brackets."""
    source = unfence(text)
    try:
        return json.loads(source), source, []
    except json.JSONDecodeError:
        pass
    chars = []; quoted = False; escaped = False; string_open = None; i = 0; repairs = []
    while i < len(source):
        char = source[i]
        if quoted:
            chars.append(char)
            if escaped: escaped = False
            elif char == "\\": escaped = True
            elif char == '"': quoted = False; string_open = None
            i += 1; continue
        if char == '"':
            quoted = True; string_open = len(chars)
        elif source[i:i+2] in (r"\n", r"\r", r"\t"):
            chars.append(" "); repairs.append("exterior_escaped_whitespace"); i += 2; continue
        chars.append(char); i += 1
    normalized = "".join(chars)
    closed_eof_string = False
    if quoted and not escaped and string_open is not None:
        # The opening quote is known; validate that the remaining body is a
        # decodable string before adding the missing closing quote.
        try:
            json.loads('"' + normalized[string_open+1:] + '"')
        except json.JSONDecodeError:
            pass
        else:
            normalized += '"'; repairs.append("eof_string_closer"); closed_eof_string = True
    normalized, balance_repairs = _balance_containers(normalized)
    repairs.extend(balance_repairs)
    normalized, comma_repairs = _insert_missing_commas(normalized)
    repairs.extend(comma_repairs)
    # The string alternative consumes quoted data first; commas inside evidence
    # sentences and SMILES cannot match the second alternative.
    pattern = re.compile(r'("(?:\\.|[^"\\])*")|,(?=\s*[}\]])')
    def comma(match):
        if match.group(1) is not None: return match.group(1)
        repairs.append("trailing_comma"); return ""
    normalized = pattern.sub(comma, normalized)
    data = json.loads(normalized)
    original_tokens = scalar_tokens(source, allow_unclosed_final_string=closed_eof_string)
    if original_tokens != scalar_tokens(normalized):
        raise ValueError("local grammar repair changed key/value tokens")
    return data, normalized, list(dict.fromkeys(repairs))


def remove_benign_candidate_metadata(data, model_name):
    """Only the two observed, non-chemical annotations; all other extras fail."""
    removed = []
    if model_name not in _CANDIDATE_RESPONSES or not isinstance(data, dict):
        return removed
    candidates=data.get("candidates", ())
    if not isinstance(candidates,(list,tuple)):
        return removed
    for index, candidate in enumerate(candidates):
        if not isinstance(candidate, dict): continue
        for key, permitted in (("confidence_source", "model_self_assessment"), ("calibrated", False)):
            if key in candidate and type(candidate[key]) is type(permitted) and candidate[key] == permitted:
                candidate.pop(key)
                removed.append(dict(candidate_index=index, candidate_id=candidate.get("candidate_id"), field=key))
    return removed


def quarantine_program_audit_fields(data, model_name):
    """Keep observed model-written audit notes outside the authoritative schema."""
    notes=[]
    if model_name not in _CANDIDATE_RESPONSES or not isinstance(data,dict):
        return notes
    candidates=data.get("candidates")
    if not isinstance(candidates,list):return notes
    for index,candidate in enumerate(candidates):
        if not isinstance(candidate,dict):continue
        value=candidate.get("annotation_errors")
        # Deliberately narrow: unknown extras and malformed audit notes still fail.
        if isinstance(value,list) and all(isinstance(item,str) for item in value):
            notes.append(dict(candidate_index=index,candidate_id=candidate.get("candidate_id"),
                field_path=f"$.candidates[{index}].annotation_errors",field="annotation_errors",
                value=candidate.pop("annotation_errors"),source="model_response",trusted=False,
                handling="quarantined_note; actual audit is recomputed by program tools"))
    return notes


def quarantine_invalid_scaffold_loss_assignments(data, validation_errors):
    """Detach a peak proposal only when its sole schema error is its loss ID."""
    if not isinstance(data, dict) or not validation_errors:
        return data, []
    candidates = data.get("candidates")
    if not isinstance(candidates, list):
        return data, []
    detach = {}
    for error in validation_errors:
        loc = error.get("loc", ())
        if (len(loc) != 5 or (loc[0], loc[2], loc[4]) != ("candidates", "peak_assignments", "loss_candidate_id")
                or type(loc[1]) is not int or type(loc[3]) is not int or error.get("type") != "string_pattern_mismatch"
                or error.get("ctx", {}).get("pattern") != r"^floss-[0-9a-f]{12}$"):
            return data, []
        candidate_index, assignment_index = loc[1], loc[3]
        if not 0 <= candidate_index < len(candidates) or not isinstance(candidates[candidate_index], dict):
            return data, []
        assignments = candidates[candidate_index].get("peak_assignments")
        if not isinstance(assignments, list) or not 0 <= assignment_index < len(assignments):
            return data, []
        assignment = assignments[assignment_index]
        invalid_id = assignment.get("loss_candidate_id") if isinstance(assignment, dict) else None
        if not isinstance(invalid_id, str) or re.fullmatch(r"floss-[0-9a-f]{12}", invalid_id):
            return data, []
        detach.setdefault(candidate_index, set()).add(assignment_index)
    retained, notes = list(candidates), []
    for candidate_index, excluded in detach.items():
        candidate = candidates[candidate_index]
        assignments = candidate["peak_assignments"]
        retained[candidate_index] = dict(candidate, peak_assignments=[
            row for index, row in enumerate(assignments) if index not in excluded])
        for index in sorted(excluded):
            row = assignments[index]
            notes.append(dict(candidate_id=candidate.get("candidate_id"), peak_id=row.get("peak_id"),
                              field_path=f"$.candidates[{candidate_index}].peak_assignments[{index}].loss_candidate_id",
                              original_assignment=row, source="model_response", trusted=False,
                              handling="quarantined_peak_assignment; invalid loss ID left unresolved"))
    return dict(data, candidates=retained), notes


def context_key(stage, payload, model_name):
    """No reuse across formula reviews, changed candidates or closed branches."""
    scope = {name: payload.get(name) for name in ("formula_candidates", "formula_review", "program_verdict",
        "assembly_task_scope", "modification_task_scope", "scaffold_reference_repair_task")}
    scope["scaffold_ids"] = [r["candidate_id"] for r in payload.get("scaffolds", ())]
    scope["input_hash"] = (payload.get("fact_card") or {}).get("input_hash",payload.get("input_evidence_id"))
    scope.update(stage=stage.value, response_model=model_name, task=payload.get("task", "stage_analysis"))
    return hashlib.sha256(json.dumps(scope, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def formatting_source(records, attempt_id, key):
    used = {r["format_repair_for"] for r in records if r.get("format_repair_for") and r.get("attempt_id") != attempt_id}
    source = next((r for r in reversed(records) if r.get("attempt_id") != attempt_id
        and str(r.get("attempt_id", "")).rsplit(":",2)[0] == str(attempt_id).rsplit(":",2)[0]
        and r.get("analysis_context_key") == key and r.get("output_failure_kind") == "json_syntax"
        and not r.get("format_repair_for") and r.get("request_key") not in used
        and r.get("response") and len(r["response"]) <= 64000), None)
    if source:
        try:
            tokens=scalar_tokens(source["response"],include_containers=True)
            stack=[]
            for kind, value in tokens:
                if kind!="container":continue
                if value in "[{":stack.append("]" if value=="[" else "}")
                elif not stack or stack.pop()!=value:return None
            if stack:return None
        except (ValueError, TypeError): return None
    return source
