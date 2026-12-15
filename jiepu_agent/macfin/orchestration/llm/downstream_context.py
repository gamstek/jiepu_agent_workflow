"""Project fragment details onto the S4/S5 tasks, never onto a guessed structure."""
import json
import re
from collections import Counter
from copy import deepcopy


_FRAGMENT = re.compile(r"(?<![a-zA-Z0-9])(?:h[0-9]+-)?ff[0-9]+(?![a-zA-Z0-9])")
_REPEATED = {
    "scaffolds": ("peak_assignments",),
    "modifications": ("peak_assignments", "peak_evidence_limits"),
    "peak_analysis": ("rows", "spectrum_profile", "columns"),
    "candidate_score_inputs": ("dimensions", "weights"),
}
SAME_ROW_INSTRUCTIONS = (
    '\n{"$same_row":n}表示原样复制同列表第n项的同名字段，序号从0开始。'
    '仅复用完全相同的字段，候选ID、报告评价及证据仍按各自分支核对。')
_SHARED_COLUMNS = (
    ("peak_analysis", "evidence_layers", "$peak_layers", dict),
    ("derived_precursor_losses", "evidence_refs", "$loss_refs", list),
)


def shared_column_instructions(packet):
    return "".join(f"{field}表的{column}列从0索引{key}，按原值读取。"
                   for field, column, key, _ in _SHARED_COLUMNS if key in packet)


def _column_cells(packet, field, column):
    """Only named columns. Leave IDs, assignments and all target rows in place."""
    tables = packet.get(field)
    if isinstance(tables, dict):
        tables = [tables]
    if not isinstance(tables, list):
        return
    for table in tables:
        if not isinstance(table, dict) or not isinstance(table.get("rows"), list):
            continue
        columns = table.get("columns")
        if not isinstance(columns, list) or columns.count(column) != 1:
            continue
        index = columns.index(column)
        for row in table["rows"]:
            if isinstance(row, list) and len(row) == len(columns):
                yield row, index


def _share_column(packet, field, column, name, kind):
    cells = list(_column_cells(packet, field, column))
    if len(cells) < 2 or not all(isinstance(row[i], kind) for row, i in cells):
        return 0
    values, lookup, indices = [], {}, []
    saving = 0
    for row, i in cells:
        key = json.dumps(row[i], ensure_ascii=False, separators=(",", ":"))
        if key not in lookup:
            lookup[key] = len(values)
            values.append(row[i])
        else:
            saving += len(key)
        indices.append(lookup[key])
    if saving < 160 + len(indices) * len(str(len(values))):
        return 0
    packet[name] = values
    for (row, i), idx in zip(cells, indices, strict=True):
        row[i] = idx
    return len(indices)


def share_delivery_rows(packet):
    """Factor identical fields in an already packed S5/S6 packet, never the parent IDs."""
    if any(name in packet for _, _, name, _ in _SHARED_COLUMNS):
        return 0
    changes = []
    for field, names in _REPEATED.items():
        rows = packet.get(field)
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            continue
        seen = {}
        for i, row in enumerate(rows):
            for key in names:
                data = row.get(key)
                if not isinstance(data, (dict, list)):
                    continue
                if isinstance(data, dict) and "$same_row" in data:
                    return 0
                text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
                if len(text) < (100 if key == "weights" else 160):
                    continue
                origin = seen.setdefault((key, text), i)
                if origin != i:
                    changes.append((row, key, origin))
    for row, key, origin in changes:
        row[key] = {"$same_row": origin}
    return len(changes) + sum(_share_column(packet, *spec) for spec in _SHARED_COLUMNS)


def restore_delivery_rows(packet, expected):
    count = 0
    for field, column, name, kind in _SHARED_COLUMNS:
        if name not in packet:
            continue
        values = packet.pop(name)
        if not isinstance(values, list) or not values or not all(isinstance(v, kind) for v in values):
            raise ValueError(f"Invalid shared column {name}")
        for row, i in _column_cells(packet, field, column):
            idx = row[i]
            if type(idx) is not int or not 0 <= idx < len(values):
                raise ValueError(f"Invalid shared column index {name}")
            row[i] = deepcopy(values[idx])
            count += 1
    for field, names in _REPEATED.items():
        rows = packet.get(field)
        if not isinstance(rows, list):
            continue
        for i, row in enumerate(rows):
            if not isinstance(row, dict):
                continue
            for key in names:
                value = row.get(key)
                if not isinstance(value, dict) or set(value) != {"$same_row"}:
                    continue
                origin = value["$same_row"]
                if type(origin) is not int or not 0 <= origin < i or key not in rows[origin]:
                    raise ValueError("Invalid shared delivery field")
                row[key] = deepcopy(rows[origin][key])
                count += 1
    if count != expected:
        raise ValueError("Shared delivery field count mismatch")
    return packet


def scope_branch_fragments(stage, payload):
    """Return a view of a JSON payload. Unknown layouts keep all their rows.

    S4 and S5 operate on the parents in the already scoped task. Keep the union
    of their formula branches, plus every fragment cited anywhere else, including
    prior attempts, counterexamples and paths. The inventory stays on the card.
    """
    if stage not in ("S4", "S5") or not isinstance(payload, dict) or "fragment_detail_scope" in payload:
        return payload
    try:
        if not isinstance(payload["scaffolds"], list) or not isinstance(payload["formula_candidates"], list):
            return payload
        targets = {row["formula_candidate_id"] for row in payload["scaffolds"]}
        if not targets or not all(isinstance(fid, str) and fid for fid in targets):
            return payload
        if not targets <= {row["candidate_id"] for row in payload["formula_candidates"]}:
            return payload
        view = payload.copy()
        if stage == "S4":
            rows = view.pop("fragment_formula_candidates")
            pairs = [(r["candidate_id"], r["formula_candidate_id"]) for r in rows]
        else:
            card = view["fact_card"] = payload["fact_card"].copy()
            table = card["fragment_candidates"] = card["fragment_candidates"].copy()
            columns = table["columns"]
            if not isinstance(columns, list):
                return payload
            i, j = columns.index("candidate_id"), columns.index("formula_candidate_id")
            rows = table.pop("rows")
            if len(set(columns)) != len(columns) or any(
                    not isinstance(r, list) or len(r) != len(columns) for r in rows):
                return payload
            pairs = [(r[i], r[j]) for r in rows]
        if not isinstance(rows, list) or not pairs or len({cid for cid, _ in pairs}) != len(rows):
            return payload
        if not all(_FRAGMENT.fullmatch(cid) and isinstance(fid, str) and fid for cid, fid in pairs):
            return payload
        if not targets <= {fid for _, fid in pairs}:
            return payload
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        return payload

    cited = set(_FRAGMENT.findall(json.dumps(view, ensure_ascii=False, separators=(",", ":"))))
    selected = [row for row, (cid, fid) in zip(rows, pairs) if fid in targets or cid in cited]
    if not selected or len(selected) == len(rows):
        return payload
    if stage == "S4":
        view["fragment_formula_candidates"] = selected
    else:
        table["rows"] = selected
    view["fragment_detail_scope"] = dict(
        formula_candidate_ids=sorted(targets), original_rows=len(rows), sent_rows=len(selected),
        omitted_by_formula=dict(Counter(fid for cid, fid in pairs if fid not in targets and cid not in cited)),
        details_ref="facts_result.fact_card.fragment_formula_candidates",
        scope="仅省略任务外分子式未引用的碎片明细。保留各分支汇总、原始峰和跨分支引用，省略不等于无匹配或排除。",
    )
    return view
