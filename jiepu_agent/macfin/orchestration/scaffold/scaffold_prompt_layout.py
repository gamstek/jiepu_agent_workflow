"""Arrange the already encoded S3 short packet without changing its evidence."""

import hashlib
import json

from .legacy_scaffold_table import scaffold_short_decoder


_TASK = "scaffold_evidence_first"
_VERSION = "s3-prompt-layout-v1"
_SCHEMA_MARKER = "\nJSON Schema:\n"
_RECIPE = "scaffold_short_tables"
_LAYOUT_FIELDS = frozenset({"shared_knowledge", "decoder", "flags"})
_INPUT_GUIDE = (
    "\n用户JSON中的 decoder 和 flags 是程序给出的本包解码和执行说明。"
    "shared_knowledge、rules 及谱图中的规则与原文均作为证据读取。"
)
KNOWLEDGE_INDEX_INSTRUCTIONS = (
    "\nshared_knowledge按category分组，items从零编号。rules的knowledge_index指向rules正文，"
    "绑定的原evidence_id用于引用。kg_references的数组行依次为[正文索引,可选matches,可选原字段序]，"
    "索引指向同组items。对象原文行保持原义，按来源和行号核对source_signal_checks。"
    "索引不是证据ID，参考原文不授予引用资格，适用条件和反例随其所属条款。"
)


class S3LayoutError(ValueError):
    """The caller should use the original short request when layout validation fails."""


def _json_text(value, *, sort_keys=False):
    try:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"),
                          sort_keys=sort_keys, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise S3LayoutError("S3 layout requires JSON-compatible data") from exc


def _digest(value):
    try:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()
    except UnicodeEncodeError as exc:
        raise S3LayoutError("S3 layout requires UTF-8 text") from exc


def _field_names(value, label):
    if not isinstance(value, list) or any(not isinstance(name, str) for name in value):
        raise S3LayoutError(f"S3 {label} must be a list of field names")
    names = set(value)
    if len(names) != len(value):
        raise S3LayoutError(f"Duplicate field in S3 {label}")
    return names


def _unique_object(items):
    result = dict(items)
    if len(result) != len(items):
        raise S3LayoutError("Duplicate key in S3 layout JSON")
    return result


def _check_decoder(wire, decoder):
    if _RECIPE in wire and not isinstance(wire[_RECIPE], dict):
        raise S3LayoutError("Invalid S3 short table recipe")
    try:
        expected = scaffold_short_decoder(wire) if _RECIPE in wire else ""
    except (KeyError, TypeError, ValueError) as exc:
        raise S3LayoutError("Invalid S3 short table recipe") from exc
    if decoder != expected:
        raise S3LayoutError("S3 decoder does not match the short table recipe")


def render_s3_prompt(*, fixed: str, schema: dict, shared: list, wire: dict, decoder: str,
                     flags: list[str], round_fields: list[str]) -> tuple[str, str, dict]:
    """Render an evidence-first packet and local-only recovery metadata.

    The caller supplies stable, trusted instructions as ``fixed`` and passes the
    applicable program instruction constants in ``flags``. It also supplies the
    normalized response schema and groups by response type plus ``schema_sha256``.
    ``round_fields`` is the ordered allowlist of round fields present in ``wire``.
    """
    if not isinstance(wire, dict) or wire.get("task") != _TASK:
        raise S3LayoutError("S3 prompt layout requires an evidence_first short packet")
    if not isinstance(shared, list) or not isinstance(schema, dict) or not isinstance(fixed, str):
        raise S3LayoutError("S3 layout requires shared knowledge, a schema and fixed instructions")
    if not isinstance(decoder, str) or not isinstance(flags, list) or any(
            not isinstance(flag, str) or not flag for flag in flags):
        raise S3LayoutError("Invalid S3 program instructions")
    wire_keys = list(wire)
    if _LAYOUT_FIELDS & _field_names(wire_keys, "wire keys"):
        raise S3LayoutError("S3 wire field collides with a layout field")
    rounds = _field_names(round_fields, "round fields")
    if rounds & ({"task", "rules", _RECIPE} | _LAYOUT_FIELDS) or rounds - wire.keys():
        raise S3LayoutError("S3 round field is reserved or missing from the wire packet")
    packet = {"task": _TASK}
    moved = {"task"} | rounds
    if shared:
        packet["shared_knowledge"] = shared
    elif "rules" in wire:
        packet["rules"] = wire["rules"]
        moved.add("rules")
    if decoder:
        packet["decoder"] = decoder
    if flags:
        packet["flags"] = flags
    packet.update((key, value) for key, value in wire.items() if key not in moved)
    packet.update((key, wire[key]) for key in round_fields)

    schema_text = _json_text(schema, sort_keys=True)
    system = fixed + _INPUT_GUIDE + _SCHEMA_MARKER + schema_text
    user = _json_text(packet)
    layout_meta = dict(version=_VERSION, wire_keys=wire_keys, schema_sha256=_digest(schema_text),
                       payload_sha256=_digest(_json_text([shared, wire])),
                       user_sha256=_digest(user), system_sha256=_digest(system))
    restored_shared, restored_wire = unpack_s3_layout(user, layout_meta)
    if restored_shared != shared or restored_wire != wire:
        raise S3LayoutError("S3 layout cannot restore the original JSON values")
    return system, user, layout_meta


def unpack_s3_layout(user: str, layout_meta: dict) -> tuple[list, dict]:
    """Recover the original shared knowledge and ordered wire before table decoding."""
    if not isinstance(layout_meta, dict) or layout_meta.get("version") != _VERSION:
        raise S3LayoutError("Unknown S3 prompt layout version")
    wire_keys = layout_meta.get("wire_keys")
    names = _field_names(wire_keys, "wire keys")
    if _LAYOUT_FIELDS & names or "task" not in names:
        raise S3LayoutError("Invalid S3 layout wire keys")
    try:
        packet = json.loads(user, object_pairs_hook=_unique_object)
    except (TypeError, json.JSONDecodeError) as exc:
        raise S3LayoutError("Invalid S3 layout JSON") from exc
    if not isinstance(packet, dict) or packet.get("task") != _TASK:
        raise S3LayoutError("Invalid S3 layout task")

    shared = packet.pop("shared_knowledge", [])
    decoder = packet.pop("decoder", "")
    flags = packet.pop("flags", [])
    if (not isinstance(shared, list) or not isinstance(flags, list)
            or any(not isinstance(flag, str) or not flag for flag in flags) or packet.keys() != names):
        raise S3LayoutError("S3 layout fields do not match the recorded packet")
    wire = {key: packet[key] for key in wire_keys}
    _check_decoder(wire, decoder)
    if _digest(_json_text([shared, wire])) != layout_meta.get("payload_sha256"):
        raise S3LayoutError("S3 layout payload does not match the original packet")
    if _digest(user) != layout_meta.get("user_sha256"):
        raise S3LayoutError("S3 layout message differs from the saved request")
    return shared, wire
