"""Inspect, verify and query the scoped Skill knowledge graph."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3

from build_kg import DEFAULT_DATABASE, REGISTRY, POLICY, ROOT, SKILLS, encoded, inventory, skill_policy
from case_entries import CASE_REGISTRY, verify_case_entries
from channel_entries import verify_scaffold_channel_index
from knowledge_entries import STAGE_MATCH, TERM_MATCH, entries, entry, knowledge_counts, verify_knowledge
from reference_entries import verify_reference_index
from source_scope import SCOPE_FILE, original_line_numbers, scoped_inventory, select_source


NUMBERED_RULE = re.compile(r"^ {0,3}#{1,6}\s+(?:规则|Rule)\s*[:：]?\s*"
                           r"([A-Z][A-Z0-9-]*-\d+[a-zA-Z]?|\d+(?:\.\d+)*[a-zA-Z]?)(?=[\s：:（(、，\-—]|$)")
RULE_FIELDS = {"has_condition", "has_exception", "has_claim", "has_signal", "has_provenance", "has_interpretation"}
ENTRY_VERSIONS = {"2", "3"}


def schema_version(db):
    return db.execute("SELECT value FROM metadata WHERE key='schema_version'").fetchone()[0]


def summarize(db):
    count = lambda sql: db.execute(sql).fetchone()[0]
    version = schema_version(db)
    result = {
        "schema_version": version,
        "skill_packages": count("SELECT count(*) FROM nodes WHERE kind='skill'"),
        "s3_eligible_packages": count("SELECT count(*) FROM edges e JOIN nodes n ON n.id=e.object_id "
                                      "WHERE e.predicate='eligible_in' AND n.label='S3'"),
        "skill_markdown_files": count("SELECT count(*) FROM sources s JOIN nodes n ON n.id=s.node_id "
                                      "WHERE s.format='md' AND n.skill IS NOT NULL"),
        "skill_python_source_files": count("SELECT count(*) FROM sources s JOIN nodes n ON n.id=s.node_id "
                                           "WHERE s.format='py' AND n.skill IS NOT NULL"),
        "source_documents": count("SELECT count(*) FROM sources"),
        "numbered_rule_entries": count("SELECT count(*) FROM nodes WHERE kind='rule'"),
        "curated_rule_entries": count("SELECT count(*) FROM nodes WHERE kind='curated_rule'"),
        "curated_observation_entries": count("SELECT count(*) FROM nodes WHERE key LIKE 'curated-observation:%'"),
        "tables": count("SELECT count(*) FROM nodes WHERE kind='table'"),
        "table_rows": count("SELECT count(*) FROM spans WHERE form='table_row'"),
        "nodes": count("SELECT count(*) FROM nodes"),
        "edges": count("SELECT count(*) FROM edges"),
        "source_bytes": count("SELECT sum(length(raw)) FROM sources"),
        "node_kinds": dict(db.execute("SELECT kind,count(*) FROM nodes GROUP BY kind ORDER BY kind")),
        "relationship_kinds": dict(db.execute("SELECT predicate,count(*) FROM edges GROUP BY predicate ORDER BY predicate")),
    }
    if version in ENTRY_VERSIONS:
        result.update(knowledge_counts(db))
    if version == "3":
        result["source_scope"] = json.loads(db.execute(
            "SELECT value FROM metadata WHERE key='source_scope'").fetchone()[0])
        result["excerpt_documents"] = count(
            "SELECT count(*) FROM nodes WHERE kind='document' AND json_extract(data,'$.original_ranges') IS NOT NULL")
        result["source_case_entries"] = count("SELECT count(*) FROM nodes WHERE kind='case'")
    return result


def source_range(db, row):
    document = row["document_id"] or (row["id"] if row["kind"] == "document" else None)
    if document is None:
        return None
    source = db.execute(
        "SELECT s.path,s.raw,n.data FROM sources s JOIN nodes n ON n.id=s.node_id WHERE s.node_id=?",
        (document,),
    ).fetchone()
    if source is None:
        return None
    original = source["raw"].decode("utf-8")
    first, last = row["first_line"], row["last_line"]
    result = dict(path=source["path"], first_line=first, last_line=last)
    ranges = json.loads(source["data"]).get("original_ranges")
    if ranges:
        result["original_ranges"] = ranges if first is None else [
            [max(start, first), min(end, last)] for start, end in ranges if start <= last and end >= first
        ]
    if first is not None:
        lines = original.splitlines(keepends=True)
        if ranges:
            numbers = original_line_numbers(ranges, len(lines))
            result["text"] = "".join(line for number, line in zip(numbers, lines, strict=True) if first <= number <= last)
        else:
            result["text"] = "".join(lines[first - 1:last])
    else:
        result["text"] = original if row["kind"] == "document" else row["text"]
    return result


def describe(db, node, *, raw=False):
    result = dict(node)
    result["data"] = json.loads(result["data"])
    result["source"] = source_range(db, node)
    if result["source"] and not raw:
        result["source"].pop("text")
    neighbors = db.execute(
        """SELECT e.predicate,n.id,n.key,n.kind,n.label,n.skill,n.document_id,n.first_line,n.last_line,n.text,n.data
           FROM edges e JOIN nodes n ON n.id=e.object_id WHERE e.subject_id=?
           ORDER BY n.first_line NULLS LAST,e.predicate,n.id""",
        (node["id"],),
    )
    result["relations"] = [dict(row) for row in neighbors]
    for neighbor in result["relations"]:
        neighbor["data"] = json.loads(neighbor["data"])
        neighbor["source"] = source_range(db, neighbor)
        if neighbor["source"] and not raw:
            neighbor["source"].pop("text")
        if not raw and neighbor["kind"] != "observation" and neighbor["predicate"] not in RULE_FIELDS:
            neighbor.pop("text")
    return result


def lookup_rule(db, code, skill=None, *, raw=False):
    rows = db.execute("""SELECT * FROM nodes WHERE rule_code=? COLLATE NOCASE AND (? IS NULL OR skill=?)
                         ORDER BY CASE kind WHEN 'curated_rule' THEN 0 ELSE 1 END,skill,id""",
                      (code, skill, skill)).fetchall()
    return [describe(db, row, raw=raw) for row in rows]


def search(db, term, *, kind=None, skill=None, stage=None, limit=30):
    return [dict(row) for row in db.execute(
        f"""SELECT n.key,n.kind,n.label,n.rule_code,n.skill,s.path,n.first_line,n.last_line
           FROM nodes n LEFT JOIN sources s ON n.document_id=s.node_id
           WHERE {TERM_MATCH}
             AND (:kind IS NULL OR n.kind=:kind) AND (:skill IS NULL OR n.skill=:skill)
             AND {STAGE_MATCH}
           ORDER BY CASE WHEN n.label=:term THEN 0 WHEN n.kind='curated_rule' THEN 1 WHEN n.kind='rule' THEN 2
             ELSE 3 END,n.id LIMIT :limit""",
        dict(term=term, kind=kind, skill=skill, stage=stage, limit=limit),
    )]


def verify(db):
    if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("图谱数据库完整性校验失败")
    version = schema_version(db)
    supplementary = [REGISTRY]
    if version == "3":
        packages, inputs, scope = scoped_inventory(SKILLS)
        header = json.loads(db.execute("SELECT value FROM metadata WHERE key='source_scope'").fetchone()[0])
        if header["scope_sha256"] != sha256(SCOPE_FILE.read_bytes()).hexdigest() or header["domain"] != scope["domain"]:
            raise ValueError("图谱范围与当前入库清单不一致")
        if "case_source_excerpts" in scope or "case_source_skill_count" in header:
            supplementary.append(CASE_REGISTRY)
            if header.get("case_source_skill_count") != len(scope.get("case_source_excerpts", {})):
                raise ValueError("图谱案例节选范围与当前入库清单不一致")
        if header["supplementary_sources"] != [path.relative_to(ROOT).as_posix() for path in supplementary]:
            raise ValueError("图谱补充来源与当前入库清单不一致")
    else:
        packages, paths = inventory()
        inputs = [select_source(path) for path in [*paths, POLICY]]
    expected = {
        item.path.relative_to(ROOT).as_posix(): item
        for item in [*inputs, *(select_source(path) for path in supplementary)]
    }
    actual = {row[0] for row in db.execute("SELECT path FROM sources")}
    if actual != expected.keys():
        raise ValueError(f"入库文件范围与技能库不一致：{sorted(expected.keys() ^ actual)}")
    expected_packages = {folder.name for folder in packages}
    actual_packages = {row[0] for row in db.execute("SELECT label FROM nodes WHERE kind='skill'")}
    if actual_packages != expected_packages:
        raise ValueError(f"图谱 Skill 范围与清单不一致：{sorted(actual_packages ^ expected_packages)}")
    numbered, verified_by_package = 0, Counter()
    excerpts = []
    for document in db.execute("SELECT * FROM sources ORDER BY path"):
        raw = document["raw"]
        selection = expected[document["path"]]
        if raw != selection.raw or sha256(raw).hexdigest() != document["sha256"]:
            raise ValueError(f"图谱与当前原文内容不一致：{document['path']}")
        if selection.provenance:
            node_data = json.loads(db.execute("SELECT data FROM nodes WHERE id=?", (document["node_id"],)).fetchone()[0])
            if any(node_data.get(key) != value for key, value in selection.provenance.items()):
                raise ValueError(f"原文节选坐标不一致：{document['path']}")
            excerpts.append({"path": document["path"], **selection.provenance})
        numbers = selection.line_numbers(document["line_count"])
        cursor = 0
        segments = []
        for span in db.execute("SELECT * FROM spans WHERE document_id=? ORDER BY first_line", (document["node_id"],)):
            text = span["text"]
            end = cursor + len(text.splitlines())
            if not cursor < end <= len(numbers) or (span["first_line"], span["last_line"]) != (
                numbers[cursor], numbers[end - 1]
            ):
                raise ValueError(f"原始片段范围与选取范围不一致：{document['path']}:{span['first_line']}")
            cursor = end
            segments.append(text)
            match = NUMBERED_RULE.match(text) if span["form"] == "heading" else None
            if match:
                rule = db.execute("SELECT kind,rule_code FROM nodes WHERE id=?", (span["node_id"],)).fetchone()
                if not rule or (rule["kind"], rule["rule_code"]) != ("rule", match[1]):
                    raise ValueError(f"编号规则未形成对应节点：{document['path']}:{span['first_line']}")
                numbered += 1
        if cursor != len(numbers) or cursor != document["line_count"] or "".join(segments).encode("utf-8") != raw:
            raise ValueError(f"片段无法逐字节还原标题与正文：{document['path']}")
        for literal in selection.literals:
            row = db.execute(
                """SELECT label,kind,json_extract(data,'$.value') AS value FROM nodes
                   WHERE key=? AND document_id=?""",
                (f"{document['path']}#L{literal.first_line}:{literal.name}", document["node_id"]),
            ).fetchone()
            expected_value = json.loads(encoded(literal.value))
            stored_value = row["value"] if row else None
            if isinstance(expected_value, (list, dict)) and stored_value is not None:
                stored_value = json.loads(stored_value)
            if not row or (row["label"], row["kind"], stored_value) != (literal.name, "data_record", expected_value):
                raise ValueError(f"黄酮数据字面量不一致：{document['path']}:{literal.first_line}")
        if document["path"].startswith("jiepu_agent/skills/"):
            verified_by_package[document["path"].split("/")[2]] += 1

    declared = skill_policy(POLICY.read_text(encoding="utf-8-sig"))
    for row in db.execute("SELECT id,label FROM nodes WHERE kind='skill'"):
        actual_stages = [n[0] for n in db.execute(
            "SELECT n.label FROM edges e JOIN nodes n ON e.object_id=n.id "
            "WHERE e.subject_id=? AND e.predicate='eligible_in' ORDER BY n.label", (row["id"],))]
        if actual_stages != sorted(declared.get(row["label"], {}).get("stages", "").split()):
            raise ValueError(f"Skill 阶段范围不一致：{row['label']}")

    counts = summarize(db)
    if counts["table_rows"] != counts["relationship_kinds"].get("has_row", 0):
        raise ValueError("发现无法追溯到对应表头的数据行")
    seed = json.loads(REGISTRY.read_bytes())
    for code, rule in seed["rules"].items():
        curated, = [row for row in lookup_rule(db, code) if row["kind"] == "curated_rule"]
        if any(curated["data"].get(key) != value for key, value in rule.items()):
            raise ValueError(f"已审规则字段不一致：{code}")
        links = {(edge["predicate"], edge["key"]) for edge in curated["relations"]}
        if any((link["relation"], f"curated-observation:{link['observation_id']}") not in links
               for link in rule["observation_links"]):
            raise ValueError(f"已审规则的观测关联不完整：{code}")

    counts.update(
        verification="passed",
        byte_exact_sources=len(expected) - len(excerpts),
        declared_numbered_headings_checked=numbered,
        verified_files_by_skill=dict(sorted(verified_by_package.items())),
        unaligned_original_table_rows=[dict(row) for row in db.execute(
            """SELECT s.path,n.first_line,n.text FROM nodes n JOIN sources s ON s.node_id=n.document_id
               WHERE json_extract(n.data,'$.column_count_matches')=0 ORDER BY s.path,n.first_line""")],
        unresolved_original_references=[dict(row) for row in db.execute(
            "SELECT kind,label FROM nodes WHERE kind LIKE 'unresolved_%' ORDER BY kind,label")],
    )
    if version == "3":
        counts.update(verify_reference_index(db))
        counts.update(
            byte_exact_source_excerpts=len(excerpts),
            verified_source_excerpts=excerpts,
            excluded_skill_packages=scope["excluded_skill_packages"],
        )
    if version in ENTRY_VERSIONS:
        counts.update(verify_knowledge(db))
    if CASE_REGISTRY in supplementary:
        registry = expected[CASE_REGISTRY.relative_to(ROOT).as_posix()]
        counts.update(verify_case_entries(db, registry.raw))
    if db.execute("""SELECT 1 FROM metadata WHERE key='scaffold_channel_index_version'
                     UNION ALL SELECT 1 FROM sqlite_master WHERE type='table' AND name='scaffold_channels'""").fetchone():
        counts.update(verify_scaffold_channel_index(db, seed))
    return counts


def main():
    parser = argparse.ArgumentParser(description="检查和查询项目 Skill 知识图谱")
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("summary")
    commands.add_parser("verify")
    rule = commands.add_parser("rule")
    rule.add_argument("code")
    rule.add_argument("--skill")
    rule.add_argument("--raw", action="store_true")
    show = commands.add_parser("show")
    show.add_argument("key")
    show.add_argument("--raw", action="store_true")
    find = commands.add_parser("search")
    find.add_argument("term")
    find.add_argument("--kind")
    find.add_argument("--skill")
    find.add_argument("--stage", choices=("S1", "S2", "S3", "R", "S4", "S5", "S6"))
    find.add_argument("--limit", type=int, default=30)
    knowledge = commands.add_parser("entry")
    knowledge.add_argument("identifier", help="原文节点键、规则编号或 case:<id>")
    catalog = commands.add_parser("entries")
    catalog.add_argument("--kind")
    catalog.add_argument("--skill")
    catalog.add_argument("--stage", choices=("S1", "S2", "S3", "R", "S4", "S5", "S6"))
    catalog.add_argument("--text")
    catalog.add_argument("--limit", type=int, default=30)
    args = parser.parse_args()
    uri = args.database.resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as db:
        db.row_factory = sqlite3.Row
        if args.command == "summary":
            result = summarize(db)
        elif args.command == "verify":
            result = verify(db)
        elif args.command == "rule":
            result = lookup_rule(db, args.code, args.skill, raw=args.raw)
        elif args.command == "search":
            if args.limit < 1:
                parser.error("--limit 必须为正整数")
            result = search(db, args.term, kind=args.kind, skill=args.skill, stage=args.stage, limit=args.limit)
        elif args.command in {"entry", "entries"}:
            if schema_version(db) not in ENTRY_VERSIONS:
                parser.error("知识条目查询需要第 2 版或更新的图谱")
            if args.command == "entry":
                result = entry(db, args.identifier)
                if not result:
                    parser.error("图谱中没有该知识条目")
            else:
                if args.limit < 1:
                    parser.error("--limit 必须为正整数")
                result = entries(db, kind=args.kind, skill=args.skill, stage=args.stage, term=args.text, limit=args.limit)
        else:
            row = db.execute("SELECT * FROM nodes WHERE key=?", (args.key,)).fetchone()
            if row is None:
                parser.error("图谱中没有该编号")
            result = describe(db, row, raw=args.raw)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
