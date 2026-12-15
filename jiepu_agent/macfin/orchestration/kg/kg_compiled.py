"""Compile the graph's FlavonoidSearch S6 cells into conditional aglycone checks.

The evidence unit is one strictly balanced product on the active branch. A
ring delta is a hypothesis for S5 sampling, never a site assignment or a vote.
No case records, code execution, model calls or prompt expansion are involved.
"""
import ast
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3

from . import scaffold_kg_store
from ..spectrum.analysis_tools import CORE_TEMPLATES
from ..spectrum.calculations import formula_counts


_ROOT = Path(__file__).resolve().parents[3]
_PACKAGE = "skills/flavonoid-ms3-annotation/"
_SOURCE = _PACKAGE + "references/flavonoid_ms3.py"
# Bind the reviewed semantic definitions, not the number/order of table rows.
# If the instructions change, check the inversion and footnote handlers again.
_METHOD = {
    "rules/fragment-prediction.md": "8fd2bce0691011fbc57408d96ca327057d1b058f4fabe9b26a7bd46963af189a",
    "rules/msms-category.md": "230296f1d49b10f0cca2281bdf2934071e67ec1abd83c0378522664c743f1120",
    "rules/msms-aglycone.md": "a1cf8f1a1d8210068450345421dccc4cd7933109b260a5f548e22686f2057bb8",
    "SKILL.md": "3d3b937be0091a091f0bbf0cdc5e119c45317d064c9e453d06d7116beb62bcc7",
}
_PATHS = (_SOURCE, *(_PACKAGE + path for path in _METHOD))
_TABLES = {"A_RING", "B_RING", "LOSSES56", "S6_LOOKUP", "CAT_IHD"}
_CATEGORIES = {
    "flavone": "Flavone", "flavonol": "Flavonol", "isoflavone": "Isoflavone",
    "flavanone": "Flavanone", "flavanonol": "Dihydroflavonol", "flavan-3-ol": "Flavan 3-ol",
}


@dataclass(frozen=True)
class _Cell:
    kind: str
    base: str
    atoms: tuple[int, int, int]
    mark: str
    footnote: str


@dataclass(frozen=True)
class _Row:
    line: int
    ihd: float
    cells: tuple[_Cell, ...]


def _cho(formula):
    atoms = formula_counts(formula)
    if not atoms.keys() <= {"C", "H", "O"} or min(atoms.values()) <= 0:
        raise ValueError("S6 aglycone formula outside the CHO domain")
    return tuple(atoms.get(e, 0) for e in "CHO")


def _read_tables(db, originals):
    """Only registered, scoped static literals may contribute executable data."""
    files = {}
    for row in db.execute("""
            SELECT s.path,s.node_id,s.sha256,s.raw,d.data FROM sources s
            JOIN nodes d ON d.id=s.node_id JOIN reference_documents r ON r.document_id=d.id
            WHERE s.path IN (SELECT value FROM json_each(?))""",
            (json.dumps(["jiepu_agent/" + p for p in _PATHS]),)):
        name, node, digest, raw, data = row
        path, meta = name.removeprefix("jiepu_agent/"), json.loads(data)
        original = originals[path]
        if (sha256(raw).hexdigest() != digest or meta["path"] != name or
                sha256(original).hexdigest() != meta.get("original_sha256", digest)):
            raise ValueError("S6 graph or original source changed")
        if path == _SOURCE:
            if meta["role"] != "implementation_source":
                raise ValueError("S6 reference type changed")
        elif sha256(b"\n".join(original.splitlines())).hexdigest() != _METHOD[path.removeprefix(_PACKAGE)]:
            raise ValueError("S6 interpretation needs review")
        files[path] = node, original, raw
    if files.keys() != set(_PATHS):
        raise ValueError("S6 reference missing or outside the stage scope")

    node, original, scoped = files[_SOURCE]
    lines = original.decode("utf-8").splitlines()
    tables, locations = {}, []
    for key, first, last, data in db.execute("""
            SELECT key,first_line,last_line,data FROM nodes
            WHERE document_id=? AND kind='data_record'""", (node,)):
        name = key.rsplit(":", 1)[-1]
        if name not in _TABLES:
            continue
        text = "\n".join(lines[first-1:last])
        assignment, = ast.parse(text).body
        record = json.loads(data)
        if (text.encode() not in scoped.replace(b"\r\n", b"\n") or name in tables
                or not isinstance(assignment, ast.Assign) or len(assignment.targets) != 1
                or assignment.targets[0].id != name or record["review_status"] != "source_extracted"
                or record["value"] != json.loads(json.dumps(ast.literal_eval(assignment.value)))):
            raise ValueError("S6 literal does not match its typed node")
        tables[name] = record["value"]
        if name == "S6_LOOKUP":
            locations = [first + item.lineno - 1 for item in assignment.value.elts]
    if tables.keys() != _TABLES:
        raise ValueError("S6 table incomplete")
    return tables, locations


def _cell(tables, kind, key, mass, flag):
    mark, _, note = flag.partition(" ")
    if mark not in {"+", "++"}:
        raise ValueError("S6 unknown intensity marker")
    if kind == "L":
        if abs(tables["LOSSES56"][key.replace("rad", "•")] - mass) > 0.000002:
            raise ValueError("S6 neutral loss mass mismatch")
        base, _, tag = key.partition(" ")
        base, note = base.removesuffix("rad"), tag or note
    elif kind in ("A", "B") and key in tables[kind + "_RING"] and key.endswith("-" + kind):
        base = key[:-2]
    else:
        raise ValueError("S6 ring label mismatch")
    return _Cell(kind, base, _cho(base), mark, note)


@lru_cache(maxsize=2)
def _compile(db_version, originals):
    with scaffold_kg_store.open_scaffold_kg() as db:
        tables, locations = _read_tables(db, dict(zip(_PATHS, originals, strict=True)))
    rows = {}
    for line, (category, group, ihd, ester, terms) in zip(locations, tables["S6_LOOKUP"], strict=True):
        key = category, group, ester
        if key in rows or ihd != tables["CAT_IHD"][category]:
            raise ValueError("S6 duplicate category or IHD mismatch")
        rows[key] = _Row(line, ihd, tuple(_cell(tables, *term) for term in terms))
    return rows


def _catalog():
    # The database is a read-only build artifact. Also key on actual source
    # bytes so even replacing a file while preserving its mtime invalidates it.
    version = scaffold_kg_store.scaffold_kg_revision()
    load = _compile if version else _compile.__wrapped__
    rows = load(version, tuple((_ROOT / path).read_bytes() for path in _PATHS))
    if version and scaffold_kg_store.scaffold_kg_revision() != version:
        raise ValueError("S6 static database changed during lookup")
    return rows


def _experimental_scope(instrument, activation, collision_energy_description):
    details = " ".join(str(v) for v in (instrument, activation, collision_energy_description) if v).upper()
    if re.search(r"\b(APCI|APPI|DART|MALDI|EI|ECD|ETD|UVPD|IRMPD|EID|NEGATIVE|NEG)\b|ESI\s*\(?[-−](?:\)|$|\s)", details):
        return None
    return tuple(field for field, pattern in (
        ("ionization", r"\b(?:H|NANO)?ESI\b"), ("activation", r"\b(?:CID|HCD)\b"),
    ) if not re.search(pattern, details))


def _applicable(plan, target_formula):
    subtype, edits = plan.get("core_subtype"), plan.get("expected_edits")
    if (not plan.get("program_assembly_available") or subtype not in _CATEGORIES or not edits
            or not edits.keys() <= {"hydroxy", "methoxy"}
            or any(type(n) != int or n <= 0 for n in edits.values())
            or plan["core_formula"] != CORE_TEMPLATES[subtype][1]):
        return None
    oh, ome = edits.get("hydroxy", 0), edits.get("methoxy", 0)
    # The S6 table has no methoxy-only row. The C3 hydroxyl of a flavonol
    # is part of the core, not a substitute for an A/B-ring hydroxyl.
    if not oh:
        return None
    capacity = Counter(site["region"] for site in plan["sites"])
    if min(capacity["A"], capacity["B"]) == 0 or oh + ome > capacity["A"] + capacity["B"]:
        return None
    c, h, o = _cho(plan["core_formula"])
    neutral = c + ome, h + 2*ome, o + oh + ome
    if target_formula is not None and _cho(target_formula) != neutral:
        return None
    parent = neutral[0], neutral[1] + 1, neutral[2]
    group = "OH, OMe" if ome else "OH"
    rows = _catalog()
    category = _CATEGORIES[subtype]
    row = rows.get((category, group, "")) or rows.get((category, "OH / OH, OMe", ""))
    if not row or 2 * row.ihd != 2 * parent[0] + 2 - parent[1]:
        return None
    return row, parent, capacity, group, oh, ome


def _accept(cell, ome):
    # FP-3. Unavailable placement (l/r/s), ester, glycosyl, prenyl and
    # pyrano predicates must never be silently dropped from an observation.
    if cell.footnote == "o":
        return ome == 1
    minimum = {"": 0, "j": 3, "k": 2, "m": 2, "n": 2}.get(cell.footnote)
    return minimum is not None and ome >= minimum


def _inverse(product, cell, capacity, oh, ome):
    # FP-1 step 4-2, inverted for net OH=O and OMe=CH2O on aromatic C-H.
    dc, dh, do = (p-b for p, b in zip(product, cell.atoms))
    if dh != 2*dc or not 0 <= dc <= ome or not 0 <= do-dc <= oh:
        return None
    other = "B" if cell.kind == "A" else "A"
    if do > capacity[cell.kind] or oh + ome - do > capacity[other]:
        return None
    return {"hydroxy": do-dc, "methoxy": dc}


def compiled_matches(plan, verified, *, adduct, intensities, instrument=None, activation=None,
                     collision_energy_description=None, target_formula=None):
    """Return provisional direct-loss and ring matches, grouped by observed peak.

    The caller supplies a single formula branch, one unique direct composition
    alternative per peak after strict mass and evidence-ID checks. Re-balance
    each against the chosen assembly plan even when it came from a checkpoint.
    """
    if adduct != "[M+H]+" or not verified:
        return ()
    unknown = _experimental_scope(instrument, activation, collision_energy_description)
    if unknown is None:
        return ()
    try:
        scope = _applicable(plan, target_formula)
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError, SyntaxError):
        return ()
    if not scope:
        return ()
    row, parent, capacity, group, oh, ome = scope
    cells = tuple(cell for cell in row.cells if _accept(cell, ome))
    matches = []
    for pid, (alt, _) in verified.items():
        intensity = float(intensities.get(pid, 0))
        if alt.source_kind != "precursor" or alt.fragment_charge != 1 or not 0 < intensity <= 100:
            continue
        try:
            product, loss = _cho(alt.fragment_ion_formula), _cho(alt.loss_formula)
        except ValueError:
            continue
        if tuple(p+l for p, l in zip(product, loss)) != parent:
            continue
        for cell in cells:
            if cell.kind == "L":
                if cell.atoms != loss:
                    continue
                detail = {"loss": cell.base, "footnote": cell.footnote}
            else:
                counts = _inverse(product, cell, capacity, oh, ome)
                if counts is None:
                    continue
                detail = {"ring": cell.kind, "counts": counts, "base": cell.base}
            matches.append(dict(peak_id=pid, intensity=intensity, source=_SOURCE, line=row.line,
                                mark=cell.mark, scope_group=group, unknown_conditions=unknown, **detail))
    return tuple(matches)


def site_hints_from_matches(hits):
    """Withhold ring support when a direct loss also explains the same peak.

    Different possible A/B origins remain alternatives sharing one peak ID;
    the site search counts that peak at most once for any candidate.
    """
    losses = {h["peak_id"] for h in hits if "loss" in h}
    return tuple(h for h in hits if "ring" in h and h["peak_id"] not in losses)


def compiled_site_hints(plan, verified, **kwargs):
    return site_hints_from_matches(compiled_matches(plan, verified, **kwargs))
