"""Typed, branch-local fact checks for source-extracted S3 knowledge.

A verified signal only proves an equality (composition/charge or precursor).
It does not make its source an approved diagnostic clause.
"""
from collections import defaultdict
from decimal import Decimal, InvalidOperation
import json

from ..spectrum.analysis_tools import MODIFICATIONS
from ..llm.context_policy import rule_eligibility
from ..core.schemas import Stage
from ..spectrum.spectrum_evidence import fragment_mass_tier


_STAGE = """
SELECT d.id AS node_id, d.skill, s.path, s.sha256, r.stats,
       json_extract(d.data,'$.original_sha256') AS original_sha256,
       json_extract(d.data,'$.role') AS role
FROM reference_documents r JOIN nodes d ON d.id=r.document_id JOIN sources s ON s.node_id=r.document_id
ORDER BY s.path
"""
# The union is a recall filter only. No peak, experiment or applicability decision
# is transferred between branches, even if two query keys land on the same section.
_CANDIDATES = """
WITH hits(id) AS (
    SELECT i.section_id FROM json_each(:ions) q CROSS JOIN ion_index i
    WHERE i.formula=json_extract(q.value,'$[0]') AND i.charge=json_extract(q.value,'$[1]')
    UNION
    SELECT i.section_id FROM json_each(:losses) q CROSS JOIN loss_index i WHERE i.formula=q.value
    UNION
    SELECT i.section_id FROM json_each(:mentions) q CROSS JOIN formula_index i
    WHERE i.role='mention' AND i.formula=q.value
    UNION
    SELECT i.section_id FROM json_each(:precursors) q CROSS JOIN formula_index i
    WHERE i.role='precursor' AND i.formula=q.value
    UNION
    SELECT i.section_id FROM json_each(:subtypes) q CROSS JOIN subtype_index i
    WHERE i.subtype=q.value AND i.trigger=1
)
SELECT s.*, n.first_line, n.last_line, n.rule_code, n.label
FROM hits h CROSS JOIN section_index s ON s.section_id=h.id JOIN nodes n ON n.id=s.section_id
WHERE s.document_id IN (SELECT value FROM json_each(:docs))
ORDER BY s.document_id,n.first_line
"""
_GUARDS = """
WITH docs AS (SELECT value AS id FROM json_each(?)), guards AS (
    SELECT c.section_id FROM docs d CROSS JOIN condition_index c
    WHERE c.kind='guard' AND c.value='' AND c.document_id=d.id
    UNION ALL
    SELECT e.section_id FROM docs d CROSS JOIN exception_index e
    WHERE e.document_id=d.id AND e.kind='guard'
)
SELECT s.document_id,s.excerpt,s.data,n.first_line,n.last_line
FROM guards g JOIN section_index s ON s.section_id=g.section_id JOIN nodes n ON n.id=s.section_id
ORDER BY s.document_id,n.first_line
"""


def catalog(db):
    row = db.execute("SELECT value FROM metadata WHERE key='scaffold_reference_index_version'").fetchone()
    if row is None or row[0] != "1":
        raise ValueError("S3 参考材料索引缺失或版本不一致，请重建黄酮知识图谱")
    return db.execute(_STAGE).fetchall()


def lookup(db, documents, branches):
    """Only hydrate whole sections and guards for triggered sources."""
    signals = defaultdict(set)
    for branch in branches.values():
        signals["ions"].update(branch["ion_peaks"])
        signals["losses"].update(branch["loss_peaks"])
        signals["mentions"].update(branch["ions"], branch["losses"])
        signals["precursors"].add(branch["formula"])
        signals["subtypes"].update(branch["subtypes"])
    params = {k: json.dumps(sorted(signals[k])) for k in ("ions", "losses", "mentions", "precursors", "subtypes")}
    params["docs"] = json.dumps(list(documents))
    candidates, guards, conditions = defaultdict(list), defaultdict(list), defaultdict(list)
    ids = []
    for row in db.execute(_CANDIDATES, params):
        candidates[row["document_id"]].append((row, json.loads(row["data"])))
        ids.append(row["section_id"])
    for row in db.execute(_GUARDS, (json.dumps(list(candidates)),)):
        guards[row["document_id"]].append((row, json.loads(row["data"])))
    for node, kind, value in db.execute("""
            SELECT c.section_id,c.kind,c.value FROM json_each(?) q CROSS JOIN condition_index c
            WHERE c.section_id=q.value AND c.kind IN ('adduct','collision_energy_ev','energy_range_ev')
            ORDER BY c.section_id,c.kind,c.value""", (json.dumps(ids),)):
        conditions[node].append((kind, value))
    return candidates, guards, conditions


def index_signals(branches, card, groups):
    """Keep separate precursor hypotheses even when two branches share the same peak."""
    for branch in branches.values():
        branch.update(ion_peaks=defaultdict(set), loss_peaks=defaultdict(set))
    if card is not None:
        fids = {f.candidate_id: f.precursor_hypothesis_id for f in card.formula_candidates}
        hypotheses = {h.hypothesis_id: h for h in card.precursor_hypotheses}
        products = {p.peak_id: p for p in card.spectrum.peaks if p.relative_intensity_pct > 0}
        for (_, hid), b in branches.items():
            b["adduct"] = hypotheses[hid].adduct if hid in hypotheses else None
        for fragment in card.fragment_formula_candidates:
            key = fragment.formula_candidate_id, fids.get(fragment.formula_candidate_id)
            peak = products.get(fragment.peak_id)
            if (key not in branches or not peak or key[1] not in hypotheses
                    or peak.mz >= hypotheses[key[1]].mz - Decimal("0.01")
                    or fragment_mass_tier(fragment.model_dump()) != "strict"):
                continue
            branch = branches[key]
            branch["ions"].add(fragment.ion_formula)
            branch["ion_peaks"][fragment.ion_formula, fragment.charge].add(fragment.peak_id)
    for group in groups:
        b = branches.get((group.formula_candidate_id, group.precursor_hypothesis_id))
        if b is None:
            continue
        for alt in group.alternatives:
            b["ions"].add(alt.fragment_ion_formula)
            b["losses"].add(alt.loss_formula)
            if getattr(alt, "source_kind", None) == "precursor":
                b["loss_peaks"][alt.loss_formula].add(group.peak_id)


def local_terms(branches, terms):
    """Prepare the same per-branch triggers once per spectrum, before file routing."""
    subtypes = {st for branch in branches.values() for st in branch["subtypes"]}
    shared = [t for t in terms if t not in MODIFICATIONS and t not in subtypes]
    modifications = {name: "".join(e + (str(n) if n > 1 else "") for e, n in atoms.items())
                     for name, (atoms, _) in MODIFICATIONS.items()}
    for branch in branches.values():
        local = [*branch["subtypes"], *branch.get("modifications", ())]
        local.extend(name for name, formula in modifications.items() if formula in branch["loss_peaks"])
        branch["terms"] = local + shared


def applicable(path, branches, capabilities, adduct):
    selected = {}
    for key, branch in branches.items():
        h = branch.get("adduct") or adduct
        if h and rule_eligibility(path, Stage.SCAFFOLD, branch["terms"], h, capabilities)[0]:
            selected[key] = branch
    return selected


def exact_terms(branch, terms):
    """Return original line, formula, charge and the matching measured peaks."""
    hits = []
    for line, kind, formula, charge in terms:
        peaks = (branch["ion_peaks"].get((formula, charge)) if kind == "ion"
                 else branch["loss_peaks"].get(formula))
        if peaks:
            hits.append(dict(line=line, kind=kind, formula=formula, charge=charge, peaks=sorted(peaks)))
    return hits


def static_matches(records, path, branches):
    """Only expose the matched literal key, never an entire script or a case answer."""
    for row, entries in records:
        for term, kind, formula, charge, excerpt in entries:
            matches = []
            for (fid, hid), branch in branches.items():
                match = dict(formula_candidate_id=fid, precursor_hypothesis_id=hid)
                if kind == "ion":
                    peaks = branch["ion_peaks"].get((formula, charge))
                    if not peaks:
                        continue
                    match.update(ion_term=term, peaks=sorted(peaks))
                elif kind == "loss" and term in branch["loss_peaks"]:
                    match.update(loss_term=term, peaks=sorted(branch["loss_peaks"][term]))
                elif kind == "precursor" and formula == branch["formula"] and branch["mz"]:
                    try:
                        distance = abs(Decimal(term) - Decimal(str(branch["mz"])))
                        if not distance.is_finite() or distance > Decimal("0.01"):
                            continue
                    except InvalidOperation:
                        continue
                    match.update(precursor_formula=branch["formula"])
                else:
                    continue
                matches.append(match)
            if matches:
                yield dict(source=path, lines=[row["first_line"], row["last_line"]], kind="data_record",
                           layer="reference", matches=matches, table=row["label"], term=term, excerpt=excerpt)
