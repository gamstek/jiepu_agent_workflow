"""Expose source-backed knowledge entries and keep their evidence scope explicit."""

import json

from case_entries import resolve_anchor


KNOWLEDGE_SCHEMA = """
CREATE VIEW knowledge_entries AS
SELECT n.id AS node_id,
       CASE WHEN n.kind='rule' THEN 'numbered_rule'
            WHEN n.kind='section' AND (
                json_extract(n.data,'$.scope_heading')=1
                OR EXISTS (
                    SELECT 1 FROM json_each(n.data,'$.roles')
                    WHERE value IN ('condition','exception','claim','signal','interpretation','implementation'))
                OR EXISTS (
                    SELECT 1 FROM edges e JOIN nodes child ON child.id=e.object_id
                    CROSS JOIN json_each(child.data,'$.source_roles') r
                    WHERE e.subject_id=n.id AND e.predicate='contains' AND child.kind NOT IN ('section','rule')
                      AND r.value IN ('condition','exception','claim','signal','interpretation','implementation'))
            ) THEN 'unnumbered_guidance'
            ELSE n.kind END AS entry_kind,
       COALESCE(json_extract(n.data,'$.review_status'), 'source_extracted') AS review_status
FROM nodes n
WHERE n.kind IN (
    'document','rule','curated_rule','section','table','observation','table_row','python_item','publication','data_record',
    'case');

CREATE VIEW knowledge_members AS
SELECT e.subject_id AS entry_id, e.object_id AS member_id
FROM edges e
WHERE e.predicate IN ('contains','has_row','defines');

CREATE VIEW knowledge_fields AS
SELECT m.entry_id,m.member_id,r.value AS role
FROM knowledge_members m JOIN nodes n ON n.id=m.member_id
CROSS JOIN json_each(n.data,'$.source_roles') r
UNION ALL
SELECT m.entry_id,m.member_id,
       CASE WHEN n.kind='statement' THEN 'source_text' ELSE n.kind END AS role
FROM knowledge_members m JOIN nodes n ON n.id=m.member_id
WHERE (n.kind<>'statement' OR COALESCE(json_array_length(n.data,'$.source_roles'),0)=0)
  AND NOT EXISTS (SELECT 1 FROM json_each(n.data,'$.source_roles') WHERE value=n.kind);
"""

ENTRY_SELECT = """
SELECT n.key,n.kind,k.entry_kind,k.review_status,n.label,n.rule_code,n.skill,
       s.path,n.first_line,n.last_line, json_extract(source.data,'$.original_ranges') IS NOT NULL AS source_is_excerpt
FROM knowledge_entries k JOIN nodes n ON n.id=k.node_id
JOIN sources s ON s.node_id=COALESCE(n.document_id,n.id)
JOIN nodes source ON source.id=s.node_id
"""

TERM_MATCH = """
    (instr(lower(n.label),lower(:term))>0 OR
     CASE WHEN n.kind='case' THEN
         instr(lower(n.key),lower(:term))>0 OR EXISTS (
             SELECT 1 FROM json_each(n.data,'$.aliases') WHERE instr(lower(value),lower(:term))>0)
     ELSE instr(lower(n.text),lower(:term))>0 END)
"""

STAGE_MATCH = """
    (:stage IS NULL OR
     CASE WHEN n.kind='case' THEN EXISTS (
         SELECT 1 FROM json_each(n.data,'$.reference_usage.intended_stages') WHERE value=:stage)
     ELSE EXISTS (
         SELECT 1 FROM nodes p JOIN edges e ON e.subject_id=p.id JOIN nodes st ON st.id=e.object_id
         WHERE p.key='skill:' || n.skill AND e.predicate='eligible_in' AND st.label=:stage) END)
"""

MEMBER_SELECT = """
SELECT n.id,n.key,n.kind,n.label,n.text,n.data,s.path,n.first_line,COALESCE(sp.last_line,n.last_line) AS last_line,
       p.id AS owner_id,p.key AS owner_key,p.kind AS owner_kind,
       (SELECT json_group_array(f.role) FROM knowledge_fields f
        WHERE f.entry_id=m.entry_id AND f.member_id=m.member_id) AS roles,
       (SELECT json_group_array(json_object('relation',e.predicate,'key',target.key))
        FROM edges e JOIN nodes target ON target.id=e.object_id
        WHERE e.subject_id=n.id AND e.predicate IN (
            'cites','documented_in','links_to','links_to_out_of_scope','references_rule','references_section','reports_value'
        )) AS links
"""

MEMBER_JOINS = """
JOIN nodes p ON p.id=m.entry_id
JOIN nodes n ON n.id=m.member_id
JOIN sources s ON s.node_id=n.document_id
LEFT JOIN spans sp ON sp.document_id=n.document_id AND sp.first_line=n.first_line AND sp.node_id=n.id
"""


def entries(db, *, kind=None, skill=None, stage=None, term=None, limit=30):
    return [dict(row) for row in db.execute(
        ENTRY_SELECT + f"""
        WHERE (:kind IS NULL OR k.entry_kind=:kind)
          AND (:skill IS NULL OR n.skill=:skill)
          AND (:term IS NULL OR {TERM_MATCH})
          AND {STAGE_MATCH}
        ORDER BY s.path,n.first_line NULLS FIRST,n.id LIMIT :limit
        """,
        dict(kind=kind, skill=skill, term=term, stage=stage, limit=limit),
    )]


def field_record(row, origin):
    return {
        "key": row["key"],
        "kind": row["kind"],
        "label": row["label"],
        "owner_key": row["owner_key"],
        "origin": origin,
        "roles": sorted(json.loads(row["roles"])),
        "source": {"path": row["path"], "first_line": row["first_line"], "last_line": row["last_line"]},
        "text": row["text"],
        "data": json.loads(row["data"]),
        "links": json.loads(row["links"]),
    }


def local_fields(db, node_id):
    rows = db.execute(
        """
        WITH RECURSIVE branch(node_id) AS (
            SELECT ?
            UNION ALL
            SELECT m.member_id FROM branch b JOIN knowledge_members m ON m.entry_id=b.node_id
            JOIN nodes n ON n.id=m.member_id WHERE n.kind IN ('section','table')
        )
        """ + MEMBER_SELECT + """
        FROM branch b JOIN knowledge_members m ON m.entry_id=b.node_id
        """ + MEMBER_JOINS + """
        ORDER BY n.first_line NULLS LAST,n.id
        """,
        (node_id,),
    )
    return [field_record(row, "entry" if row["owner_id"] == node_id else
                         "table" if row["owner_kind"] == "table" else "nested_section")
            for row in rows if row["kind"] not in {"rule", "curated_rule"}]


def source_context(db, node_id):
    rows = db.execute(
        """
        WITH RECURSIVE ancestors(node_id) AS (
            SELECT entry_id FROM knowledge_members WHERE member_id=:node_id
            UNION ALL
            SELECT m.entry_id FROM ancestors a JOIN knowledge_members m ON m.member_id=a.node_id
        )
        """ + MEMBER_SELECT + """
        FROM ancestors a JOIN knowledge_members m ON m.entry_id=a.node_id
        """ + MEMBER_JOINS + """
        WHERE n.id<>:node_id AND n.id NOT IN (SELECT node_id FROM ancestors)
          AND (
            (n.kind='section' AND json_extract(n.data,'$.scope_heading')=1)
            OR (n.kind='statement' AND EXISTS (
                SELECT 1 FROM knowledge_fields f
                WHERE f.entry_id=m.entry_id AND f.member_id=m.member_id
                  AND f.role IN ('condition','exception','provenance')))
          )
        ORDER BY n.first_line,n.id
        """,
        {"node_id": node_id},
    )
    context = []
    for row in rows:
        record = field_record(row, "document_context" if row["owner_kind"] == "document" else "enclosing_context")
        if row["kind"] == "section":
            record["fields"] = local_fields(db, row["id"])
        context.append(record)
    return context


def entry(db, identifier):
    summaries = db.execute(
        ENTRY_SELECT + """
        WHERE n.key=? OR n.rule_code=? COLLATE NOCASE
        ORDER BY CASE n.kind WHEN 'curated_rule' THEN 0 ELSE 1 END,s.path,n.first_line
        """,
        (identifier, identifier),
    ).fetchall()
    result = []
    for summary in summaries:
        node = db.execute("SELECT id,text,data FROM nodes WHERE key=?", (summary["key"],)).fetchone()
        record = dict(summary)
        record["text"] = node["text"]
        record["data"] = json.loads(node["data"])
        record["fields"] = local_fields(db, node["id"])
        record["source_context"] = [] if record["kind"] == "case" else source_context(db, node["id"])
        if record["kind"] == "case":
            record["source_references"] = [
                {**reference, "text": resolve_anchor(db, reference).text}
                for reference in record["data"]["references"]
            ]
        record["links"] = [dict(row) for row in db.execute(
            """SELECT 'structured_version' AS relation,n.key
               FROM edges e JOIN nodes n ON n.id=e.subject_id
               WHERE e.predicate='structured_version_of' AND e.object_id=?
               UNION ALL
               SELECT e.predicate,n.key
               FROM edges e JOIN nodes n ON n.id=e.object_id
               WHERE e.subject_id=?
                 AND (n.kind IN ('publication','document','section','rule','curated_rule','observation') OR
                      e.predicate IN ('structured_version_of','links_to','links_to_out_of_scope','cites','case_evidence'))
                 AND e.predicate NOT IN ('contains','has_row')
               ORDER BY relation,key""",
            (node["id"], node["id"]),
        )]
        result.append(record)
    return result


def knowledge_counts(db):
    return {
        "knowledge_entries_by_kind": dict(db.execute(
            "SELECT entry_kind,count(*) FROM knowledge_entries GROUP BY entry_kind ORDER BY entry_kind")),
        "knowledge_fields_by_role": dict(db.execute(
            "SELECT role,count(*) FROM knowledge_fields GROUP BY role ORDER BY role")),
        "numbered_rules_with_direct_fields": dict(db.execute(
            """SELECT f.role,count(DISTINCT n.id)
               FROM nodes n JOIN knowledge_fields f ON f.entry_id=n.id
               JOIN nodes child ON child.id=f.member_id
               WHERE n.kind='rule' AND child.kind NOT IN ('rule','section')
                 AND f.role IN ('condition','exception','claim','observation','signal','provenance','interpretation')
               GROUP BY f.role ORDER BY f.role""")),
    }


def verify_knowledge(db):
    orphan = db.execute(
        """SELECT n.key
           FROM nodes n LEFT JOIN knowledge_members m ON m.member_id=n.id
           LEFT JOIN nodes p ON p.id=m.entry_id
           WHERE n.document_id IS NOT NULL
           GROUP BY n.id
           HAVING count(m.entry_id)<>1 OR MAX(m.entry_id)>=n.id OR MAX(COALESCE(p.document_id,p.id))<>n.document_id
           LIMIT 1"""
    ).fetchone()
    if orphan:
        raise ValueError(f"知识块缺少唯一的同源归属：{orphan[0]}")
    unindexed = db.execute(
        """SELECT n.key FROM nodes n LEFT JOIN knowledge_entries k ON k.node_id=n.id
           WHERE n.kind IN (
               'rule','section','document','observation','table','table_row','curated_rule','python_item','publication',
               'data_record','case')
             AND k.node_id IS NULL LIMIT 1"""
    ).fetchone()
    if unindexed:
        raise ValueError(f"知识条目未进入目录：{unindexed[0]}")
    unanchored = db.execute(
        """SELECT s.path,sp.first_line
           FROM spans sp JOIN sources s ON s.node_id=sp.document_id LEFT JOIN nodes n ON n.id=sp.node_id
           WHERE s.format='md' AND sp.form NOT IN ('blank','separator')
             AND (n.id IS NULL OR n.document_id IS NOT sp.document_id
                  OR n.first_line IS NOT sp.first_line OR n.text<>sp.text)
           LIMIT 1"""
    ).fetchone()
    if unanchored:
        raise ValueError(f"Markdown 块未绑定到同一原文：{unanchored[0]}:{unanchored[1]}")
    return {
        "knowledge_members_checked": db.execute("SELECT count(*) FROM knowledge_members").fetchone()[0],
        "markdown_spans_with_graph_membership": db.execute(
            "SELECT count(*) FROM spans WHERE node_id IS NOT NULL"
        ).fetchone()[0],
    }
