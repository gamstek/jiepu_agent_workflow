"""Build the full Skill source and rule graph as a reproducible SQLite file."""

import argparse
import ast
from collections import defaultdict
import hashlib
import json
from pathlib import Path, PurePosixPath
import posixpath
import re
import sqlite3
from urllib.parse import unquote, urlsplit

from case_entries import CASE_REGISTRY, add_case_entries
from channel_entries import CHANNEL_INDEX_SCHEMA, add_scaffold_channel_index
from knowledge_entries import KNOWLEDGE_SCHEMA
from reference_entries import REFERENCE_SCHEMA, add_reference_index
from source_parser import (
    BARE_DOC, MD_LINK, RULE_HEADING, RULE_MENTION, SCOPE_HEADING, label_of, markdown_blocks,
    normalize, roles_for, typed_mentions,
)
from source_scope import SCOPE_FILE, scoped_inventory


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SKILLS = ROOT / "jiepu_agent/skills"
POLICY = ROOT / "jiepu_agent/macfin/orchestration/llm/context_policy.py"
REGISTRY = ROOT / "jiepu_agent/macfin/orchestration/kg/scaffold_rule_kg.json"
DEFAULT_DATABASE = HERE / "skill-knowledge.sqlite"
SOURCE_EXTENSIONS = {".md", ".py"}
OBSERVED_COLUMN = re.compile(
    r"实测|观测|观察|标准品|相对强度|相对丰度|observed|measured|experimental|relative (?:intensity|abundance)|reference compound",
    re.I,
)
OBSERVATION_LABEL = re.compile(r"实测|观测|观察|标准品|observed|experimental", re.I)
VALUE = re.compile(r"[+-]?\d+(?:\.\d+)?")
CHAPTER_NUMBER = re.compile(r"^(\d+(?:\.\d+)+)(?:\s|[：:])")
SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE nodes (
    id INTEGER PRIMARY KEY,
    key TEXT UNIQUE NOT NULL,
    kind TEXT NOT NULL,
    label TEXT NOT NULL,
    skill TEXT,
    document_id INTEGER REFERENCES nodes(id),
    first_line INTEGER,
    last_line INTEGER,
    text TEXT NOT NULL,
    data TEXT NOT NULL,
    rule_code TEXT
);
CREATE TABLE edges (
    subject_id INTEGER NOT NULL REFERENCES nodes(id),
    predicate TEXT NOT NULL,
    object_id INTEGER NOT NULL REFERENCES nodes(id),
    PRIMARY KEY (subject_id, predicate, object_id)
);
CREATE TABLE sources (
    node_id INTEGER PRIMARY KEY REFERENCES nodes(id),
    path TEXT UNIQUE NOT NULL,
    format TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    line_count INTEGER NOT NULL,
    raw BLOB NOT NULL
);
CREATE TABLE spans (
    document_id INTEGER NOT NULL REFERENCES sources(node_id),
    first_line INTEGER NOT NULL,
    last_line INTEGER NOT NULL,
    form TEXT NOT NULL,
    node_id INTEGER REFERENCES nodes(id),
    text TEXT NOT NULL,
    PRIMARY KEY (document_id, first_line)
);
CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX nodes_by_rule ON nodes(rule_code, skill) WHERE rule_code IS NOT NULL;
CREATE INDEX nodes_by_kind ON nodes(kind, skill);
CREATE INDEX edges_by_object ON edges(object_id, predicate);
"""


def encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def inventory():
    packages = sorted(folder for folder in SKILLS.iterdir() if (folder / "SKILL.md").is_file())
    documents = sorted(
        (path for folder in packages for path in folder.rglob("*")
         if path.is_file() and path.suffix.lower() in SOURCE_EXTENSIONS),
        key=lambda path: path.as_posix(),
    )
    return packages, documents


def skill_policy(text):
    assignments = (item for item in ast.parse(text).body if isinstance(item, ast.Assign))
    value = next(item.value for item in assignments
                 if any(isinstance(target, ast.Name) and target.id == "SKILL_POLICY" for target in item.targets))
    return {ast.literal_eval(key): {field.arg: ast.literal_eval(field.value) for field in row.keywords}
            for key, row in zip(value.keys, value.values, strict=True)}


def source_role(path):
    if path.suffix == ".py":
        return "implementation_source"
    if path.name == "SKILL.md":
        return "skill_definition"
    if path.parent.name == "rules":
        return "rule_document"
    if path.parent.name in {"references", "figures", "chapters"}:
        return path.parent.name
    return "guide"


class Graph:
    def __init__(self, connection):
        self.connection = connection
        self.connection.executescript(SCHEMA + KNOWLEDGE_SCHEMA + CHANNEL_INDEX_SCHEMA + REFERENCE_SCHEMA)
        self.keys = {}
        self.documents = {}

    def node(self, key, kind, label, *, skill=None, document=None, first=None, last=None,
             text="", data=None, rule_code=None):
        if key in self.keys:
            return self.keys[key]
        cursor = self.connection.execute(
            """INSERT INTO nodes(key,kind,label,skill,document_id,first_line,last_line,text,data,rule_code)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (key, kind, label, skill, document, first, last, text, encoded(data or {}), rule_code),
        )
        self.keys[key] = cursor.lastrowid
        return cursor.lastrowid

    def edge(self, subject, predicate, target):
        self.connection.execute("INSERT OR IGNORE INTO edges VALUES (?,?,?)", (subject, predicate, target))

    def entity(self, kind, value):
        return self.node(f"{kind}:{value}", kind, value)

    def source(self, path, *, skill=None, role, raw=None, provenance=None):
        relative = path.relative_to(ROOT).as_posix()
        raw = path.read_bytes() if raw is None else raw
        text = raw.decode("utf-8")
        document = self.node(f"document:{relative}", "document", relative, skill=skill,
                             data={"path": relative, "role": role, **(provenance or {})})
        self.connection.execute("INSERT INTO sources VALUES (?,?,?,?,?,?)",
                                (document, relative, path.suffix.lstrip("."), hashlib.sha256(raw).hexdigest(),
                                 len(text.splitlines()), raw))
        self.documents[relative] = document
        return document, relative, text

    def span(self, document, start, end, form, text, node=None):
        self.connection.execute("INSERT INTO spans VALUES (?,?,?,?,?,?)", (document, start, end, form, node, text))

    def mentions(self, node, text):
        for kind, value in sorted(typed_mentions(text)):
            self.edge(node, "cites" if kind == "doi" else "mentions", self.entity(kind, value))

    def source_links(self, node, path, text):
        for link in sorted(set(MD_LINK.findall(text) + BARE_DOC.findall(text))):
            uri = urlsplit(link)
            if uri.scheme in ("http", "https"):
                self.edge(node, "links_to", self.entity("external_source", link))
            elif uri.path.lower().endswith((".md", ".py")):
                filename = unquote(uri.path).replace("\\", "/")
                target = posixpath.normpath(PurePosixPath(path).parent.joinpath(filename).as_posix())
                if target in self.documents:
                    self.edge(node, "links_to", self.documents[target])
                elif target.startswith("jiepu_agent/skills/") and (ROOT / target).is_file():
                    self.edge(node, "links_to_out_of_scope", self.entity("out_of_scope_source", target))
                elif filename == "fig-chXX.md":
                    folder = PurePosixPath(path).parent / "figures"
                    pattern = self.entity("source_pattern", str(folder / filename))
                    self.edge(node, "links_to_pattern", pattern)
                    for candidate, document in self.documents.items():
                        file = PurePosixPath(candidate)
                        if file.parent == folder and re.fullmatch(r"fig-ch\d+(?:-\d+)?\.md", file.name):
                            self.edge(pattern, "matches_document", document)
                else:
                    self.edge(node, "records_unresolved_link", self.entity("unresolved_source_link", f"{path} → {link}"))


class MarkdownIndex:
    def __init__(self, graph):
        self.graph = graph
        self.headings = defaultdict(list)
        self.by_rule = defaultdict(list)
        self.by_chapter = defaultdict(list)
        self.rule_mentions = []

    def annotate(self, node, skill, path, block_text, rule_code=None):
        self.graph.mentions(node, block_text)
        self.graph.source_links(node, path, block_text)
        for match in RULE_MENTION.finditer(block_text):
            code = match[1] or match[2]
            if code.isdigit() and re.search(r"[A-Z][A-Z0-9-]*-\d+[a-zA-Z]?\s*$", block_text[:match.start()]):
                # "MA-1 规则 4" refers to a clause inside MA-1.
                # The MA-1 reference and the exact clause wording already survive.
                continue
            if code != rule_code:
                self.rule_mentions.append((node, skill, path, code, bool(match[1])))

    def add_document(self, document, relative, text, skill, source):
        lines = text.splitlines(keepends=True)
        numbers = source.line_numbers(len(lines))
        stack = []
        table = None
        columns = []
        for block in markdown_blocks(lines):
            start, end = numbers[block.start], numbers[block.end - 1]
            excerpt = "".join(lines[block.start:block.end])
            if block.kind != "table_row":
                table = None
            if block.kind in {"blank", "separator"}:
                self.graph.span(document, start, end, block.kind, excerpt)
                continue

            title = block.fields.get("title")
            rule_code = None
            fields = dict(block.fields, source_form=block.kind)
            if title is not None:
                level = block.fields["level"]
                while stack and stack[-1][0] >= level:
                    _, parent, _ = stack.pop()
                    self.graph.connection.execute(
                        "UPDATE nodes SET last_line=? WHERE id=?", (numbers[block.start - 1], parent))
                rule = RULE_HEADING.match(re.sub(r"^(?:【(?:编码|参考)】|\[(?:可编码|参考性)\])\s*", "", title))
                rule_code = (rule["explicit"] or rule["symbol"]) if rule else None
                kind = "rule" if rule_code else "section"
                label = title
                roles = roles_for(excerpt, title=title)
                source_roles = roles
                fields["original_heading"] = title
                if not rule_code and SCOPE_HEADING.match(title):
                    fields["scope_heading"] = True
                if rule_code:
                    fields["review_status"] = "source_extracted"
            else:
                label = label_of(excerpt)
                source_roles = roles_for(excerpt, label)
                roles = roles_for(excerpt, label, stack[-1][2] if stack else "")
                if block.kind in {"code_fence", "frontmatter"}:
                    roles = source_roles = []
                kind = "observation" if OBSERVATION_LABEL.search(label) else "statement"
                if block.kind == "table":
                    kind, columns = "table", block.fields["columns"]
                    label = " / ".join(columns)
                    fields["column_roles"] = []
                    for column in columns:
                        column_roles = set(roles_for("", column))
                        if OBSERVED_COLUMN.search(column):
                            column_roles.add("observation")
                        fields["column_roles"].append(sorted(column_roles))
                elif block.kind == "table_row":
                    cells = block.fields["cells"]
                    kind = "observation" if any(OBSERVED_COLUMN.search(c) for c in columns) else "table_row"
                    label = next((cell for cell in cells if cell), "表格行")
                    fields["columns"] = columns
                    fields["column_count_matches"] = len(cells) == len(columns)
                elif block.kind == "code_fence":
                    kind = "code_block"
                elif block.kind == "frontmatter":
                    kind = "frontmatter"
                if not label:
                    label = excerpt.strip().splitlines()[0][:120]

            fields.update(roles=roles, source_roles=source_roles)
            node = self.graph.node(f"{relative}#L{start}", kind, label, skill=skill, document=document,
                                   first=start, last=end, text=excerpt, data=fields, rule_code=rule_code)
            self.graph.span(document, start, end, block.kind, excerpt, node)
            parent = stack[-1][1] if stack else document
            if block.kind == "table_row" and table is not None:
                self.graph.edge(table, "has_row", node)
            else:
                self.graph.edge(parent, "contains", node)
            for role in roles:
                self.graph.edge(parent, f"has_{role}", node)
            if block.kind == "table":
                table = node
            if block.kind == "table_row" and fields["column_count_matches"]:
                self.attach_table_fields(node, columns, block.fields["cells"])
            if block.kind != "code_fence":
                self.annotate(node, skill, relative, excerpt, rule_code)
            if title is not None:
                self.headings[relative].append((title, node))
                stack.append((block.fields["level"], node, title))
                chapter_number = CHAPTER_NUMBER.match(title)
                if "/chapters/" in relative and chapter_number:
                    self.by_chapter[(skill, chapter_number[1])].append(node)
            if rule_code:
                self.by_rule[rule_code].append((skill, relative, node))

        for _, node, _ in stack:
            self.graph.connection.execute("UPDATE nodes SET last_line=? WHERE id=?", (numbers[-1], node))

    def attach_table_fields(self, node, columns, cells):
        for column, value in zip(columns, cells):
            number = normalize(value).strip(" *\x60")
            title = normalize(column)
            if not VALUE.fullmatch(number):
                continue
            if re.search(r"\bm\s*/\s*z\b", title, re.I) and not re.search(r"误差|差值|error", title, re.I):
                self.graph.edge(node, "reports_value", self.graph.entity("mz", number.lstrip("+")))
            if re.search(r"丢失|损失|neutral loss|Δm", title, re.I):
                self.graph.edge(node, "reports_value", self.graph.entity("neutral_loss_da", number.lstrip("+-")))

    def bind_rule_references(self):
        for node, skill, path, code, explicit in sorted(set(self.rule_mentions)):
            matches = self.by_rule.get(code, [])
            local = [candidate for candidate in matches if candidate[1] == path]
            same_skill = [candidate for candidate in matches if candidate[0] == skill]
            possible = local or same_skill or matches
            if len(possible) == 1:
                target = possible[0][2]
                if node != target:
                    self.graph.edge(node, "references_rule", target)
            elif not possible and len(chapter := self.by_chapter.get((skill, code), [])) == 1:
                self.graph.edge(node, "references_section", chapter[0])
            elif explicit or possible:
                reference = self.graph.node(
                    f"rule-reference:{skill}:{code}", "unresolved_rule_reference", code, skill=skill,
                    data={"basis": "same_document_then_same_skill_then_unique_library_match"},
                )
                self.graph.edge(node, "references_unresolved_rule", reference)
                for _, _, target in possible:
                    self.graph.edge(reference, "possible_target", target)


def add_python_data(graph, document, relative, text, skill, source):
    offset = 0
    lines = text.splitlines(keepends=True)
    for literal in source.literals:
        first, last = literal.first_line, literal.last_line
        end = offset + last - first + 1
        excerpt = "".join(lines[offset:end])
        node = graph.node(f"{relative}#L{first}:{literal.name}", "data_record", literal.name,
                          skill=skill, document=document, first=first, last=last, text=excerpt,
                          data={"value": literal.value, "review_status": "source_extracted"})
        graph.edge(document, "defines", node)
        graph.span(document, first, last, "python_literal", excerpt, node)
        graph.mentions(node, excerpt)
        offset = end


def add_curated_rules(graph, index, document, text):
    graph.span(document, 1, len(text.splitlines()), "json", text)
    book = json.loads(text.lstrip("\ufeff"))
    publications = {
        name: graph.node(f"curated-publication:{name}", "publication", record["doi"], document=document,
                         text=encoded(record), data={**record, "review_status": "curated",
                                                    "json_pointer": f"/publications/{name}"})
        for name, record in book["publications"].items()
    }
    for publication in publications.values():
        graph.edge(document, "contains", publication)
    observations = {
        name: graph.node(f"curated-observation:{name}", "observation", name, document=document,
                         text=encoded(record), data={**record, "review_status": "curated",
                                                    "json_pointer": f"/observations/{name}"})
        for name, record in book["observations"].items()
    }
    for name, record in book["observations"].items():
        graph.edge(document, "contains", observations[name])
        graph.edge(observations[name], "documented_in", publications[record["publication_id"]])
        graph.mentions(observations[name], encoded(record))

    rule_nodes = {}
    section_targets = {}
    for section_id, section in book["sections"].items():
        source = book["sources"][section["source_id"]]
        path = source["path"]
        source_node = graph.documents[path]
        prefix = section["heading_prefix"]
        if prefix is None:
            section_targets[section_id] = source_node
        else:
            matches = [node for title, node in index.headings[path] if title.startswith(prefix)]
            if len(matches) != 1:
                raise ValueError(f"已核对规则的原文无法定位：{path} / {prefix}")
            section_targets[section_id] = matches[0]
        graph.edge(section_targets[section_id], "documented_in", publications[source["publication_id"]])

    for name, record in book["rules"].items():
        path = book["sources"][book["sections"][name]["source_id"]]["path"]
        skill = PurePosixPath(path).parts[2]
        node = graph.node(f"curated-rule:{name}", "curated_rule", record["title"], skill=skill, document=document,
                          text=encoded(record), rule_code=name,
                          data={**record, "review_status": "curated", "json_pointer": f"/rules/{name}"})
        rule_nodes[name] = node
        graph.edge(document, "contains", node)
        graph.edge(node, "structured_version_of", section_targets[name])
        for section_id in record["source_sections"]:
            graph.edge(node, "derived_from", section_targets[section_id])
        for link in record.get("related_sections", []):
            graph.edge(node, link["relation"], section_targets[link["section_id"]])
        for link in record["observation_links"]:
            graph.edge(node, link["relation"], observations[link["observation_id"]])
        for field, values in record["scope"].items():
            for value in values:
                graph.edge(node, f"applies_to_{field}", graph.entity(field, value))
        diagnostic = record.get("diagnostic_ion")
        if diagnostic:
            graph.edge(node, "diagnostic_formula", graph.entity("formula", diagnostic["ion_formula"]))
            graph.edge(node, "diagnostic_mz", graph.entity("mz", diagnostic["theoretical_mz"]))
        for loss in record.get("neutral_losses", ()):
            graph.edge(node, "has_neutral_loss", graph.entity("neutral_loss_da", loss["theoretical_da"]))
    for name, record in book["rules"].items():
        for link in record["related_rules"]:
            graph.edge(rule_nodes[name], link["relation"], rule_nodes[link["rule_id"]])
    add_scaffold_channel_index(graph.connection, book)


def build(connection):
    graph = Graph(connection)
    packages, sources, scope = scoped_inventory(SKILLS)
    policies = skill_policy(POLICY.read_text(encoding="utf-8-sig"))
    skills = {}
    for folder in packages:
        policy = policies.get(folder.name, {})
        stages = policy.get("stages", "").split()
        node = graph.node(f"skill:{folder.name}", "skill", folder.name, skill=folder.name, data=policy)
        skills[folder.name] = node
        for stage in stages:
            graph.edge(node, "eligible_in", graph.entity("stage", stage))

    registered = []
    for source in sources:
        path = source.path
        skill = path.relative_to(SKILLS).parts[0]
        role = source_role(path) if skill in skills else "case_evidence_source"
        doc, relative, text = graph.source(path, skill=skill, role=role,
                                           raw=source.raw, provenance=source.provenance)
        if skill in skills:
            graph.edge(skills[skill], "has_document", doc)
        registered.append((source, doc, relative, text, skill))
    index = MarkdownIndex(graph)
    for source, doc, relative, text, skill in registered:
        if source.path.suffix == ".md":
            index.add_document(doc, relative, text, skill, source)
        else:
            add_python_data(graph, doc, relative, text, skill, source)
    index.bind_rule_references()
    curated, relative, text = graph.source(REGISTRY, role="curated_registry")
    add_curated_rules(graph, index, curated, text)
    case_source, case_relative, case_text = graph.source(CASE_REGISTRY, role="case_registry")
    graph.span(case_source, 1, len(case_text.splitlines()), "json", case_text)
    add_case_entries(graph, case_text)
    add_reference_index(connection)
    connection.executemany("INSERT INTO metadata VALUES (?,?)", (
        ("schema_version", "3"),
        ("source_scope", encoded({
            "domain": scope["domain"],
            "root": SKILLS.relative_to(ROOT).as_posix(),
            "scope_file": SCOPE_FILE.relative_to(ROOT).as_posix(),
            "scope_sha256": hashlib.sha256(SCOPE_FILE.read_bytes()).hexdigest(),
            "routing_source": POLICY.relative_to(ROOT).as_posix(),
            "supplementary_sources": [relative, case_relative],
            "dedicated_skill_count": len(scope["dedicated_skill_markdown"]),
            "mixed_skill_count": len(scope["mixed_skill_sources"]),
            "case_source_skill_count": len(scope.get("case_source_excerpts", {})),
        })),
    ))
    connection.commit()


def main():
    parser = argparse.ArgumentParser(description="构建全量 Skill 的 SQLite 知识图谱")
    parser.add_argument("--output", type=Path, default=DEFAULT_DATABASE)
    output = parser.parse_args().output.resolve()
    if output.exists():
        parser.error("请指定一个新的输出文件")
    with sqlite3.connect(":memory:") as memory:
        build(memory)
        if memory.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("图谱中存在无效引用")
        with output.open("xb"):
            pass
        with sqlite3.connect(output) as target:
            memory.backup(target)
    print(output)


if __name__ == "__main__":
    main()
