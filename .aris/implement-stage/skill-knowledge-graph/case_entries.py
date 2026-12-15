"""Index reported cases as source references outside executable rule routing."""

from dataclasses import dataclass
import json
from pathlib import Path

from source_scope import original_line_numbers


CASE_REGISTRY = Path(__file__).resolve().with_name("case_registry.json")
CASE_KINDS = {"literature_msms_annotation", "reported_nmr_confirmation"}
CASE_REFERENCE_STAGES = {"S1", "S2", "S3", "R", "S4", "S5", "S6"}


@dataclass(frozen=True)
class CaseAnchor:
    document: int
    skill: str
    text: str
    blocks: frozenset[int]


def validate_anchor(anchor, description):
    if not isinstance(anchor, dict) or not all(key in anchor for key in ("source_path", "first_line", "last_line")):
        raise ValueError(f"案例缺少原文锚点：{description}")
    path, first, last = anchor["source_path"], anchor["first_line"], anchor["last_line"]
    if not isinstance(path, str) or not path or type(first) is not int or type(last) is not int or not 1 <= first <= last:
        raise ValueError(f"案例原文锚点无效：{description}")


def read_case_records(raw):
    registry = json.loads(raw)
    if not isinstance(registry, dict) or not isinstance(registry.get("cases"), list):
        raise ValueError("案例清单缺少 cases 列表")
    seen = set()
    for case in registry["cases"]:
        if not isinstance(case, dict) or not isinstance(case.get("id"), str) or not case["id"].strip():
            raise ValueError("案例缺少编号")
        identifier = case["id"]
        if identifier in seen:
            raise ValueError(f"案例编号重复：{identifier}")
        seen.add(identifier)
        kind = case.get("kind")
        if (not isinstance(case.get("label"), str) or not case["label"].strip()
                or not isinstance(kind, str) or kind not in CASE_KINDS):
            raise ValueError(f"案例标题或证据类型无效：{identifier}")
        validate_anchor(case, identifier)
        data = case.get("data")
        if not isinstance(data, dict):
            raise ValueError(f"案例缺少结构化字段：{identifier}")
        aliases, usage = data.get("aliases"), data.get("reference_usage")
        if not isinstance(aliases, list) or any(not isinstance(alias, str) or not alias.strip() for alias in aliases):
            raise ValueError(f"案例检索别名无效：{identifier}")
        if not isinstance(usage, dict) or usage.get("automatic_s3") is not False:
            raise ValueError(f"案例必须明确登记为非自动 S3 参考：{identifier}")
        stages = usage.get("intended_stages")
        if not isinstance(stages, list) or any(
            not isinstance(stage, str) or stage not in CASE_REFERENCE_STAGES for stage in stages
        ):
            raise ValueError(f"案例参考阶段无效：{identifier}")
        references = data.get("references")
        if not isinstance(references, list):
            raise ValueError(f"案例缺少原文引用列表：{identifier}")
        for reference in references:
            validate_anchor(reference, identifier)
            if not isinstance(reference.get("role"), str) or not reference["role"].strip():
                raise ValueError(f"案例原文引用缺少作用说明：{identifier}")
    return registry["cases"]


def resolve_anchor(db, anchor):
    path, first, last = anchor["source_path"], anchor["first_line"], anchor["last_line"]
    source = db.execute(
        "SELECT s.node_id,n.skill,s.raw,n.data FROM sources s JOIN nodes n ON n.id=s.node_id WHERE s.path=?",
        (path,),
    ).fetchone()
    if not source:
        raise ValueError(f"案例引用未入库的原文：{path}:{first}-{last}")
    document, skill, raw, data = source
    lines = raw.decode("utf-8").splitlines(keepends=True)
    numbers = original_line_numbers(json.loads(data).get("original_ranges"), len(lines))
    selected = [line for number, line in zip(numbers, lines, strict=True) if first <= number <= last]
    if len(selected) != last - first + 1:
        raise ValueError(f"案例引用超出已入库的原文范围：{path}:{first}-{last}")
    blocks = frozenset(row[0] for row in db.execute(
        """SELECT node_id FROM spans
           WHERE document_id=? AND first_line<=? AND last_line>=? AND node_id IS NOT NULL""",
        (document, last, first),
    ))
    if not blocks:
        raise ValueError(f"案例引用未定位到原文知识块：{path}:{first}-{last}")
    return CaseAnchor(document, skill, "".join(selected), blocks)


def resolve_case(db, case):
    anchor = resolve_anchor(db, case)
    references = [resolve_anchor(db, record) for record in case["data"]["references"]]
    blocks = anchor.blocks.union(*(reference.blocks for reference in references))
    data = {**case["data"], "case_kind": case["kind"], "review_status": "source_reported"}
    return anchor, data, blocks


def add_case_entries(graph, raw):
    for case in read_case_records(raw):
        anchor, data, blocks = resolve_case(graph.connection, case)
        node = graph.node(
            f"case:{case['id']}", "case", case["label"], skill=anchor.skill, document=anchor.document,
            first=case["first_line"], last=case["last_line"], text=anchor.text, data=data,
        )
        graph.edge(anchor.document, "contains", node)
        for block in sorted(blocks):
            graph.edge(node, "case_evidence", block)


def verify_case_entries(db, raw):
    records = read_case_records(raw)
    nodes = {row[1]: row for row in db.execute(
        "SELECT id,key,label,document_id,skill,first_line,last_line,text,data FROM nodes WHERE kind='case'"
    )}
    if nodes.keys() != {f"case:{case['id']}" for case in records}:
        raise ValueError("图谱案例节点与案例清单不一致")
    for case in records:
        key = f"case:{case['id']}"
        node, _, label, document, skill, first, last, text, stored = nodes[key]
        anchor, data, blocks = resolve_case(db, case)
        if (label, document, skill, first, last, text, json.loads(stored)) != (
            case["label"], anchor.document, anchor.skill, case["first_line"], case["last_line"], anchor.text, data,
        ):
            raise ValueError(f"图谱案例字段或原文不一致：{key}")
        actual_blocks = {row[0] for row in db.execute(
            "SELECT object_id FROM edges WHERE subject_id=? AND predicate='case_evidence'", (node,),
        )}
        if actual_blocks != blocks:
            raise ValueError(f"图谱案例与原文知识块关联不一致：{key}")
    return {"source_cases_checked": len(nodes)}
