"""Lossless table encoding for the JSON-normalized legacy S3 context."""

import hashlib
import json
from collections import defaultdict
from copy import deepcopy
from itertools import groupby

from .scaffold_path_codec import (
    BRANCH_TOPOLOGY_INSTRUCTIONS, PATH_STEP_INSTRUCTIONS, REVIEW_PATH_STEP_INSTRUCTIONS,
    reference_branch_topology, reference_path_steps, restore_branch_topology, restore_path_steps,
)
from .scaffold_relation_tables import GROUP_INSTRUCTIONS, expand_relations, group_relations


_TABLE = "$table"
_LITERAL = "$literal"
_REVIEW = "$scaffold_review"
_SHORT_TABLES = "scaffold_short_tables"
_RESERVED = frozenset({_TABLE, _LITERAL, _REVIEW})
_EXPLICIT_EVIDENCE_FIELDS = frozenset({
    "peaks", "fragment_formula_candidates", "formula_loss_candidates", "precursor_losses", "precursor_products",
    "diagnostic_rule_catalog", "diagnostic_hits", "weak_diagnostic_hits", "contrasting_channels",
})
_REVIEW_EXPLICIT_FIELDS = _EXPLICIT_EVIDENCE_FIELDS - {
    "peaks", "fragment_formula_candidates", "formula_loss_candidates", "precursor_losses", "precursor_products",
}
_REVIEW_SOURCES = {
    "peaks": ("peaks", "peak_id"),
    "fragments": ("fragment_formula_candidates", "candidate_id"),
    "observations": ("precursor_losses", "observation_id"),
    "rules": ("rules", "evidence_id"),
}
_SHORT_TABLE_FIELDS = (
    "strict_relations", "fragments", "observations", "paths", "peaks", "raw_diagnostic_evidence",
    "strong_peak_coverage", "diagnostic_rule_catalog", "complementary_ions", "rules", "fact_context", "library_retrieval",
    "program_rule_execution", "candidate_evidence_matrix",
)
_SHORT_CANDIDATE_TABLES = ("formula_candidates", "scaffold_candidates", "incompatible_pairs",
                           "pending_formula_branches")
_DIAGNOSTIC_GROUPS = ("diagnostic_hits", "contrasting_channels")
_SHARED_DIAGNOSTIC_FIELDS = (*_DIAGNOSTIC_GROUPS, "missing_peak_applicability")
_DIAGNOSTIC_PEAK_FIELDS = {"obs_mz": "mz", "obs_int": "relative_intensity_pct"}
_PEAK_REFERENCE = "peak_reference"
_LOSS_PAIR = "loss_pair"
_LOSS_PAIR_FIELDS = ("loss_formula", "exact_mass")

TABLE_INSTRUCTIONS = (
    '上下文中仅含 "$table" 的对象表示原位置的对象列表。columns 是按原顺序排列的完整字段名。'
    'shared（若有）中的字段对每行取同一值。按 columns 顺序跳过 shared 的字段，用每个 rows 数组为其余字段逐列取值。'
    'rows 保留原行顺序和重复行。普通数组和对象按原值读取。'
    '仅含 "$literal" 的包装表示其值的最外层是原始对象，该对象的各字段值仍按前述格式读取。'
    '原字段值和证据 ID 均保持原样，引用仍使用完整 ID。'
)
REVIEW_INSTRUCTIONS = (
    '若有 "$scaffold_review"，其 context 就是完整分析输入。shared_records 按记录名声明原有列。'
    'scaffold_required_records 中相应记录的缺列按 id_field 在同一 context 的 source 表查对应行取值。'
    '已有列以本行原值为准，显式 null 也是原值。strict_relation_assignments 开启时，'
    'scaffold_required_records.strict_relations 的 assignment_peak_id 对应 assignment_fields.peak_id，'
    '将本行 to_fragment_id、candidate_id、observation_id 依次填入 fragment_candidate_id、loss_candidate_id、loss_observation_id，'
    'explanation_basis 取 composition_relation，region 取 unknown。按这些原始 ID 填写峰归属。'
)
_REVIEW_COVERAGE_INSTRUCTIONS = (
    '复核包的 coverage_shared_fields 指示 strong_peak_coverage 中可从同组原表复原的列。'
    '同分子式、前体、目标峰的 strict_relations 提供 strict_loss_ids；'
    '同分子式和峰的严格 fragments 提供 strict_fragment_ids。各列保留原有顺序。'
)
_SHORT_COVERAGE_INSTRUCTIONS = (
    'coverage_shared_fields 中 strict_loss_ids 查相同分子式、前体和目标峰的 strict_relations，'
    'strict_fragment_ids 查相同分子式和峰的严格 fragments。只用这些匹配记录填写归属。'
)
SHORT_TABLE_INSTRUCTIONS = (
    'scaffold_short_tables 描述按原 ID 可直接读取的共用证据。strict_relation_assignments 开启时，'
    'strict_relations 的 assignment_peak_id 对应 assignment_fields.peak_id；复制本行的 to_fragment_id、candidate_id、observation_id '
    '分别作为 fragment_candidate_id、loss_candidate_id、loss_observation_id。explanation_basis 取 composition_relation，region 取 unknown。'
    + _SHORT_COVERAGE_INSTRUCTIONS
)
_LOSS_PAIR_INSTRUCTIONS = (
    "strict_relations 的 loss_pair 指向 loss_formula_mass_pairs.rows 的行号，从 0 开始；"
    "两列依次是原差量式与理论质量。"
)
_SOURCE_FRAGMENT_INSTRUCTIONS = (
    "省略的 from_fragment_id 由同 observation_id 的 from_peak_id 查与目标碎片同分子式的唯一 fragments 行；"
    "from_peak_id 为 null 时得到 null。"
)
_REVIEW_DIAGNOSTIC_INSTRUCTIONS = (
    "scaffold_required_records.raw_diagnostic_evidence 中被 diagnostic_group_refs 标明的字段，"
    "按本行数字读取对应表的完整记录，行号从 0 开始。"
)
_BLOCK_INSTRUCTIONS = (
    '"$table" 含 blocks 时，将各块（列表或表格）按顺序拼成一个列表。行号连续，shared 只在本块内有效。'
)
_RELATIONSHIP_INSTRUCTIONS = (
    "fragment_relationships.formula_loss_candidates 也按 strict_relation_assignments 规则复制本行峰归属。"
)
_SHORT_REFERENCE_INSTRUCTIONS = {
    "assignment_peak_from_observation": (
        "assignment_peak_from_observation 启用时，归属的峰号从同 observation_id 的 observations.to_peak_id 读取。"
    ),
    "diagnostic_peak_references": (
        "诊断组的 peak_reference 所列字段由同 peak_id 的 peaks 读取，obs_mz 对应 mz，obs_int 对应 relative_intensity_pct。"
    ),
    "strict_reference_columns": (
        "strict_relations 省略的 formula_candidate_id 由 to_fragment_id 对应的 fragments 行读取；"
        "source_kind 由 from_fragment_id 是否为 null 取 precursor 或 fragment；"
        "library_match_status 取相同 observation_id 的 observations.match_status。"
        "只还原 strict_reference_columns 所列字段。"
    ),
    "path_reference_columns": (
        "路径省略的 peak_ids 由 loss_ids 所列观测按顺序还原：首条的 from_peak_id，接各条的 to_peak_id。"
    ),
    "diagnostic_group_refs": (
        "raw_diagnostic_evidence 中 diagnostic_group_refs 所列的字段为对应表的行号，从 0 开始。"
        "按字段名从 diagnostic_group_refs 读取完整记录；本行分支和亚型不变。"
    ),
    "diagnostic_sources": (
        "raw_diagnostic_evidence 的诊断、跨类和缺峰适用性字段按同名表在diagnostic_sources中从0取行。"
        "缺峰适用性的rows指missing表。行号只连接原始记录，继承对应分支与亚型。"
    ),
    "contrast_columns": "跨类通道的hit_index从diagnostic_hits表按行号补齐contrast_columns列。",
    "source_peak_columns": "诊断来源表的source_peak_columns列按峰号从peaks读取，obs_mz取mz，obs_int取relative_intensity_pct。",
    "loss_formula_mass_pairs": _LOSS_PAIR_INSTRUCTIONS,
    "coverage_complement": "not_computed_peak_ids 的 except_computed 表示所列闭区间内排除 computed_peak_ids 的全部峰。",
    "conflict_links": "incompatible_pairs.links 每行按零基序号依次取 branches、cores、element_excess，shared 适用于全部冲突组合。",
    "row_blocks": _BLOCK_INSTRUCTIONS,
}


def scaffold_short_reference_instructions(packet):
    recipe = packet.get(_SHORT_TABLES, {})
    return "".join("\n" + _short_reference_text(key, recipe[key])
                   for key in _SHORT_REFERENCE_INSTRUCTIONS if recipe.get(key)
                   and not (key == "assignment_peak_from_observation" and recipe.get("grouped_relations")))


def scaffold_short_decoder(packet):
    intro = SHORT_TABLE_INSTRUCTIONS
    if packet.get(_SHORT_TABLES, {}).get("grouped_relations"):
        intro = (GROUP_INSTRUCTIONS + "组成归属取 explanation_basis=composition_relation、region=unknown。"
                 + _SHORT_COVERAGE_INSTRUCTIONS)
    return ("\n" + intro + "\n" + TABLE_INSTRUCTIONS + scaffold_short_reference_instructions(packet)
            + scaffold_path_reference_instructions(packet, review=False))


def scaffold_path_reference_instructions(packet, *, review):
    recipe = packet.get(_REVIEW if review else _SHORT_TABLES, {})
    text = ""
    if recipe.get("path_step_references"):
        text += "\n" + PATH_STEP_INSTRUCTIONS
        if review:
            text += REVIEW_PATH_STEP_INSTRUCTIONS
    if recipe.get("branch_topology_delta"):
        text += "\n" + BRANCH_TOPOLOGY_INSTRUCTIONS
    return text


def _short_reference_text(key, descriptor):
    message = _SHORT_REFERENCE_INSTRUCTIONS[key]
    if key == "strict_reference_columns" and "from_fragment_id" in descriptor:
        message += _SOURCE_FRAGMENT_INSTRUCTIONS
    return message


def _json_text(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _byte_size(value):
    return len(_json_text(value).encode("utf-8"))


def _pack_rows(rows, *, optional_last=None):
    if len(rows) < 2 or not all(isinstance(row, dict) for row in rows):
        return rows
    columns = list(max(rows, key=len)) if optional_last is not None else list(rows[0])
    sparse = (optional_last is not None and columns[-1:] == [optional_last]
              and any(optional_last not in row for row in rows))
    required = columns[:-1] if sparse else columns
    if not required or any(list(row) not in (required, columns) for row in rows):
        return rows
    if len(columns) == 1 and columns[0] in _RESERVED:
        return rows

    # Compare the JSON representation because Python equates true, 1 and 1.0.
    shared = {}
    for column in required:
        first = _json_text(rows[0][column])
        if all(_json_text(row[column]) == first for row in rows[1:]):
            shared[column] = rows[0][column]

    header = dict(columns=columns)
    if sparse:
        header.update(optional_last=optional_last,
                      optional_last_note="行末缺列表示原记录没有该字段。显式 null 按原值读取。")
    choices = [rows, {_TABLE: dict(header, rows=[list(row.values()) for row in rows])}]
    if shared:
        varying = [column for column in columns if column not in shared]
        choices.append({_TABLE: dict(header, shared=shared,
                                     rows=[[row[column] for column in varying if column in row] for row in rows])})
    return min(choices, key=_byte_size)


def _pack(value, *, tabulate=True, explicit_fields=_EXPLICIT_EVIDENCE_FIELDS, optional_last=None):
    if isinstance(value, dict):
        # Keep names alongside evidence IDs, conditions and measurements used
        # directly in peak assignments and diagnostic rule comparisons.
        fields = {key: _pack(item, tabulate=tabulate and key not in explicit_fields, explicit_fields=explicit_fields)
                  for key, item in value.items()}
        if len(fields) == 1 and next(iter(fields)) in _RESERVED:
            return {_LITERAL: fields}
        return fields
    if isinstance(value, list):
        rows = [_pack(item, tabulate=tabulate, explicit_fields=explicit_fields) for item in value]
        return _pack_rows(rows, optional_last=optional_last) if tabulate else rows
    return value


def pack_legacy_context(payload: dict, *, dense=False) -> dict:
    """The last lossless budget fallback also tabulates full-review assignment columns."""
    return _pack(payload, explicit_fields=_REVIEW_EXPLICIT_FIELDS if dense else _EXPLICIT_EVIDENCE_FIELDS)


_ASSIGNMENT_COLUMNS = {
    "peak_id": "assignment_peak_id", "fragment_candidate_id": "to_fragment_id",
    "loss_candidate_id": "candidate_id", "loss_observation_id": "observation_id",
}
_ASSIGNMENT_RECIPE = {
    "按本行同名来源列复制": _ASSIGNMENT_COLUMNS,
    "固定值": {"explanation_basis": "composition_relation", "region": "unknown"},
}


def pack_modification_context(payload: dict) -> dict:
    """Tabulate peaks, fragments and observations, keeping S4 assignment IDs explicit."""
    explicit = _EXPLICIT_EVIDENCE_FIELDS - {"peaks", "fragment_formula_candidates", "precursor_losses"}
    # Keep the full task and each parent with its options together on multi-branch requests.
    packed = _pack(payload, explicit_fields=explicit | {
        "scaffolds", "modifications", "missing_branch_tasks", "repair_task", "peak_assignments",
    })
    # Each assignment repeats three long IDs already present in the same
    # relation. Only use the recipe when it reproduces every original field.
    rel = packed.get("fragment_relationships")
    rows = rel.get("formula_loss_candidates") if isinstance(rel, dict) else None
    if isinstance(rows, list) and len(rows) > 1 and all(isinstance(row, dict) and
            {"to_fragment_id", "candidate_id", "observation_id"} <= row.keys() for row in rows):
        projected, shared = _share_strict_assignments(rows)
        if shared:
            table = _pack_rows(projected)
            if isinstance(table, dict):
                table[_TABLE]["assignment_fields"] = _ASSIGNMENT_RECIPE
                if _byte_size(table) < _byte_size(rows):
                    rel["formula_loss_candidates"] = table
    return packed


def pack_delivery_context(payload: dict) -> dict:
    """Keep S5 plans and S6 reporting targets readable, including their IDs."""
    keep = {"rules", "structure_assembly_plans", "assembly_repair_task", "assembly_task_scope",
            "report_targets", "allowed_assessment_targets", "program_verdict", "program_facts"}
    # Preserve named parents; tabulate repeated observations inside each parent.
    parents = {"scaffolds", "modifications", "structures", "peak_analysis", "candidate_score_inputs",
               "structure_assembly_plans"}
    return {key: ([_pack(row, explicit_fields=keep) for row in value]
                  if key in parents and isinstance(value, list)
                  else _pack(value, tabulate=key not in keep, explicit_fields=keep))
            for key, value in payload.items()}


def _rows_by_id(rows, id_field):
    index = {row[id_field]: row for row in rows if isinstance(row, dict) and id_field in row}
    return index if len(index) == len(rows) else {}


def _share_rows(rows, source_rows, source, id_field):
    if not rows:
        return rows, None
    columns = list(rows[0])
    if id_field not in columns or any(list(row) != columns for row in rows):
        return rows, None
    index = _rows_by_id(source_rows, id_field)
    projected = []
    for row in rows:
        original = index.get(row[id_field], {})
        projected.append({key: value for key, value in row.items()
                          if key == id_field or key not in original or _json_text(value) != _json_text(original[key])})
    descriptor = dict(source=source, id_field=id_field, columns=columns)
    if _byte_size(_pack(projected, explicit_fields=_REVIEW_EXPLICIT_FIELDS)) + _byte_size(descriptor) >= _byte_size(
            _pack(rows, explicit_fields=_REVIEW_EXPLICIT_FIELDS)):
        return rows, None
    return projected, descriptor


def _assignment_fields(row, peak_id):
    return dict(peak_id=peak_id, fragment_candidate_id=row["to_fragment_id"], loss_candidate_id=row["candidate_id"],
                loss_observation_id=row["observation_id"], explanation_basis="composition_relation", region="unknown")


def _share_strict_assignments(rows):
    if not rows:
        return rows, False
    projected = []
    for row in rows:
        assignment = row.get("assignment_fields")
        if (not isinstance(assignment, dict) or "peak_id" not in assignment or "assignment_peak_id" in row
                or next(reversed(row)) != "assignment_fields"
                or _json_text(assignment) != _json_text(_assignment_fields(row, assignment["peak_id"]))):
            return rows, False
        projected.append(dict({key: value for key, value in row.items() if key != "assignment_fields"},
                              assignment_peak_id=assignment["peak_id"]))
    return projected, True


def _restore_strict_assignments(rows):
    for row in rows:
        peak = row.pop("assignment_peak_id")
        row["assignment_fields"] = _assignment_fields(row, peak)


def _coverage_refs(packet):
    losses, fragments = defaultdict(list), defaultdict(list)
    relation_defaults = packet.get("strict_relation_defaults", {})
    for row in packet.get("strict_relations", ()):
        branch = row["formula_candidate_id"], row.get("precursor_hypothesis_id", relation_defaults.get("precursor_hypothesis_id"))
        losses[(*branch, row["assignment_fields"]["peak_id"])].append(row["candidate_id"])
    for row in packet.get("fragments", ()):
        if row.get("mass_match_tier") == "strict":
            fragments[(row["formula_candidate_id"], row["peak_id"])].append(row["candidate_id"])
    return losses, fragments


def _expected_coverage(branch, peak, refs):
    losses, fragments = refs
    return dict(strict_loss_ids=losses[(*branch, peak)], strict_fragment_ids=fragments[(branch[0], peak)])


def _share_short_coverage(packet):
    coverage = packet.get("strong_peak_coverage", ())
    rows = [row for group in coverage for row in group["peaks"]]
    if not rows or any(list(row) != list(rows[0]) for row in rows):
        return coverage, {}
    refs = _coverage_refs(packet)
    shared = {"strict_loss_ids", "strict_fragment_ids"}
    for group in coverage:
        branch = group["formula_candidate_id"], group["precursor_hypothesis_id"]
        for row in group["peaks"]:
            expected = _expected_coverage(branch, row["peak_id"], refs)
            shared = {key for key in shared if key in row and row[key] == expected[key]}
    if not shared:
        return coverage, {}
    projected = [dict(group, peaks=[{key: value for key, value in row.items() if key not in shared}
                                       for row in group["peaks"]]) for group in coverage]
    return projected, dict(coverage_columns=list(rows[0]), coverage_shared_fields=sorted(shared))


def _restore_shared_coverage(packet, recipe):
    columns = recipe.get("coverage_columns")
    if not columns:
        return
    refs = _coverage_refs(packet)
    for group in packet["strong_peak_coverage"]:
        branch = group["formula_candidate_id"], group["precursor_hypothesis_id"]
        restored = []
        for row in group["peaks"]:
            expected = _expected_coverage(branch, row["peak_id"], refs)
            restored.append({column: row[column] if column in row else expected[column] for column in columns})
        group["peaks"] = restored


def _share_assignment_peaks(rows, context):
    """Reuse the existing observation only for an unambiguous peak assignment."""
    observations = _rows_by_id(context.get("observations", ()), "observation_id")
    fragments = _rows_by_id(context.get("fragments", ()), "candidate_id")
    for row in rows:
        peak = row["assignment_peak_id"]
        if (not peak or peak != observations.get(row["observation_id"], {}).get("to_peak_id")
                or peak != fragments.get(row["to_fragment_id"], {}).get("peak_id")):
            return rows
    return [{key: value for key, value in row.items() if key != "assignment_peak_id"} for row in rows]


def _diagnostic_peak_values(peak, fields):
    return {field: float(peak[_DIAGNOSTIC_PEAK_FIELDS[field]]) for field in fields}


def _share_diagnostic_group(group, peaks):
    """Replace exactly recoverable diagnostic values, preserving column order."""
    rows = group["rows"]
    if not rows or "peak_id" not in rows[0]:
        return group
    columns = list(rows[0])
    if any(list(row) != columns or row["peak_id"] not in peaks for row in rows):
        return group
    fields = [field for field in columns if field in _DIAGNOSTIC_PEAK_FIELDS]
    for row in rows:
        try:
            values = _diagnostic_peak_values(peaks[row["peak_id"]], fields)
        except (KeyError, TypeError, ValueError, OverflowError):
            return group
        fields = [field for field in fields if _json_text(values[field]) == _json_text(row[field])]
    if not fields:
        return group
    projected = [{key: value for key, value in row.items() if key not in fields} for row in rows]
    candidate = dict(group, rows=projected, peak_reference={field: columns.index(field) for field in fields})
    if _byte_size(_pack(candidate, explicit_fields=frozenset())) < _byte_size(_pack(group, explicit_fields=frozenset())):
        return candidate
    return group


def _share_diagnostic_peaks(comparisons, context):
    peaks = _rows_by_id(context.get("peaks", ()), "peak_id")
    if not peaks or any(_PEAK_REFERENCE in row[field] for row in comparisons for field in _DIAGNOSTIC_GROUPS
                        if isinstance(row.get(field), dict)):
        return comparisons
    return [dict(row, **{field: _share_diagnostic_group(row[field], peaks)
                        for field in _DIAGNOSTIC_GROUPS if isinstance(row.get(field), dict) and "rows" in row[field]})
            for row in comparisons]


def _reference_columns(rows, implied):
    """Select fields that can be recovered exactly in every row of a table."""
    if not rows:
        return rows, {}
    columns = list(rows[0])
    if any(list(row) != columns for row in rows):
        return rows, {}
    inferred = [implied(row) for row in rows]
    shared = {field: i for i, field in enumerate(columns)
              if all(field in source and _json_text(row[field]) == _json_text(source[field])
                     for row, source in zip(rows, inferred))}
    return [{key: value for key, value in row.items() if key not in shared} for row in rows], shared


def _restore_reference_columns(row, implied, positions):
    columns = list(row)
    for field, position in sorted(positions.items(), key=lambda item: item[1]):
        columns.insert(position, field)
    return {key: row[key] if key in row else implied[key] for key in columns}


def _unique_fragments_at_peak(fragments):
    by_peak, ambiguous = {}, set()
    for row in fragments.values():
        if "formula_candidate_id" not in row or "peak_id" not in row:
            continue
        at = row["formula_candidate_id"], row["peak_id"]
        if at in by_peak:
            ambiguous.add(at)
        by_peak[at] = row["candidate_id"]
    return {key: value for key, value in by_peak.items() if key not in ambiguous}


def _strict_reference_values(row, fragments, observations, fragments_at_peak=None):
    fragment = fragments.get(row.get("to_fragment_id"), {})
    observation = observations.get(row.get("observation_id"), {})
    values = {}
    if "formula_candidate_id" in fragment:
        values["formula_candidate_id"] = fragment["formula_candidate_id"]
        if fragments_at_peak is not None and "from_peak_id" in observation:
            formula = fragment["formula_candidate_id"]
            source_peak = observation["from_peak_id"]
            if row.get("formula_candidate_id", formula) == formula:
                if source_peak is None:
                    values["from_fragment_id"] = None
                elif (formula, source_peak) in fragments_at_peak:
                    values["from_fragment_id"] = fragments_at_peak[(formula, source_peak)]
    source = row if "from_fragment_id" in row else values
    if "from_fragment_id" in source:
        values["source_kind"] = "precursor" if source["from_fragment_id"] is None else "fragment"
    if "match_status" in observation:
        values["library_match_status"] = observation["match_status"]
    return values


def _path_reference_values(row, observations):
    chain = [observations.get(key, {}) for key in row.get("loss_ids", ())]
    if not chain or any("from_peak_id" not in edge or "to_peak_id" not in edge for edge in chain):
        return {}
    if any(one["to_peak_id"] != two["from_peak_id"] for one, two in zip(chain, chain[1:])):
        return {}
    return dict(peak_ids=[chain[0]["from_peak_id"], *(edge["to_peak_id"] for edge in chain)])


def _share_diagnostic_groups(rows, *, allow_lists=False):
    """Share whole diagnostic blocks and keep their candidate-specific bindings."""
    groups = {}
    projected = [dict(row) for row in rows]
    types = (dict, list) if allow_lists else (dict,)
    for field in _SHARED_DIAGNOSTIC_FIELDS:
        if not rows or any(not isinstance(row.get(field), types) for row in rows):
            continue
        index, catalog, references = {}, [], []
        for row in rows:
            value = row[field]
            signature = _json_text(value)
            if signature not in index:
                index[signature] = len(catalog)
                catalog.append(value)
            references.append(index[signature])
        if len(catalog) == len(rows):
            continue
        for row, reference in zip(projected, references):
            row[field] = reference
        groups[field] = _pack(catalog, explicit_fields=frozenset())
    return projected, groups


def _restore_diagnostic_groups(rows, groups):
    tables = {field: _unpack(catalog) for field, catalog in groups.items()}
    for row in rows:
        for field, table in tables.items():
            # Expanding per-row peak references must not mutate a shared group.
            row[field] = deepcopy(table[row[field]])


def _share_loss_pairs(rows):
    if not rows:
        return rows, {}
    columns = list(rows[0])
    if any(list(row) != columns or _LOSS_PAIR in row
           or any(not isinstance(row.get(field), str) for field in _LOSS_PAIR_FIELDS) for row in rows):
        return rows, {}
    index, catalog, projected = {}, [], []
    for row in rows:
        pair = tuple(row[field] for field in _LOSS_PAIR_FIELDS)
        if pair not in index:
            index[pair] = len(catalog)
            catalog.append(list(pair))
        projected.append(dict({key: value for key, value in row.items() if key not in _LOSS_PAIR_FIELDS},
                              loss_pair=index[pair]))
    if len(catalog) == len(rows):
        return rows, {}
    return projected, dict(columns={field: columns.index(field) for field in _LOSS_PAIR_FIELDS}, rows=catalog)


def _restore_loss_pairs(rows, recipe):
    restored = []
    for row in rows:
        values = dict(zip(_LOSS_PAIR_FIELDS, recipe["rows"][row[_LOSS_PAIR]]))
        remaining = {key: value for key, value in row.items() if key != _LOSS_PAIR}
        restored.append(_restore_reference_columns(remaining, values, recipe["columns"]))
    return restored


def _prefer_short_reference(context, recipe, field, rows, key, descriptor):
    if not descriptor:
        return
    candidate = _pack(rows, explicit_fields=frozenset())
    cost = _byte_size({key: descriptor}) + len(_short_reference_text(key, descriptor).encode("utf-8"))
    if _byte_size(candidate) + cost < _byte_size(context[field]):
        context[field] = candidate
        recipe[key] = descriptor


def _share_short_cross_references(context, recipe, payload, *, normalize_evidence):
    observations = _rows_by_id(payload.get("observations", ()), "observation_id")
    fragments = _rows_by_id(payload.get("fragments", ()), "candidate_id")
    fragments_at_peak = _unique_fragments_at_peak(fragments) if normalize_evidence else None
    strict_rows = _unpack(context["strict_relations"])
    rows, positions = _reference_columns(
        strict_rows, lambda row: _strict_reference_values(row, fragments, observations, fragments_at_peak))
    _prefer_short_reference(context, recipe, "strict_relations", rows, "strict_reference_columns", positions)
    if normalize_evidence:
        rows, pairs = _share_loss_pairs(_unpack(context["strict_relations"]))
        _prefer_short_reference(context, recipe, "strict_relations", rows, "loss_formula_mass_pairs", pairs)
    if "paths" in context:
        rows, positions = _reference_columns(payload["paths"], lambda row: _path_reference_values(row, observations))
        _prefer_short_reference(context, recipe, "paths", rows, "path_reference_columns", positions)
    if "raw_diagnostic_evidence" in context:
        rows, groups = _share_diagnostic_groups(_unpack(context["raw_diagnostic_evidence"]))
        _prefer_short_reference(context, recipe, "raw_diagnostic_evidence", rows, "diagnostic_group_refs", groups)
    tables = {}
    for field in _SHORT_CANDIDATE_TABLES:
        if field in context:
            packed = _pack(context[field], explicit_fields=frozenset())
            if _byte_size(packed) < _byte_size(context[field]):
                tables[field] = packed
    if sum(_byte_size(context[key]) - _byte_size(value) for key, value in tables.items()) > _byte_size(
            {"candidate_tables": list(tables)}):
        context.update(tables)
        recipe["candidate_tables"] = list(tables)


def scaffold_review_reference_instructions(packet):
    review = packet[_REVIEW]
    instructions = {"coverage_shared_fields": _REVIEW_COVERAGE_INSTRUCTIONS,
                    "loss_formula_mass_pairs": _LOSS_PAIR_INSTRUCTIONS,
                    "diagnostic_group_refs": _REVIEW_DIAGNOSTIC_INSTRUCTIONS,
                    "relationship_assignments": _RELATIONSHIP_INSTRUCTIONS,
                    "row_blocks": _BLOCK_INSTRUCTIONS}
    return "".join("\n" + text for field, text in instructions.items() if review.get(field))


def pack_scaffold_review_context(payload: dict) -> dict:
    """Keep the extended fallback payload complete while sharing repeated evidence."""
    required = dict(payload["scaffold_required_records"])
    coverage_recipe = {}
    if "strong_peak_coverage" in required:
        original_coverage = required["strong_peak_coverage"]
        try:
            coverage, recipe = _share_short_coverage(required)
        except (KeyError, TypeError):
            recipe = {}
        if recipe:
            packed_coverage = _pack(coverage, explicit_fields=_REVIEW_EXPLICIT_FIELDS)
            packed_original = _pack(original_coverage, explicit_fields=_REVIEW_EXPLICIT_FIELDS)
            overhead = _byte_size(recipe) + len(_REVIEW_COVERAGE_INSTRUCTIONS.encode("utf-8")) + 1
            if _byte_size(packed_coverage) + overhead < _byte_size(packed_original):
                required["strong_peak_coverage"] = coverage
                coverage_recipe = recipe
    descriptors = {}
    for name, (source, id_field) in _REVIEW_SOURCES.items():
        if name in required and source in payload:
            rows, descriptor = _share_rows(required[name], payload[source], source, id_field)
            if descriptor is not None:
                required[name] = rows
                descriptors[name] = descriptor
    assignment_table = False
    normalization = {}
    if "strict_relations" in required:
        required["strict_relations"], assignment_table = _share_strict_assignments(required["strict_relations"])
        rows, pairs = _share_loss_pairs(required["strict_relations"])
        if pairs and _review_reference_saves(required["strict_relations"], rows,
                                             "loss_formula_mass_pairs", pairs, _LOSS_PAIR_INSTRUCTIONS):
            required["strict_relations"] = rows
            normalization["loss_formula_mass_pairs"] = pairs
    if "raw_diagnostic_evidence" in required:
        rows, groups = _share_diagnostic_groups(required["raw_diagnostic_evidence"], allow_lists=True)
        if groups and _review_reference_saves(required["raw_diagnostic_evidence"], rows,
                                              "diagnostic_group_refs", groups, _REVIEW_DIAGNOSTIC_INSTRUCTIONS):
            required["raw_diagnostic_evidence"] = rows
            normalization["diagnostic_group_refs"] = groups
    context = dict(payload, scaffold_required_records=required)
    return {_REVIEW: dict(context=_pack(context, explicit_fields=_REVIEW_EXPLICIT_FIELDS),
                          shared_records=descriptors, strict_relation_assignments=assignment_table,
                          **coverage_recipe, **normalization)}


def _review_reference_saves(original, projected, key, descriptor, instructions):
    overhead = _byte_size({key: descriptor}) + len(instructions.encode("utf-8")) + 1
    return _byte_size(_pack(projected, explicit_fields=_REVIEW_EXPLICIT_FIELDS)) + overhead < _byte_size(
        _pack(original, explicit_fields=_REVIEW_EXPLICIT_FIELDS))


def _matrix_sources(rows):
    """Pool individual source rows, including partial overlaps between rivals."""
    tables = {field: [] for field in (*_SHARED_DIAGNOSTIC_FIELDS, "missing")}
    indices = {field: {} for field in tables}

    def index(field, item):
        key = _json_text(item)
        if key not in indices[field]:
            indices[field][key] = len(tables[field])
            tables[field].append(item)
        return indices[field][key]

    bindings = []
    for row in rows:
        compact = dict(row)
        for field in _DIAGNOSTIC_GROUPS:
            compact[field] = [index(field, hit) for hit in row[field]]
        missing = row["missing_peak_applicability"]
        compact["missing_peak_applicability"] = index("missing_peak_applicability",
            dict(missing, rows=[index("missing", hit) for hit in missing["rows"]]))
        bindings.append(compact)
    return _pack(bindings, explicit_fields=frozenset()), _pack(tables, explicit_fields=frozenset())


def _restore_matrix_sources(rows, tables):
    from .scaffold_evidence_plan import _comparison_packet

    tables = _unpack(tables)
    for row in rows:
        for field in _DIAGNOSTIC_GROUPS:
            row[field] = [tables[field][i] for i in row[field]]
        missing = tables["missing_peak_applicability"][row["missing_peak_applicability"]]
        row["missing_peak_applicability"] = dict(missing, rows=[tables["missing"][i] for i in missing["rows"]])
    return _comparison_packet(rows)


def _share_contrast_hits(tables, recipe):
    """A contrast and its own-class hit may describe exactly the same measurement."""
    fields = ("channel", "compound", "peak_id", "table_mz")
    hits = _unpack(tables["diagnostic_hits"])
    contrasts = _unpack(tables["contrasting_channels"])
    if not contrasts or any(not set(fields) <= r.keys() or "hit_index" in r for r in hits + contrasts):
        return

    def key(row):
        return tuple(row[k] for k in fields)

    indices = {key(row): i for i, row in enumerate(hits)}
    if any(key(r) not in indices for r in contrasts):
        return
    projected, positions = _reference_columns(contrasts, lambda r: hits[indices[key(r)]])
    if not positions:
        return
    for row, original in zip(projected, contrasts):
        row["hit_index"] = indices[key(original)]
    table = _pack(projected, explicit_fields=frozenset())
    cost = _byte_size([table, positions]) + len(_SHORT_REFERENCE_INSTRUCTIONS["contrast_columns"].encode())
    if cost < _byte_size(tables["contrasting_channels"]):
        tables["contrasting_channels"] = table
        recipe["contrast_columns"] = positions


def _share_source_peaks(tables, recipe, peaks):
    """Reuse measured values once across the pooled candidate references."""
    index = _rows_by_id(peaks, "peak_id")
    proposed, positions = {}, {}
    for field in _DIAGNOSTIC_GROUPS:
        group = _share_diagnostic_group(dict(rows=_unpack(tables[field])), index)
        if _PEAK_REFERENCE in group:
            proposed[field] = _pack(group["rows"], explicit_fields=frozenset())
            positions[field] = group[_PEAK_REFERENCE]
    saved = sum(_byte_size(tables[k]) - _byte_size(v) for k, v in proposed.items())
    if saved > _byte_size(positions) + len(_SHORT_REFERENCE_INSTRUCTIONS["source_peak_columns"].encode()):
        tables.update(proposed)
        recipe["source_peak_columns"] = positions


def pack_scaffold_short_context(payload: dict, *, reference_evidence=True, normalize_evidence=True,
                                matrix_sources=None) -> dict:
    """Keep candidate names visible and share repeated data within the short packet."""
    if _SHORT_TABLES in payload:
        return payload
    context = dict(payload)
    coverage, coverage_recipe = _share_short_coverage(payload)
    if coverage_recipe:
        context["strong_peak_coverage"] = coverage
    context["strict_relations"], assignments = _share_strict_assignments(payload["strict_relations"])
    recipe = dict(strict_relation_assignments=assignments, **coverage_recipe)
    projections = {}
    if reference_evidence:
        if assignments:
            projections["strict_relations"] = ("assignment_peak_from_observation",
                                               _share_assignment_peaks(context["strict_relations"], payload))
        if "raw_diagnostic_evidence" in payload:
            field = "raw_diagnostic_evidence"
            projections[field] = ("diagnostic_peak_references", _share_diagnostic_peaks(payload[field], payload))
    for field in _SHORT_TABLE_FIELDS:
        if field in context:
            optional_last = "library_match_formulas" if field == "observations" else None
            context[field] = _pack(context[field], explicit_fields=frozenset(), optional_last=optional_last)
    for field, (flag, rows) in projections.items():
        projected = _pack(rows, explicit_fields=frozenset())
        extra_bytes = (_byte_size({flag: True}) + len(_SHORT_REFERENCE_INSTRUCTIONS[flag].encode("utf-8")))
        if _byte_size(projected) + extra_bytes < _byte_size(context[field]):
            context[field] = projected
            recipe[flag] = True
    if reference_evidence:
        _share_short_cross_references(context, recipe, payload, normalize_evidence=normalize_evidence)
        if matrix_sources and payload.get("candidate_evidence_matrix"):
            bindings, tables = _matrix_sources(matrix_sources)
            cost = _byte_size([bindings, tables]) + len(_SHORT_REFERENCE_INSTRUCTIONS["diagnostic_sources"].encode())
            prior = _byte_size([context["raw_diagnostic_evidence"], recipe.get("diagnostic_group_refs")])
            if cost < prior and _json_text(_restore_matrix_sources(_unpack(bindings), tables)) == _json_text(
                    payload["raw_diagnostic_evidence"]):
                context["raw_diagnostic_evidence"] = bindings
                recipe.pop("diagnostic_group_refs", None)
                recipe.pop("diagnostic_peak_references", None)
                recipe["diagnostic_sources"] = tables
                _share_contrast_hits(tables, recipe)
                _share_source_peaks(tables, recipe, payload["peaks"])
    context[_SHORT_TABLES] = recipe
    return context


def extend_scaffold_context(encoded, payload, *, review):
    """Add only KG fields to a fresh copy of this request's verified layout."""
    packet = json.loads(encoded)
    context = packet[_REVIEW]["context"] if review else packet
    signal_checks = payload.get("program_rule_execution", {}).get("source_signal_checks")
    references = payload["kg_references"]
    if review:
        # Review and legacy layouts compete on byte size. Reuse the winning review
        # only when both would grow by exactly the same amount.
        def shared_encoding(value):
            packed = _pack(value, explicit_fields=_REVIEW_EXPLICIT_FIELDS)
            if _byte_size(packed) != _byte_size(_pack(value)):
                raise ValueError("KG additions may change the preferred review layout")
            return packed

        if signal_checks:
            context["program_rule_execution"]["source_signal_checks"] = shared_encoding(signal_checks)
        context["kg_references"] = shared_encoding(references)
    else:
        # The recipe follows the original fields. Keep that exact wire order.
        recipe = context.pop(_SHORT_TABLES)
        if signal_checks:
            context["program_rule_execution"]["source_signal_checks"] = _pack(signal_checks, explicit_fields=frozenset())
        context["kg_references"] = references
        context[_SHORT_TABLES] = recipe
    return packet


def _block_table(original, *, partition=None, optional_last=None):
    """Use local shared columns when a single table is ragged or spans several branches."""
    rows = _unpack(original)
    if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
        return original
    def block_key(row):
        # A sparse library-match column must not split a long run of observations
        # on the same precursor every time a library formula is present.
        columns = tuple(k for k in row if k != optional_last)
        return columns, row.get(partition)

    runs = groupby(rows, block_key)
    blocks = [_pack(list(items), explicit_fields=frozenset(), optional_last=optional_last) for _, items in runs]
    if len(blocks) < 2:
        return original
    result = {_TABLE: dict(blocks=blocks)}
    return result if _byte_size(result) < _byte_size(original) else original


def _factor_blocks(context, recipe, *, review):
    targets = []
    if review:
        # In a full review the same source, hypothesis and status often recur
        # for hundreds of adjacent rows. Keep every ID and the original order.
        required = context.get("scaffold_required_records", {})
        for name in ("observations", "strict_relations"):
            value = required.get(name)
            table = value.get(_TABLE, {}) if isinstance(value, dict) else {}
            partition = "precursor_hypothesis_id"
            if partition in table.get("columns", ()) and partition not in table.get("shared", {}):
                targets.append((required, name, partition))
    else:
        targets.extend((context, name, "formula_candidate_id") for name in recipe.get("candidate_tables", ())
                       if name in ("scaffold_candidates", "incompatible_pairs"))
        if "observations" in context and not recipe.get("grouped_relations"):
            targets.append((context, "observations", "precursor_hypothesis_id"))
        matrix = context.get("candidate_evidence_matrix")
        if isinstance(matrix, list):
            targets.extend((group, field, None) for group in matrix for field in ("differences", "pending")
                           if field in group)
    checks = context.get("program_rule_execution", {})
    if "checks" in checks:
        targets.append((checks, "checks", "formula_candidate_id"))
    groups = recipe.get("diagnostic_group_refs", {})
    targets.extend((groups, key, None) for key in groups)
    sources = recipe.get("diagnostic_sources", {})
    targets.extend((sources, key, None) for key in sources)
    for container, key, partition in targets:
        optional = "library_match_formulas" if key == "observations" else None
        selected = _block_table(container[key], partition=partition, optional_last=optional)
        if selected is not container[key]:
            container[key] = selected
            recipe["row_blocks"] = True


def _coverage_complement(computed, end):
    if not isinstance(end, str) or len(end) != 5 or end[0] != "p" or not end[1:].isdecimal():
        raise ValueError("Invalid S3 coverage range")
    included = set(computed)
    return [peak for n in range(1, int(end[1:]) + 1) if (peak := f"p{n:04d}") not in included]


def _factor_coverage(context, recipe):
    coverage = context.get("fact_context", {}).get("coverage", {})
    computed = coverage.get("computed_peak_ids")
    missing = coverage.get("not_computed_peak_ids")
    if not isinstance(computed, list) or not isinstance(missing, list) or not missing:
        return
    count = len(computed) + len(missing)
    if count > 9999:
        return
    end = f"p{count:04d}"
    if _coverage_complement(computed, end) != missing:
        return
    short = dict(except_computed=["p0001", end])
    if _byte_size(short) + len(_SHORT_REFERENCE_INSTRUCTIONS["coverage_complement"].encode()) < _byte_size(missing):
        coverage["not_computed_peak_ids"] = short
        recipe["coverage_complement"] = True


def _factor_relations(context, recipe):
    hypothesis = context.get("observation_defaults", {}).get("precursor_hypothesis_id")
    if not (recipe.get("strict_relation_assignments") and recipe.get("assignment_peak_from_observation")
            and hypothesis and hypothesis == context.get("strict_relation_defaults", {}).get("precursor_hypothesis_id")):
        return
    relations = _unpack(context["strict_relations"])
    observations = _unpack(context["observations"])
    joined = group_relations(relations, observations)
    if joined is None:
        return
    table, remaining = joined
    other = _pack(remaining, explicit_fields=frozenset(), optional_last="library_match_formulas")
    cost = _byte_size(table) + _byte_size(other) + len(GROUP_INSTRUCTIONS.encode())
    if cost < _byte_size(context["strict_relations"]) + _byte_size(context["observations"]):
        context["strict_relations"] = table
        context["observations"] = other
        recipe["grouped_relations"] = True


_BRANCH_FIELDS = ("formula_candidate_id", "precursor_hypothesis_id", "evidence_refs")
_CORE_FIELDS = ("subtype", "family_id", "core_formula")


def _factor_conflicts(context, recipe):
    """Share repeated branch and template facts without changing pair order or deleting counterevidence."""
    if "incompatible_pairs" not in recipe.get("candidate_tables", ()):
        return
    original = context["incompatible_pairs"]
    rows = _unpack(original)
    if not rows or not isinstance(rows[0], dict):
        return
    required = {*_BRANCH_FIELDS, *_CORE_FIELDS, "element_excess"}
    if not required <= rows[0].keys():
        return
    columns = list(rows[0])
    shared = {k: v for k, v in rows[0].items() if k not in required}
    if shared.get("status") != "hard_conflict":
        return
    groups = ({}, {}, {})
    links = []
    for row in rows:
        if (not isinstance(row, dict) or list(row) != columns
                or any(row[k] != v for k, v in shared.items())):
            return
        fields = ({k: row[k] for k in _BRANCH_FIELDS}, {k: row[k] for k in _CORE_FIELDS}, row["element_excess"])
        links.append([group.setdefault(_json_text(item), len(group)) for group, item in zip(groups, fields)])
    branches, cores, excess = [[json.loads(key) for key in group] for group in groups]
    proposed = dict(columns=columns, shared=shared, branches=_pack(branches), cores=_pack(cores),
                    element_excess=excess, links=links)
    if _byte_size(proposed) + len(_SHORT_REFERENCE_INSTRUCTIONS["conflict_links"].encode()) < _byte_size(original):
        context["incompatible_pairs"] = proposed
        recipe["conflict_links"] = True


def _expand_conflicts(table):
    groups = table["branches"], table["cores"], table["element_excess"]
    result = []
    for link in table["links"]:
        if len(link) != 3 or any(type(i) is not int or not 0 <= i < len(g) for i, g in zip(link, groups)):
            raise ValueError("Invalid incompatible pair reference")
        branch, core, excess = (group[i] for i, group in zip(link, groups))
        row = {**table["shared"], **branch, **core, "element_excess": excess}
        if set(table["columns"]) != row.keys() or len(table["columns"]) != len(row):
            raise ValueError("Invalid incompatible pair columns")
        result.append({key: row[key] for key in table["columns"]})
    return result


def factor_scaffold_tables(packet, *, review):
    """Transform a fresh, private wire copy. The caller checks the complete round trip and token cost."""
    if review:
        recipe = packet[_REVIEW]
        context = recipe["context"]
        relationships = context.get("fragment_relationships", {})
        field = "formula_loss_candidates"
        if recipe.get("strict_relation_assignments") and field in relationships:
            rows, shared = _share_strict_assignments(_unpack(relationships[field]))
            if shared:
                relationships[field] = _pack(rows, explicit_fields=_REVIEW_EXPLICIT_FIELDS)
                recipe["relationship_assignments"] = True
    else:
        recipe = packet[_SHORT_TABLES]
        context = packet
        _factor_relations(context, recipe)
        _factor_coverage(context, recipe)
    _factor_blocks(context, recipe, review=review)
    if not review:
        _factor_conflicts(context, recipe)
    return [key for key in ("grouped_relations", "coverage_complement", "row_blocks", "relationship_assignments",
                            "conflict_links")
            if recipe.get(key)]


def compress_scaffold_path_tables(packet, visible, *, review):
    """Change a private wire copy using only the strict rows in the selected request."""
    if review:
        recipe = packet[_REVIEW]
        paths = topology = recipe["context"].get("fragment_relationships", {})
        visible_topology = visible.get("fragment_relationships", {})
        relations = visible["scaffold_required_records"].get("strict_relations", ())
        path_defaults = strict_defaults = {}
    else:
        recipe = packet[_SHORT_TABLES]
        paths = packet
        topology = packet.get("path_context", {})
        visible_topology = visible.get("path_context", {})
        relations = visible.get("strict_relations", ())
        path_defaults = visible.get("path_defaults", {})
        strict_defaults = visible.get("strict_relation_defaults", {})
    metrics = {}
    if paths.get("paths") and relations:
        rows, descriptor, counts = reference_path_steps(
            _unpack(paths["paths"]), relations, path_defaults, strict_defaults)
        if descriptor:
            packed = _pack(rows, explicit_fields=frozenset())
            if _byte_size(packed) + _byte_size({"path_step_references": descriptor}) < _byte_size(paths["paths"]):
                paths["paths"] = packed
                recipe["path_step_references"] = descriptor
                metrics.update(counts)
    rows, count = reference_branch_topology(visible_topology, _byte_size)
    if count:
        packed = _pack(rows, explicit_fields=frozenset())
        if _byte_size(packed) + _byte_size({"branch_topology_delta": True}) < _byte_size(topology["branch_topology"]):
            topology["branch_topology"] = packed
            recipe["branch_topology_delta"] = True
            metrics["delta_fields"] = count
    return metrics


def _expand_source_columns(recipe, context, tables):
    if columns := recipe.get("source_peak_columns"):
        peaks = _rows_by_id(context["peaks"], "peak_id")
        tables = dict(tables)
        for field, positions in columns.items():
            tables[field] = [_restore_reference_columns(row,
                _diagnostic_peak_values(peaks[row["peak_id"]], positions), positions)
                for row in _unpack(tables[field])]
    if positions := recipe.get("contrast_columns"):
        hits = _unpack(tables["diagnostic_hits"])
        contrasts = _unpack(tables["contrasting_channels"])
        restored = []
        for row in contrasts:
            hit = hits[row.pop("hit_index")]
            restored.append(_restore_reference_columns(row, hit, positions))
        tables = dict(tables, contrasting_channels=restored)
    return tables


def unpack_scaffold_short_context(packet: dict) -> dict:
    if _SHORT_TABLES not in packet:
        return packet
    context = {key: value for key, value in packet.items() if key != _SHORT_TABLES}
    recipe = packet[_SHORT_TABLES]
    for field in (*_SHORT_TABLE_FIELDS, *recipe.get("candidate_tables", ())):
        if field in context:
            context[field] = _unpack(context[field])
    if recipe.get("conflict_links"):
        context["incompatible_pairs"] = _expand_conflicts(context["incompatible_pairs"])
    if recipe.get("grouped_relations"):
        context["strict_relations"], context["observations"] = expand_relations(
            context["strict_relations"], context["observations"])
    if recipe.get("coverage_complement"):
        coverage = context["fact_context"]["coverage"]
        start, end = coverage["not_computed_peak_ids"]["except_computed"]
        if start != "p0001":
            raise ValueError("Invalid S3 coverage start")
        coverage["not_computed_peak_ids"] = _coverage_complement(coverage["computed_peak_ids"], end)
    if pairs := recipe.get("loss_formula_mass_pairs"):
        context["strict_relations"] = _restore_loss_pairs(context["strict_relations"], pairs)
    if recipe.get("strict_reference_columns") or recipe.get("path_reference_columns"):
        observations = _rows_by_id(context.get("observations", ()), "observation_id")
        if positions := recipe.get("strict_reference_columns"):
            fragments = _rows_by_id(context.get("fragments", ()), "candidate_id")
            fragments_at_peak = _unique_fragments_at_peak(fragments) if "from_fragment_id" in positions else None
            context["strict_relations"] = [
                _restore_reference_columns(
                    row, _strict_reference_values(row, fragments, observations, fragments_at_peak), positions)
                for row in context["strict_relations"]]
    if descriptor := recipe.get("path_step_references"):
        context["paths"] = restore_path_steps(context["paths"], context["strict_relations"],
            context.get("path_defaults", {}), context.get("strict_relation_defaults", {}), descriptor)
    if positions := recipe.get("path_reference_columns"):
        context["paths"] = [
            _restore_reference_columns(row, _path_reference_values(row, observations), positions)
            for row in context["paths"]]
    if recipe.get("branch_topology_delta"):
        topology = context["path_context"]
        context["path_context"] = dict(topology, branch_topology=restore_branch_topology(
            topology, _unpack(topology["branch_topology"])))
    if recipe["strict_relation_assignments"]:
        if recipe.get("assignment_peak_from_observation"):
            observations = _rows_by_id(context["observations"], "observation_id")
            for row in context["strict_relations"]:
                row["assignment_peak_id"] = observations[row["observation_id"]]["to_peak_id"]
        _restore_strict_assignments(context["strict_relations"])
    if tables := recipe.get("diagnostic_sources"):
        tables = _expand_source_columns(recipe, context, tables)
        context["raw_diagnostic_evidence"] = _restore_matrix_sources(context["raw_diagnostic_evidence"], tables)
    if groups := recipe.get("diagnostic_group_refs"):
        _restore_diagnostic_groups(context["raw_diagnostic_evidence"], groups)
    if recipe.get("diagnostic_peak_references"):
        peaks = _rows_by_id(context["peaks"], "peak_id")
        for row in context["raw_diagnostic_evidence"]:
            for field in _DIAGNOSTIC_GROUPS:
                group = row.get(field)
                if not isinstance(group, dict) or _PEAK_REFERENCE not in group:
                    continue
                reference = group.pop(_PEAK_REFERENCE)
                restored = []
                for hit in group["rows"]:
                    values = _diagnostic_peak_values(peaks[hit["peak_id"]], reference)
                    restored.append(_restore_reference_columns(hit, values, reference))
                group["rows"] = restored
    _restore_shared_coverage(context, recipe)
    return context


def _unpack_rows(table):
    if "blocks" in table:
        return [row for block in table["blocks"] for row in _unpack(block)]
    columns = table["columns"]
    shared = table.get("shared", {})
    optional_last = table.get("optional_last")
    if optional_last is not None and (columns[-1:] != [optional_last] or optional_last in shared):
        raise ValueError("optional_last must name the last unshared column")
    full_width = len(columns) - len(shared)
    restored = []
    for row in table["rows"]:
        cells = iter(row)
        row_columns = columns
        if optional_last is not None:
            if len(row) == full_width - 1:
                row_columns = columns[:-1]
            elif len(row) != full_width:
                raise ValueError("invalid row width for optional_last")
        restored.append({column: _unpack(shared[column] if column in shared else next(cells))
                         for column in row_columns})
    if "assignment_fields" in table:
        if table["assignment_fields"] != _ASSIGNMENT_RECIPE:
            raise ValueError("Unknown assignment column mapping")
        _restore_strict_assignments(restored)
    return restored


def _unpack(value):
    if isinstance(value, dict):
        if len(value) == 1:
            if _TABLE in value:
                return _unpack_rows(value[_TABLE])
            if _LITERAL in value:
                value = value[_LITERAL]
        return {key: _unpack(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_unpack(item) for item in value]
    return value


def join_review_tables(packet):
    """Only mutate a private wire copy. The caller must verify a full round trip."""
    from .scaffold_dense_review import INSTRUCTIONS, SUMMARY_INSTRUCTIONS, join_edges, share_summaries

    review = packet.get(_REVIEW, {})
    if not (review.get("strict_relation_assignments") and review.get("loss_formula_mass_pairs")):
        return ""
    context = review["context"]
    required = context["scaffold_required_records"]
    for name in ("strict_relations", "observations"):
        required[name] = _unpack(required[name])
    if not join_edges(review, required):
        return ""
    instructions = INSTRUCTIONS
    summary = context.get("fact_card", {}).get("fragment_summary", {})
    if "by_formula" in summary and "rows" in context.get("scaffold_screen", {}):
        formulas = _unpack(summary["by_formula"])
        screen = _unpack(context["scaffold_screen"]["rows"])
        share_summaries(review, screen, formulas)
        instructions += SUMMARY_INSTRUCTIONS
        groups = review.get("diagnostic_group_refs", {})
        if all(k in groups for k in _DIAGNOSTIC_GROUPS):
            # Reuse the same measurements across the exhaustive tables and the
            # screen preview. Only exact rows can share a reference.
            tables = {}
            for field in _DIAGNOSTIC_GROUPS:
                indices = {}
                groups[field] = [[indices.setdefault(_json_text(r), len(indices)) for r in group]
                                 for group in _unpack(groups[field])]
                tables[field] = _pack([json.loads(key) for key in indices], explicit_fields=frozenset())
                if field == "diagnostic_hits":
                    for row in screen:
                        for key in ("diagnostic_hits", "weak_diagnostic_hits"):
                            if key in row:
                                row[key] = [indices[_json_text(r)] for r in row[key]]
            review["diagnostic_sources"] = tables
            _share_contrast_hits(tables, review)
            _share_source_peaks(tables, review, _unpack(context["peaks"]))
            instructions += ("diagnostic_group_refs内的诊断与跨类行号从0查diagnostic_sources同名表，"
                             "scaffold_screen中的诊断和弱诊断行号均查其diagnostic_hits。")
            for key in ("contrast_columns", "source_peak_columns"):
                if key in review:
                    instructions += _SHORT_REFERENCE_INSTRUCTIONS[key]
        summary["by_formula"] = _pack(formulas)
        context["scaffold_screen"]["rows"] = _pack(screen, explicit_fields=frozenset())
    return instructions


def unpack_legacy_context(packet: dict) -> dict:
    if packet.keys() == {_REVIEW}:
        review = packet[_REVIEW]
        context = _unpack(review["context"])
        if "joined_edges" in review:
            from .scaffold_dense_review import expand_edges
            expand_edges(review, context)
        if "modification_deltas" in review:
            from .scaffold_dense_review import expand_summaries
            expand_summaries(review, context)
        required = context["scaffold_required_records"]
        for name, recipe in review["shared_records"].items():
            key = recipe["id_field"]
            index = _rows_by_id(context[recipe["source"]], key)
            required[name] = [{column: row[column] if column in row else index[row[key]][column]
                               for column in recipe["columns"]} for row in required[name]]
        if pairs := review.get("loss_formula_mass_pairs"):
            required["strict_relations"] = _restore_loss_pairs(required["strict_relations"], pairs)
        if review["strict_relation_assignments"]:
            _restore_strict_assignments(required["strict_relations"])
        if review.get("relationship_assignments"):
            _restore_strict_assignments(context["fragment_relationships"]["formula_loss_candidates"])
        if groups := review.get("diagnostic_group_refs"):
            if sources := review.get("diagnostic_sources"):
                tables = _unpack(_expand_source_columns(review, context, sources))
                groups = dict(groups)
                for field in _DIAGNOSTIC_GROUPS:
                    groups[field] = [[tables[field][i] for i in group] for group in groups[field]]
                for row in context["scaffold_screen"]["rows"]:
                    for key in ("diagnostic_hits", "weak_diagnostic_hits"):
                        if key in row:
                            row[key] = [tables["diagnostic_hits"][i] for i in row[key]]
            _restore_diagnostic_groups(required["raw_diagnostic_evidence"], groups)
        _restore_shared_coverage(required, review)
        if descriptor := review.get("path_step_references"):
            relationships = context["fragment_relationships"]
            relationships["paths"] = restore_path_steps(
                relationships["paths"], required["strict_relations"], {}, {}, descriptor)
        if review.get("branch_topology_delta"):
            relationships = context["fragment_relationships"]
            relationships["branch_topology"] = restore_branch_topology(relationships, relationships["branch_topology"])
        return context
    return _unpack(packet)


def recorded_request_payload(record: dict) -> dict:
    """Read the original data from a request log kept in its wire format."""
    from .scaffold_rule_codec import restore_rule_evidence

    messages = record.get("request", {}).get("messages", ())
    if not messages:
        return {}
    layout = record.get("scaffold_prompt_layout")
    shared = []
    if layout:
        from .scaffold_prompt_layout import unpack_s3_layout

        if hashlib.sha256(messages[0]["content"].encode("utf-8")).hexdigest() != layout["system_sha256"]:
            raise ValueError("S3 system message differs from the saved request")
        shared, payload = unpack_s3_layout(messages[-1]["content"], layout)
    else:
        payload = json.loads(messages[-1]["content"])
    encoding = (record.get("delivery_context_encoding") or record.get("modification_context_encoding")
                or record.get("scaffold_context_encoding", {})).get("format")
    if encoding == "legacy_table":
        payload = unpack_legacy_context(payload)
        if shared_fields := record.get("delivery_context_encoding", {}).get("shared_delivery_fields"):
            from ..llm.downstream_context import restore_delivery_rows
            payload = restore_delivery_rows(payload, shared_fields)
    elif encoding == "scaffold_short_table":
        payload = unpack_scaffold_short_context(payload)
    if shared:
        from .scaffold_knowledge_partition import restore_selected_knowledge

        payload = restore_selected_knowledge(shared, payload)
    if record.get("scaffold_context_encoding", {}).get("review_pool"):
        from .scaffold_review_codec import unpack_local_review

        payload = unpack_local_review(payload)
    if record.get("scaffold_context_encoding", {}).get("rule_factoring", {}).get("status") == "applied":
        payload = restore_rule_evidence(payload)
    return payload
