"""Select source-backed rows from the PMF screening table for the S3 short packet."""

from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from .scaffold_kg_store import open_scaffold_kg


_SOURCE = "skills/flavonoid-pmf-msms/rules/screening-table.md"
_COLUMNS = ("取代组合", "flavone 分子式", "[M+H]+", "flavanone/chalcone 分子式", "[M+H]+")
_REFERENCE_EXAMPLE = re.compile(r"如\s*(\d+)\s*既是")
_SELECTION_NOTE = (
    "程序按已核对的前体与分子式显示相关行，并保留原文列举的同名义质量反例。"
    "未显示或未命中只说明本次查阅范围，不能据此排除 PMF 或确认取代方式。"
)


def _cells(line):
    return tuple(cell.strip() for cell in line.strip().strip("|").split("|"))


def _read_screening_table(excerpt):
    with open_scaffold_kg() as db:
        source = db.execute("SELECT node_id, sha256, raw FROM sources WHERE path=?", (f"jiepu_agent/{_SOURCE}",)).fetchone()
        if source is None or hashlib.sha256(source["raw"]).hexdigest() != source["sha256"]:
            raise ValueError("PMF 筛查表来源摘要不一致")
        raw = source["raw"]
        source_path = Path(__file__).resolve().parents[3] / _SOURCE
        if source_path.read_bytes() != raw or "\n".join(raw.decode("utf-8").splitlines()).rstrip() != excerpt:
            raise ValueError("PMF 筛查表原文或已发送上下文与图谱不一致")
        tables = db.execute(
            """SELECT t.id, t.key, t.first_line, t.last_line, t.data, s.text FROM nodes r
               JOIN edges e ON e.subject_id=r.id AND e.predicate='contains'
               JOIN nodes t ON t.id=e.object_id AND t.kind='table' AND t.document_id=r.document_id
               JOIN spans s ON s.node_id=t.id AND s.document_id=t.document_id AND s.form='table'
               WHERE r.document_id=? AND r.kind='rule' AND r.rule_code='SM-3'""",
            (source["node_id"],),
        ).fetchall()
        if len(tables) != 1:
            raise ValueError("无法唯一定位 PMF 筛查表 SM-3")
        table = tables[0]
        rows = db.execute(
            """SELECT n.first_line, n.last_line, n.data, s.text FROM edges e
               JOIN nodes n ON n.id=e.object_id AND n.kind='table_row' AND n.document_id=?
               JOIN spans s ON s.node_id=n.id AND s.document_id=n.document_id AND s.form='table_row'
               WHERE e.subject_id=? AND e.predicate='has_row' ORDER BY n.first_line""",
            (source["node_id"], table["id"]),
        ).fetchall()

    lines = excerpt.splitlines()
    start, header_end = table["first_line"] - 1, table["last_line"]
    header = lines[start:header_end]
    if (len(header) != 2 or not rows or tuple(json.loads(table["data"])["columns"]) != _COLUMNS
            or _cells(header[0]) != _COLUMNS or header != table["text"].splitlines()):
        raise ValueError("PMF 筛查表表头与原文不一致")
    indexed = {}
    for number, row in enumerate(rows, start=header_end + 1):
        data = json.loads(row["data"])
        cells = tuple(data["cells"])
        if (row["first_line"] != number or row["last_line"] != number
                or lines[number - 1:number] != row["text"].splitlines()
                or not data["column_count_matches"] or tuple(data["columns"]) != _COLUMNS
                or len(cells) != len(_COLUMNS) or cells != _cells(lines[number - 1])):
            raise ValueError("PMF 筛查表行与原文不一致")
        _, flavone, flavone_mz, flavanone, flavanone_mz = cells
        indexed[number] = ((flavone, int(flavone_mz)), (flavanone, int(flavanone_mz)))
    data_end = header_end + len(rows)
    if lines[data_end].lstrip().startswith("|"):
        raise ValueError("PMF 筛查表仍有未登记的原始行")
    example_mz = {int(value) for value in _REFERENCE_EXAMPLE.findall("\n".join(lines[data_end:]))}
    example_lines = [number for number, pairs in indexed.items() if any(mz in example_mz for _, mz in pairs)]
    if not example_mz or {mz for pairs in indexed.values() for _, mz in pairs if mz in example_mz} != example_mz:
        raise ValueError("PMF 筛查表反例无法回绑原始行")
    return lines, start, header_end, data_end, indexed, dict(
        source_sha256=source["sha256"], table_key=table["key"], source_row_count=len(rows), example_row_lines=example_lines,
    )


def _matching_rows(card, formulas, indexed):
    hypotheses = {item.hypothesis_id: item for item in card.precursor_hypotheses}
    branches = []
    for formula in formulas:
        hypothesis = hypotheses.get(formula.get("precursor_hypothesis_id"))
        theoretical = formula.get("theoretical_precursor_mz")
        if (hypothesis is None or hypothesis.adduct != "[M+H]+" or hypothesis.mass_convention != "ion_mz"
                or not theoretical or formula.get("mass_conflict", True)):
            return []
        theoretical = Decimal(theoretical)
        if abs(hypothesis.mz - theoretical) / theoretical * 1_000_000 >= 5:
            return []
        nominal = int(hypothesis.mz.to_integral_value(rounding=ROUND_HALF_UP))
        exact_rows = [number for number, pairs in indexed.items() if (formula["formula"], nominal) in pairs]
        nominal_rows = [number for number, pairs in indexed.items() if any(mz == nominal for _, mz in pairs)]
        branches.append(dict(formula_candidate_id=formula["candidate_id"], precursor_hypothesis_id=hypothesis.hypothesis_id,
            neutral_formula=formula["formula"], nominal_mz=nominal, exact_formula_row_lines=exact_rows,
            nominal_row_lines=nominal_rows))
    return branches


def verified_screening_rows(branches, indexed, lines, evidence_id, digest):
    """Column-bound matches only. Never admit neighbours on nominal mass alone."""
    return [
        dict(formula_candidate_id=branch["formula_candidate_id"],
             precursor_hypothesis_id=branch["precursor_hypothesis_id"],
             neutral_formula=formula, subtype=subtype, combination=_cells(lines[line - 1])[0],
             line=line, rule_ref=evidence_id, sha256=digest)
        for branch in branches for line in branch["exact_formula_row_lines"]
        for subtype, (formula, nominal) in zip(("flavone", "flavanone"), indexed[line])
        if (formula, nominal) == (branch["neutral_formula"], branch["nominal_mz"])]


def with_pmf_screening_projection(plan, card, formulas):
    """Replace only the target table's data rows, preserving the full source fallback."""
    if plan.get("full_review_reasons") or not plan.get("packet"):
        return dict(plan, pmf_screening_projection=dict(status="full_review"))
    rules = plan["packet"]["rules"]
    screened = [row for row in rules if row["source"] == _SOURCE]
    if len(screened) != 1:
        status = "source_unverified" if screened else "not_selected"
        return dict(plan, pmf_screening_projection=dict(status=status))

    rule = screened[0]
    audit = dict(rule_evidence_id=rule["evidence_id"])
    try:
        lines, start, header_end, end, indexed, source_audit = _read_screening_table(rule["excerpt"])
    except (OSError, sqlite3.Error, ValueError, KeyError, IndexError) as exc:
        return dict(plan, pmf_screening_projection=dict(audit, status="source_unverified", error_type=type(exc).__name__))
    audit.update(source_audit)
    branches = _matching_rows(card, formulas, indexed)
    audit["branches"] = branches
    if not branches:
        return dict(plan, pmf_screening_projection=dict(audit, status="precursor_unverified"))
    if not any(branch["exact_formula_row_lines"] for branch in branches):
        return dict(plan, pmf_screening_projection=dict(audit, status="no_reference_match"))
    audit["verified_rows"] = verified_screening_rows(
        branches, indexed, lines, rule["evidence_id"], source_audit["source_sha256"])
    selected_lines = sorted(set(audit["example_row_lines"]).union(
        number for branch in branches for number in branch["nominal_row_lines"]
    ))
    if len(selected_lines) == len(indexed):
        return dict(plan, pmf_screening_projection=dict(audit, status="all_rows_relevant"))

    revised = "\n".join([*lines[:start], _SELECTION_NOTE, "", *lines[start:header_end],
                         *(lines[number - 1] for number in selected_lines), *lines[end:]])
    packet = dict(plan["packet"], rules=[dict(row, excerpt=revised) if row is rule else row for row in rules])
    return dict(plan, packet=packet, pmf_screening_projection=dict(audit, status="selected", retained_row_lines=selected_lines))
