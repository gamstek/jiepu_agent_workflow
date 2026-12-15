"""Read the scoped flavonoid knowledge graph used by S3."""

from collections import defaultdict
from contextlib import closing, contextmanager
from decimal import Decimal
import json
from pathlib import Path
import sqlite3


SCAFFOLD_KG_PATH = Path(__file__).resolve().parents[4] / (
    ".aris/implement-stage/skill-knowledge-graph/skill-knowledge.sqlite"
)
_CURATED_KINDS = {
    "rules": ("curated_rule", "curated-rule:"),
    "observations": ("observation", "curated-observation:"),
    "publications": ("publication", "curated-publication:"),
}
_CHANNEL_INDEX_VERSION = "2"
_ION_MATCHES = """
SELECT q.key AS input_index,c.* FROM json_each(?) q JOIN scaffold_channels c
ON c.ion_formula=json_extract(q.value, '$[0]') AND c.charge=json_extract(q.value, '$[1]')
WHERE c.source_kind='ion' ORDER BY q.key,c.ordinal
"""
_LOSS_MATCHES = """
SELECT q.key AS input_index,c.* FROM json_each(?) q JOIN scaffold_channels c
ON c.theoretical_da=json_extract(q.value, '$[0]') AND c.loss_formula=json_extract(q.value, '$[1]')
WHERE c.source_kind='precursor' ORDER BY q.key,c.ordinal
"""
_ALTERNATIVE_MATCHES = """
SELECT q.key AS input_index,c.* FROM json_each(?) q JOIN scaffold_channel_alternatives a
ON a.source_nominal_mz=json_extract(q.value, '$[0]') AND a.loss_formula=json_extract(q.value, '$[1]')
AND a.ion_formula=json_extract(q.value, '$[2]') AND a.charge=json_extract(q.value, '$[3]')
JOIN scaffold_channels c ON c.channel_id=a.channel_id ORDER BY q.key,c.ordinal
"""


def scaffold_kg_revision():
    """Identify a static graph build. A pending journal bypasses both row caches."""
    path = SCAFFOLD_KG_PATH
    stat = path.stat()
    if any(path.with_name(path.name + suffix).exists() for suffix in ("-wal", "-journal")):
        return None
    return path, stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


@contextmanager
def open_scaffold_kg():
    """Yield a read-only connection to the full versioned database."""
    uri = SCAFFOLD_KG_PATH.as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        metadata = dict(db.execute(
            "SELECT key, value FROM metadata WHERE key IN ('schema_version', 'source_scope')"
        ))
        scope = json.loads(metadata.get("source_scope", "{}"))
        if metadata.get("schema_version") != "3" or scope.get("domain") != "flavonoid_material_knowledge":
            raise ValueError("S3 黄酮知识图谱的版本或收录范围不一致")
        yield db


def load_scaffold_rule_catalog():
    """Read the curated registry and verify it against its typed graph nodes."""
    with open_scaffold_kg() as db:
        sources = db.execute(
            """SELECT s.node_id, s.raw FROM sources s JOIN nodes n ON n.id=s.node_id
               WHERE s.format='json' AND json_extract(n.data, '$.role')='curated_registry'"""
        ).fetchall()
        if len(sources) != 1:
            raise ValueError("S3 黄酮知识图谱须包含一份已核对规则来源")
        source = sources[0]
        # The registry preserves source locations and original field order on the S3 wire.
        catalog = json.loads(source["raw"])
        for group, (kind, prefix) in _CURATED_KINDS.items():
            records = {}
            for row in db.execute(
                "SELECT key, data FROM nodes WHERE document_id=? AND kind=?",
                (source["node_id"], kind),
            ):
                identifier = row["key"].removeprefix(prefix)
                record = json.loads(row["data"])
                review_status = record.pop("review_status", None)
                pointer = record.pop("json_pointer", None)
                if identifier == row["key"] or review_status != "curated" or pointer != f"/{group}/{identifier}":
                    raise ValueError(f"S3 黄酮知识图谱的已核对记录标识不一致：{row['key']}")
                records[identifier] = record
            if records != catalog[group]:
                raise ValueError(f"S3 黄酮知识图谱的已核对节点与原来源不一致：{group}")
        bindings = db.execute("""
            SELECT r.rule_code, s.path FROM nodes r
            JOIN edges l ON l.subject_id=r.id AND l.predicate='structured_version_of'
            JOIN nodes original ON original.id=l.object_id AND original.skill=r.skill
            JOIN sources s ON s.node_id=original.document_id
            JOIN nodes p ON p.key='skill:'||r.skill
            JOIN edges e ON e.subject_id=p.id AND e.predicate='eligible_in'
            JOIN nodes stage ON stage.id=e.object_id AND stage.label='S3'
            WHERE r.kind='curated_rule' AND r.document_id=?""", (source["node_id"],)).fetchall()
        expected = {key: catalog["sources"][catalog["sections"][key]["source_id"]]["path"]
                    for key in catalog["rules"]}
        if len(bindings) != len(expected) or dict(bindings) != expected:
            raise ValueError("S3 已核规则必须关联唯一的本阶段原文")
    return catalog


def _require_channel_index(db):
    row = db.execute("SELECT value FROM metadata WHERE key='scaffold_channel_index_version'").fetchone()
    if row is None or row[0] != _CHANNEL_INDEX_VERSION:
        raise ValueError("S3 通道索引缺失或版本不一致，请重新构建黄酮知识图谱")


def _match_signatures(db, query, signatures, input_keys, *, source_kind=None):
    matches = defaultdict(list)
    for row in db.execute(query, (json.dumps(signatures, separators=(",", ":")),)):
        match = dict(channel_id=row["channel_id"], rule_key=row["rule_node_key"].removeprefix("curated-rule:"),
                     source_kind=source_kind or row["source_kind"], ordinal=row["ordinal"])
        if row["nominal_loss_da"] is not None:
            match["nominal_loss_da"] = row["nominal_loss_da"]
        matches[input_keys[row["input_index"]]].append(match)
    return dict(matches)


def match_scaffold_channels(ion_signatures, loss_masses, alternative_signatures):
    """Match distinct, already verified signals against the S3 channel indexes.

    Loss keys carry the calculated Decimal mass and its canonical composition.
    The caller keeps peak, branch, and experiment bindings from the current spectrum.
    """
    ions = list(dict.fromkeys(ion_signatures))
    losses = list(dict.fromkeys(loss_masses))
    alternatives = list(dict.fromkeys(alternative_signatures))
    with open_scaffold_kg() as db:
        _require_channel_index(db)
        precisions = [row[0] for row in db.execute(
            "SELECT DISTINCT mass_precision FROM scaffold_channels WHERE source_kind='precursor' ORDER BY 1")]
        loss_inputs = [(loss, (format(loss[0].quantize(Decimal(1).scaleb(-precision)), "f"), loss[1]))
                       for loss in losses for precision in precisions]
        return (_match_signatures(db, _ION_MATCHES, ions, ions),
                _match_signatures(db, _LOSS_MATCHES, [query for _, query in loss_inputs],
                                  [loss for loss, _ in loss_inputs]),
                _match_signatures(db, _ALTERNATIVE_MATCHES, alternatives, alternatives, source_kind="fragment"))


def load_scaffold_channel_observations(channel_ids):
    """Retrieve the original curated observations associated with each selected channel."""
    matches = {identifier: [] for identifier in channel_ids}
    if not matches:
        return matches
    with open_scaffold_kg() as db:
        _require_channel_index(db)
        found = set()
        for row in db.execute(
            """SELECT c.channel_id,l.relation,o.key,o.data,json_extract(p.data, '$.doi') AS doi
               FROM json_each(?) q JOIN scaffold_channels c ON c.channel_id=q.value
               LEFT JOIN scaffold_channel_observations l ON l.channel_id=c.channel_id
               LEFT JOIN nodes o ON o.key=l.observation_node_key
               LEFT JOIN nodes p ON p.key='curated-publication:' || json_extract(o.data, '$.publication_id')
               ORDER BY q.key,l.ordinal""", (json.dumps(list(matches)),),
        ):
            identifier = row["channel_id"]
            found.add(identifier)
            if row["relation"] is not None:
                observation = json.loads(row["data"])
                review_status = observation.pop("review_status", None)
                pointer = observation.pop("json_pointer", None)
                observation_id = row["key"].removeprefix("curated-observation:")
                if review_status != "curated" or pointer != f"/observations/{observation_id}" or not row["doi"]:
                    raise ValueError(f"S3 通道观测的来源不完整：{observation_id}")
                matches[identifier].append(dict(observation_id=observation_id, relation=row["relation"],
                                                observation=observation, doi=row["doi"]))
        if found != set(matches):
            raise ValueError(f"S3 规则通道缺失：{', '.join(sorted(set(matches) - found))}")
    return matches
