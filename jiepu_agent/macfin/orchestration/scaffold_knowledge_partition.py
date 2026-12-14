"""Separate S3's already selected knowledge from the evidence bound to it.

Each shared group names its original packet field and lists its knowledge
items. Rule bindings use knowledge_index. The KG body is a list of [index]
or [index, matches] rows, with literal rows kept in place. Atypical key orders
use a third item in a binding row or an items object around the list.
Both indices are zero-based positions in the corresponding group's items.
The KG group's review_status and scope apply to all its shared reference excerpts.
"""

import hashlib
import json
from copy import deepcopy


_RULES = "rules"
_KG = "kg_references"
_INDEX = "knowledge_index"
_ORDER = "knowledge_key_order"
_MARKERS = {_INDEX, _ORDER}
_FIELDS = {
    _RULES: ("evidence_id", "source", "lines", "section", "rule", "excerpt", "conditions", "counterexamples"),
    _KG: ("source", "lines", "section", "rule", "kind", "layer", "matches", "table", "term",
          "excerpt", "conditions", "counterexamples"),
}
_REQUIRED = {
    _RULES: {"source", "excerpt", "evidence_id"},
    _KG: {"source", "excerpt", "kind", "layer"},
}
_BINDING = {_RULES: "evidence_id", _KG: "matches"}
_KG_FIELDS = ("review_status", "scope", "items")


def _line_range(value):
    return isinstance(value, list) and (
        not value or (len(value) == 2 and all(type(line) is int for line in value))
    )


def _source_sections(value):
    return isinstance(value, list) and all(
        isinstance(row, dict) and "excerpt" in row and row.keys() <= {"lines", "excerpt"}
        and isinstance(row["excerpt"], str) and _line_range(row.get("lines", []))
        for row in value
    )


def _known_row(row, category):
    if not isinstance(row, dict) or not _REQUIRED[category] <= row.keys() <= set(_FIELDS[category]):
        return False
    for key, value in row.items():
        if key in {"conditions", "counterexamples"}:
            valid = _source_sections(value)
        elif key == "lines":
            valid = _line_range(value)
        elif key == "matches":
            valid = isinstance(value, list)
        else:
            valid = isinstance(value, str)
        if not valid:
            return False
    return True


def _reference_policy(block):
    return block.get("review_status") == "source_extracted" and isinstance(block.get("scope"), str)


def _with_order(binding, row, fields):
    if tuple(row) != tuple(key for key in fields if key in row):
        binding[_ORDER] = list(row)
    return binding


def _split_rows(rows, category):
    fields, bound = _FIELDS[category], _BINDING[category]
    entries, keys = {}, []
    for row in rows:
        if not _known_row(row, category):
            keys.append(None)
            continue
        static = {key: row[key] for key in fields if key != bound and key in row}
        signature = json.dumps(static, ensure_ascii=False, separators=(",", ":"))
        entries.setdefault(signature, static)
        keys.append(signature)

    def order(signature):
        static = entries[signature]
        return (static["source"], tuple(static.get("lines", ())), static.get("section", ""),
                static.get("rule", ""), hashlib.sha256(signature.encode("utf-8")).digest(), signature)

    ordered = sorted(entries, key=order)
    indices = {signature: index for index, signature in enumerate(ordered)}
    bindings = []
    for row, signature in zip(rows, keys):
        if signature is None:
            bindings.append(row)
            continue
        binding = {_INDEX: indices[signature]}
        if bound in row:
            binding[bound] = row[bound]
        _with_order(binding, row, fields)
        if category == _RULES:
            bindings.append(binding)
        elif _ORDER in binding:
            bindings.append([binding[_INDEX], binding.get(bound), binding[_ORDER]])
        elif bound in binding:
            bindings.append([binding[_INDEX], binding[bound]])
        else:
            bindings.append([binding[_INDEX]])
    return [entries[signature] for signature in ordered], bindings


def split_selected_knowledge(packet: dict) -> tuple[list, dict]:
    """Partition the final logical packet. Unrecognized rows stay at their positions.

    An ambiguous marker in an input row returns a detached, unsplit packet.
    Both outputs are independent of the input and of each other.
    """
    body = deepcopy(packet)
    kg = body.get(_KG)
    rule_rows = body.get(_RULES)
    kg_rows = (kg["items"] if isinstance(kg, dict) and kg.keys() == set(_KG_FIELDS)
               and _reference_policy(kg) else None)
    shared = []
    for category, rows in ((_RULES, rule_rows), (_KG, kg_rows)):
        if not isinstance(rows, list):
            continue
        # Literal KG array rows would be ambiguous with compact bindings.
        if category == _KG and any(isinstance(row, list) for row in rows):
            return [], deepcopy(packet)
        if any(isinstance(row, dict) and _MARKERS & row.keys() for row in rows):
            return [], deepcopy(packet)
        static, bindings = _split_rows(rows, category)
        if not static:
            continue
        group = {"category": category}
        if category == _RULES:
            body[_RULES] = bindings
        else:
            group.update(review_status=kg["review_status"], scope=kg["scope"])
            ordered = _with_order({"items": bindings}, kg, _KG_FIELDS)
            body[_KG] = ordered if _ORDER in ordered else bindings
        group["items"] = static
        shared.append(group)
    return deepcopy(shared), body


def _restore_order(row, order_holder, fields):
    keys = order_holder.get(_ORDER, [key for key in fields if key in row])
    if (not isinstance(keys, list) or not all(isinstance(key, str) for key in keys)
            or len(keys) != len(row) or set(keys) != row.keys()):
        raise ValueError("Invalid S3 knowledge key order")
    return {key: row[key] for key in keys}


def _unpack_kg_binding(values):
    if not 1 <= len(values) <= 3:
        raise ValueError("Invalid S3 KG binding length")
    binding = {_INDEX: values[0]}
    if len(values) >= 2:
        if isinstance(values[1], list):
            binding["matches"] = values[1]
        elif values[1] is not None or len(values) != 3:
            raise ValueError("Invalid S3 KG binding matches")
    if len(values) == 3:
        binding[_ORDER] = values[2]
    return binding


def _restore_rows(items, rows, category):
    if not isinstance(items, list) or not items or not isinstance(rows, list):
        raise ValueError("Invalid S3 knowledge items or bindings")
    fields, bound = _FIELDS[category], _BINDING[category]
    for item in items:
        if (not isinstance(item, dict) or bound in item
                or not _known_row({bound: "" if category == _RULES else [], **item}, category)):
            raise ValueError("Invalid S3 shared knowledge item")

    used, restored = set(), []
    for binding in rows:
        if category == _KG and isinstance(binding, list):
            binding = _unpack_kg_binding(binding)
        elif not isinstance(binding, dict) or not _MARKERS & binding.keys():
            restored.append(binding)
            continue
        elif category == _KG:
            raise ValueError("Invalid S3 KG binding layout")
        index = binding.get(_INDEX)
        if (type(index) is not int or not 0 <= index < len(items)
                or not binding.keys() <= {_INDEX, _ORDER, bound}
                or (category == _RULES and not isinstance(binding.get(bound), str))
                or (category == _KG and bound in binding and not isinstance(binding[bound], list))):
            raise ValueError("Invalid S3 knowledge index or binding")
        used.add(index)
        row = deepcopy(items[index])
        if bound in binding:
            row[bound] = binding[bound]
        restored.append(_restore_order(row, binding, fields))
    if len(used) != len(items):
        raise ValueError("Unreferenced S3 shared knowledge item")
    return restored


def restore_selected_knowledge(shared: list, body: dict) -> dict:
    """Reconstruct the original packet, or raise ValueError for invalid layout data."""
    if not isinstance(shared, list) or not isinstance(body, dict):
        raise ValueError("Invalid S3 knowledge partition")
    packet = deepcopy(body)
    seen = set()
    for group in shared:
        category = group.get("category") if isinstance(group, dict) else None
        if category not in (_RULES, _KG) or category in seen:
            raise ValueError("Invalid or repeated S3 knowledge category")
        seen.add(category)
        if category == _RULES and group.keys() == {"category", "items"}:
            packet[_RULES] = _restore_rows(group["items"], packet.get(_RULES), category)
        elif (category == _KG and group.keys() == {"category", *_KG_FIELDS}
              and _reference_policy(group)):
            kg = packet.get(_KG)
            if isinstance(kg, list):
                kg = {"items": kg}
            elif not isinstance(kg, dict) or kg.keys() != {"items", _ORDER}:
                raise ValueError("Invalid S3 KG reference bindings")
            row = dict(review_status=group["review_status"], scope=group["scope"],
                       items=_restore_rows(group["items"], kg.get("items"), category))
            packet[_KG] = _restore_order(row, kg, _KG_FIELDS)
        else:
            raise ValueError("Invalid S3 knowledge group")
    return packet
