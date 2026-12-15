"""Compile S3 source references, separately from the reviewed rule channels."""

import ast
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
import sqlite3

from source_parser import ADDUCT, normalize


REFERENCE_VERSION = "1"
REFERENCE_SCHEMA = """
CREATE TABLE reference_documents (
    document_id INTEGER PRIMARY KEY REFERENCES sources(node_id),
    stats TEXT NOT NULL
);
CREATE TABLE section_index (
    section_id INTEGER PRIMARY KEY REFERENCES nodes(id),
    document_id INTEGER NOT NULL REFERENCES reference_documents(document_id),
    entry_kind TEXT NOT NULL, excerpt TEXT NOT NULL, data TEXT NOT NULL
);
CREATE INDEX section_by_document ON section_index(document_id, section_id);
CREATE TABLE ion_index (
    formula TEXT NOT NULL, charge INTEGER NOT NULL CHECK(charge<>0),
    section_id INTEGER NOT NULL REFERENCES section_index(section_id),
    PRIMARY KEY(formula, charge, section_id)
) WITHOUT ROWID;
CREATE TABLE loss_index (
    formula TEXT NOT NULL, section_id INTEGER NOT NULL REFERENCES section_index(section_id),
    PRIMARY KEY(formula, section_id)
) WITHOUT ROWID;
CREATE TABLE formula_index (
    role TEXT NOT NULL, formula TEXT NOT NULL, section_id INTEGER NOT NULL REFERENCES section_index(section_id),
    PRIMARY KEY(role, formula, section_id)
) WITHOUT ROWID;
CREATE TABLE subtype_index (
    subtype TEXT NOT NULL, trigger INTEGER NOT NULL, section_id INTEGER NOT NULL REFERENCES section_index(section_id),
    PRIMARY KEY(subtype, trigger, section_id)
) WITHOUT ROWID;
CREATE TABLE condition_index (
    kind TEXT NOT NULL, value TEXT NOT NULL, document_id INTEGER NOT NULL REFERENCES reference_documents(document_id),
    section_id INTEGER NOT NULL REFERENCES section_index(section_id),
    PRIMARY KEY(kind, value, document_id, section_id)
) WITHOUT ROWID;
CREATE INDEX conditions_by_section ON condition_index(section_id, kind, value);
CREATE TABLE exception_index (
    document_id INTEGER NOT NULL REFERENCES reference_documents(document_id),
    kind TEXT NOT NULL, section_id INTEGER NOT NULL REFERENCES section_index(section_id),
    PRIMARY KEY(document_id, kind, section_id)
) WITHOUT ROWID;
"""
_CATALOG = """
SELECT d.id, s.path, s.format FROM sources s JOIN nodes d ON d.id=s.node_id
JOIN nodes p ON p.key='skill:'||d.skill
JOIN edges e ON e.subject_id=p.id AND e.predicate='eligible_in'
JOIN nodes st ON st.id=e.object_id AND st.label='S3'
WHERE json_extract(d.data,'$.role') IN ('rule_document','skill_definition','references','implementation_source')
ORDER BY d.id
"""
_SECTIONS = """
SELECT n.id, n.label, n.first_line, n.last_line, n.rule_code, k.entry_kind,
       EXISTS(SELECT 1 FROM edges e WHERE e.object_id=n.id AND e.predicate='structured_version_of') AS reviewed
FROM nodes n JOIN knowledge_entries k ON k.node_id=n.id
WHERE n.document_id=? AND n.kind IN ('rule','section') AND k.review_status='source_extracted'
ORDER BY n.first_line
"""
_SPANS = """
SELECT s.first_line, s.last_line, s.text, m.label AS formula
FROM spans s LEFT JOIN edges e ON e.subject_id=s.node_id AND e.predicate='mentions'
LEFT JOIN nodes m ON m.id=e.object_id AND m.kind='formula'
WHERE s.document_id=? ORDER BY s.first_line, s.last_line
"""
_ION = re.compile(r"^((?:[A-Z][a-z]?\d*)+)([+⁺−⁻-])$")
_FORMULA = re.compile(r"^(?:[A-Z][a-z]?\d*)+$")
_LOSS_COLUMN = re.compile(r"丢失|损失|中性差|neutral loss|^loss", re.I)
_COMPARE = re.compile(r"对比|判别|辨别|区别|区分|鉴别|异构|差异|比较|\bvs\.?", re.I)
_GUARD = re.compile(r"例外|反例|限制|陷阱|局限|误判|歧义|边界|适用条件|警告|注意事项|pitfall|limit", re.I)
_DIAGNOSTIC = re.compile(r"诊断|特征|碎片|裂解|丢失|判据|离子式|fragment|loss|diagnostic", re.I)
_LIMIT = re.compile(r"例外|陷阱|限制|局限|反例|不适用|误判|区分|鉴别|判别|pitfall|limit", re.I)
_ALIASES = {
    "isoflavone": "异黄酮", "flavonol": "黄酮醇", "flavanone": "二氢黄酮",
    "flavanonol": "二氢黄酮醇", "chalcone": "查尔酮", "flavan-3-ol": "黄烷醇",
    "dihydrochalcone": "二氢查尔酮", "anthraquinone": "蒽醌",
}
_CASE = re.compile(r"ZGC\d+|TCMNPID\d+", re.I)
_CONDITION = re.compile(r"^(?:使用方式|验算记录|订正记录|反例|适用条件|适用范围|已知限制|注意事项)")
_TARGET = re.compile(r"(?<![A-Za-z0-9])C\d{2,}H\d+(?:[A-Z][a-z]?\d*)*(?![A-Za-z0-9+⁺−⁻-])")
# A comma can separate a figure number from an energy, e.g. "Figure 2，32 eV".
_ENERGY = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?(?:\s*[-~至/、]\s*\d+(?:\.\d+)?)*)\s*eV(?![a-z])", re.I)
_NEGATIVE = re.compile(r"负离子|negative|\[M[−-]H\][-−⁻]", re.I)
_POSITIVE = re.compile(r"正离子|positive|\[M\+H\][+⁺]", re.I)


def _subtype_patterns():
    """Follow the registered scaffold templates without importing the workflow."""
    source = Path(__file__).resolve().parents[3] / "jiepu_agent/macfin/orchestration/spectrum/analysis_tools.py"
    assignments = ast.parse(source.read_text(encoding="utf-8-sig")).body
    templates = next(ast.literal_eval(stmt.value) for stmt in assignments if isinstance(stmt, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == "CORE_TEMPLATES" for t in stmt.targets))
    return {name: re.compile(r"\b" + re.escape(name) + r"\b", re.I) for name in templates}


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _blocked(*texts):
    """Check title, body and each ancestor separately. Mixed polarity alone excludes neither."""
    blocked = set()
    for text in texts:
        text = re.sub(r"(?:正[/、和]?负|负[/、和]?正)离子", "正离子和负离子", text)
        neg = _NEGATIVE.search(text)
        pos = _POSITIVE.search(text)
        if neg and not pos:
            blocked.add("+")
        if pos and not neg:
            blocked.add("-")
    return "".join(sorted(blocked))


def _table_terms(db, doc):
    # Observation rows and unaligned rows remain source material, never exact checks.
    result = []
    for line, raw in db.execute("SELECT first_line,data FROM nodes WHERE document_id=? "
                                "AND kind='table_row' ORDER BY first_line", (doc,)):
        row = json.loads(raw)
        if not row.get("column_count_matches"):
            continue
        for column, cell in zip(row["columns"], row["cells"]):
            value = cell.strip(" *" + chr(96)).removesuffix("·")
            ion = _ION.fullmatch(value)
            if ion:
                result.append((line, "ion", ion[1], 1 if ion[2] in "+⁺" else -1))
            elif _LOSS_COLUMN.search(column) and _FORMULA.fullmatch(value):
                result.append((line, "loss", value, 0))
    return result


def _index_term(rows, node, kind, value, charge):
    if kind == "ion":
        rows["ion_index"].add((value, charge, node))
    elif kind == "loss":
        rows["loss_index"].add((value, node))
    else:
        rows["formula_index"].add((kind, value, node))


def _records(db, doc, rows):
    """Compile literal lookup keys without importing or executing Skill scripts."""
    for node, label, raw in db.execute("SELECT id,label,data FROM nodes WHERE document_id=? "
                                       "AND kind='data_record' ORDER BY first_line", (doc,)):
        values = json.loads(raw)["value"]
        if not isinstance(values, dict):
            continue
        records = []
        for term, value in sorted(values.items()):
            ion = _ION.fullmatch(term)
            if ion:
                kind, formula, charge = "ion", ion[1], 1 if ion[2] in "+⁺" else -1
            elif _LOSS_COLUMN.search(label):
                kind, formula, charge = "loss", term, 0
            elif isinstance(value, list) and value and isinstance(value[0], str):
                try:
                    if not Decimal(term).is_finite():
                        continue
                except InvalidOperation:
                    continue
                kind, formula, charge = "precursor", value[0], 0
            else:
                continue
            excerpt = _json({term: value})
            if not _CASE.search(excerpt):
                records.append((term, kind, formula, charge, excerpt))
                _index_term(rows, node, kind, formula, charge)
        if records:
            rows["section_index"].add((node, doc, "data_record", "", _json(records)))


def _exclusion(row, path, parents, sections, text):
    if row["reviewed"] or path == "jiepu_agent/skills/flavonoid-pmf-msms/rules/screening-table.md":
        return "dedicated_path"
    if any(s["rule_code"] for s in parents) or (not row["rule_code"] and any(
            row["first_line"] < s["first_line"] <= row["last_line"] for s in sections)):
        return "nested_or_container"
    if (not text or _CASE.search(text) or re.search(r"案例|个案|示例|工作流|验算记录|订正记录", row["label"])
            or re.search(r"\bMS[³3]\b|三级质谱", text, re.I)):
        return "non_reference"
    return None


def _conditions(rows, doc, node, text, ancestors, radical):
    """Preserve ranges as ranges and separate reported settings from strict requirements."""
    normalized = normalize("\n".join([*ancestors, text]))
    conditions = rows["condition_index"]
    for value in ADDUCT.findall(normalized):
        conditions.add(("adduct", value.replace(" ", ""), doc, node))
    for expression in _ENERGY.findall(normalized):
        for value in re.split(r"[/、]", re.sub(r"\s+", "", expression)):
            if re.search(r"[-~至]", value):
                conditions.add(("energy_range_ev", value, doc, node))
            else:
                conditions.add(("collision_energy_ev", format(Decimal(value).normalize(), "f"), doc, node))
    for sign, pattern in (("+", _POSITIVE), ("-", _NEGATIVE)):
        if pattern.search(normalized):
            conditions.add(("polarity", sign, doc, node))
    if radical:
        conditions.add(("required_adduct", "[M]+", doc, node))


def _sections(db, doc, path, rows, patterns):
    sections = db.execute(_SECTIONS, (doc,)).fetchall()
    tables = _table_terms(db, doc)
    spans, mentions = {}, defaultdict(set)
    exceptions = {line for line, in db.execute(
        """SELECT n.first_line FROM nodes n JOIN edges e ON e.object_id=n.id
           WHERE n.document_id=? AND e.predicate='has_exception'""", (doc,))}
    for first, last, text, formula in db.execute(_SPANS, (doc,)):
        spans[first, last] = text
        if formula:
            mentions[first, last].add(formula)
    skipped, polarity = Counter(), Counter()
    for row in sections:
        node, title = row["id"], row["label"]
        start, end = row["first_line"], row["last_line"]
        parents = [s for s in sections if s["first_line"] < start <= s["last_line"]]
        keys = [k for k in spans if start <= k[0] <= k[1] <= end]
        text = "".join(spans[k] for k in keys).strip().replace("\r\n", "\n")
        reason = _exclusion(row, path, parents, sections, text)
        guard = not row["rule_code"] and text and (_CONDITION.search(title) or _GUARD.search(title))
        if reason:
            skipped[reason] += 1
            if not guard:
                continue
        # A guard may be a container or a non-reference. Only its own text gates attachment.
        if guard:
            if _GUARD.search(title):
                rows["exception_index"].add((doc, "guard", node))
            else:
                rows["condition_index"].add(("guard", "", doc, node))
        elif _GUARD.search(title):
            rows["exception_index"].add((doc, "section", node))
        if any(k[0] in exceptions for k in keys):
            rows["exception_index"].add((doc, "inline", node))
        data = dict(guard_blocked=_blocked(text), case=bool(_CASE.search(text))) if guard else {}
        ancestors = [p["label"] for p in parents]
        radical = "[M]⁺" in title
        _conditions(rows, doc, node, text, ancestors, radical)
        if not reason:
            blocked = _blocked(title, text, *ancestors)
            for sign in ("+", "-", "[M]+", "?"):
                if (sign[-1] in blocked) or (radical and sign != "[M]+"):
                    polarity[sign] += 1
            targets = sorted(set(_TARGET.findall(title)))
            mz = re.search(r"(?:判别表|前体).*?m/z\s*(\d+(?:\.\d+)?)", title, re.I)
            formulas = sorted(set().union(*(mentions[k] for k in keys)))
            terms = [t for t in tables if start <= t[0] <= end]
            subtypes = sorted(t for t, pattern in patterns.items()
                              if pattern.search(title) or (t in _ALIASES and _ALIASES[t] in title))
            limit = bool(_LIMIT.search(title))
            layer = ("exception" if _GUARD.search(title) else "comparison" if targets or _COMPARE.search(title)
                     else "diagnostic" if _DIAGNOSTIC.search(title) else "reference")
            data.update(blocked=blocked, radical=radical, targets=targets, mz=mz[1] if mz else None,
                        formulas=formulas, terms=terms, subtypes=subtypes, limit=limit, layer=layer)
            for _, kind, formula, charge in terms:
                _index_term(rows, node, kind, formula, charge)
            for formula in formulas:
                _index_term(rows, node, "mention", formula, 0)
            for formula in targets:
                _index_term(rows, node, "precursor", formula, 0)
            for subtype in subtypes:
                rows["subtype_index"].add((subtype, int(limit), node))
        rows["section_index"].add((node, doc, row["entry_kind"], text, _json(data)))
    return dict(sections=len(sections), skipped=skipped, polarity=polarity)


def _rows(connection):
    rows = {name: set() for name in ("reference_documents", "section_index", "ion_index", "loss_index",
                                    "formula_index", "subtype_index", "condition_index", "exception_index")}
    db = connection.cursor()
    db.row_factory = sqlite3.Row
    patterns = _subtype_patterns()
    for doc, path, fmt in db.execute(_CATALOG).fetchall():
        if fmt == "py":
            _records(db, doc, rows)
            stats = {}
        else:
            stats = _sections(db, doc, path, rows, patterns)
        rows["reference_documents"].add((doc, _json(stats)))
    return rows


def add_reference_index(connection):
    for table, rows in _rows(connection).items():
        if rows:
            slots = ",".join("?" for _ in next(iter(rows)))
            connection.executemany(f"INSERT INTO {table} VALUES ({slots})", sorted(rows))
    connection.execute("INSERT INTO metadata VALUES ('scaffold_reference_index_version',?)", (REFERENCE_VERSION,))


def verify_reference_index(connection):
    version = connection.execute("SELECT value FROM metadata WHERE key='scaffold_reference_index_version'").fetchone()
    if not version or version[0] != REFERENCE_VERSION:
        raise ValueError("S3 参考材料索引缺失或版本不一致")
    checked = {}
    for table, expected in _rows(connection).items():
        actual = {tuple(row) for row in connection.execute(f"SELECT * FROM {table}")}
        if actual != expected:
            raise ValueError(f"S3 参考材料索引与图谱原文不一致：{table}")
        checked[table] = len(expected)
    return dict(scaffold_reference_index_version=REFERENCE_VERSION, scaffold_reference_rows_checked=checked)
