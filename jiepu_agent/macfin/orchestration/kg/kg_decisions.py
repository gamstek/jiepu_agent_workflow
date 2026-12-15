"""A branch-local S3 receipt for program decisions. No prompt text or model votes."""
from collections import defaultdict
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import sqlite3

from .pmf_screening import _SOURCE, _matching_rows, _read_screening_table, verified_screening_rows
from ..scaffold.scaffold_composition_evidence import modification_loss_index
from .scaffold_kg_store import open_scaffold_kg, match_scaffold_channels, scaffold_kg_revision
from .scaffold_rule_execution import prefetched_kg_findings, _experiment, _scope_checks, _observed_products
from .rule_checks import registered_rules
from ..core.schemas import KGDecisionEvidence, KGPeakSignal, KGSignalSource

_ROOT = Path(__file__).resolve().parents[3]


@lru_cache(maxsize=32)
def _indexed_sources(paths, revision):
    """Cache only static KG rows. Never cache raw skill checks or spectrum decisions."""
    digests, cells = {}, set()
    with open_scaffold_kg() as db:
        docs = {}
        for row in db.execute("""
                SELECT s.path, s.node_id, s.sha256, s.raw, json_extract(d.data,'$.original_sha256')
                FROM sources s JOIN nodes d ON s.node_id=d.id
                WHERE s.path IN (SELECT value FROM json_each(?))""",
                (json.dumps(["jiepu_agent/" + p for p in paths]),)):
            name, node, sha, raw, original = row
            if hashlib.sha256(raw).hexdigest() == sha:
                path = name.removeprefix("jiepu_agent/")
                digests[path] = original or sha
                docs[node] = path
        for node, data in db.execute("""
                SELECT document_id, data FROM section_index
                WHERE document_id IN (SELECT value FROM json_each(?))""", (json.dumps(list(docs)),)):
            for term in json.loads(data).get("terms", ()):
                cells.add((docs[node], *term))
    return tuple(digests.items()), frozenset(cells)


def _verified_sources(paths):
    """Revalidate original files on every use, including checkpoint restore."""
    if not paths:
        return {}, set()
    digests = {}
    try:
        revision = scaffold_kg_revision()
        load = _indexed_sources if revision else _indexed_sources.__wrapped__
        indexed, cells = load(tuple(sorted(paths)), revision)
        if revision and scaffold_kg_revision() != revision:
            return {}, set()
        for path, sha in indexed:
            try:
                if hashlib.sha256((_ROOT / path).read_bytes()).hexdigest() == sha:
                    digests[path] = sha
            except OSError:
                continue
    except (OSError, ValueError, sqlite3.Error):
        return {}, set()
    return digests, cells if len(digests) == len(indexed) else {c for c in cells if c[0] in digests}


def _key(row):
    return row["formula_candidate_id"], row["precursor_hypothesis_id"]


def _identity(alt):
    return dict(fragment_id=alt.fragment_candidate_id, ion=alt.fragment_ion_formula, charge=alt.fragment_charge,
                loss_id=alt.loss_candidate_id, loss_formula=alt.loss_formula, observation_id=alt.observation_id)


def _corroborated(source, alt, digests, cells):
    if digests.get(source.source) != source.sha256:
        return False
    if source.kind == "clause":
        return bool(source.rule_key and source.subtypes)
    value = (alt.fragment_ion_formula, alt.fragment_charge) if source.kind == "ion" else (alt.loss_formula, 0)
    return (source.source, source.line, source.kind, *value) in cells


def decision_evidence(attempt, plan, composition):
    """Capture the full pre-packing audit. A cell may not disambiguate a mass tie."""
    execution = plan.get("program_rule_execution")
    if not execution:
        return None
    audit = plan.get("kg_retrieval", (None, {}))[1]
    items = [item for item in audit.get("fact_checks", ()) if audit.get("status") == "ready"
             and item.get("decision_eligible") and item["status"] == "signal_only"
             and item["source"] not in audit.get("stale_sources", ())]
    checks = [c for c in execution["checks"] if c["status"] == "conditional_support"
              and c["supporting_subtypes"] and "conflict" not in c["experiment_scope"].values()]
    paths = {item["source"] for item in items}
    paths.update(execution["rule_sources"][c["rule_key"]] for c in checks)
    digests, cells = _verified_sources(paths)
    direct = defaultdict(list)
    for group in composition:
        branch = group.formula_candidate_id, group.precursor_hypothesis_id, group.peak_id
        direct[branch].extend(a for a in group.alternatives if a.source_kind == "precursor")
    links = {key: rows[0] for key, rows in direct.items() if len(rows) == 1}
    sources = defaultdict(list)
    for item in items:
        path = item["source"]
        if path not in digests or item.get("source_sha256") != digests[path]:
            continue
        for match in item["matches"]:
            for cell in match["verified_cells"]:
                if not item["lines"][0] <= cell["line"] <= item["lines"][1]:
                    continue
                src = KGSignalSource(kind=cell["kind"], source=path, sha256=digests[path], line=cell["line"],
                                     subtypes=tuple(item["scope_subtypes"]))
                for pid in cell["peaks"]:
                    key = (*_key(match), pid)
                    alt = links.get(key)
                    if not alt or not _corroborated(src, alt, digests, cells):
                        continue
                    pair = (alt.fragment_ion_formula, alt.fragment_charge) if src.kind == "ion" else (alt.loss_formula, 0)
                    if (cell["formula"], cell["charge"]) == pair and src not in sources[key]:
                        sources[key].append(src)
    bound = {(*_key(r), r["rule_key"], r["peak_id"], r["fragment_candidate_id"], r.get("loss_candidate_id"))
             for r in prefetched_kg_findings(execution)}
    for check in checks:
        rule = check["rule_key"]
        path = execution["rule_sources"][rule]
        if path not in digests:
            continue
        for hit in check["signals"]:
            pid, frag, loss = hit["peak_id"], hit["fragment_candidate_id"], hit.get("loss_candidate_id")
            key = (*_key(check), pid)
            alt = links.get(key)
            if (not alt or alt.fragment_candidate_id != frag or (loss and alt.loss_candidate_id != loss)
                    or hit["competing_loss_candidate_ids"] or (*_key(check), rule, pid, frag, loss) not in bound):
                continue
            src = KGSignalSource(kind="clause", source=path, sha256=digests[path], rule_key=rule,
                                 subtypes=tuple(check["supporting_subtypes"]),
                                 unknown_conditions=tuple(check["unverified_conditions"]))
            if src not in sources[key]:
                sources[key].append(src)
    signals = tuple(KGPeakSignal(formula_candidate_id=fid, precursor_hypothesis_id=hid, peak_id=pid,
                    sources=tuple(rows), **_identity(links[fid, hid, pid]))
                    for (fid, hid, pid), rows in sorted(sources.items()))
    screen = plan.get("pmf_screening_projection", {})
    rows = screen.get("verified_rows", ()) if screen.get("status") in ("selected", "all_rows_relevant") else ()
    return KGDecisionEvidence(attempt_id=attempt, signals=signals, screening_rows=tuple(rows))


def _clause_matches(source, alt, h, methods, base_product, channels, intensity):
    rule = registered_rules().get((source.source, source.rule_key))
    if (not rule or not source.subtypes or not set(source.subtypes) <= set(rule["scope"]["subtype"])
            or intensity < rule["execution"].get("minimum_relative_intensity_pct", 0)
            or "conflict" in _scope_checks(rule, h.adduct, methods).values()
            or (rule["execution"]["peak"] == "base_product" and not base_product)):
        return False
    ion = rule.get("diagnostic_ion")
    if ion:
        return (alt.fragment_ion_formula, alt.fragment_charge) == (ion["ion_formula"], ion["charge"])
    hits = channels.get((alt.loss_exact_mass, alt.loss_formula), ())
    return any(row["rule_key"] == source.rule_key for row in hits)


def decision_index(assessment, card, fids, *, links=None):
    """Rebind on each use, including after checkpoint restore. Never borrow another branch."""
    result, screens = defaultdict(dict), defaultdict(list)
    receipt = getattr(assessment, "kg_decision_evidence", None)
    if not receipt or receipt.attempt_id != assessment.attempt_id:
        return result, screens
    paths = {s.source for row in receipt.signals if row.formula_candidate_id in fids for s in row.sources}
    if receipt.screening_rows:
        paths.add(_SOURCE)
    digests, cells = _verified_sources(paths)
    if not digests:
        return result, screens
    if links is None:
        links = modification_loss_index(assessment, card, fids)
    hypotheses = {h.hypothesis_id: h for h in card.precursor_hypotheses}
    formulas = {f.candidate_id: f for f in card.formula_candidates if f.candidate_id in fids
                and not f.mass_conflict and f.window == "standard" and f.ppm_abs <= 5}
    products = {p.peak_id: p for p in card.spectrum.peaks if p.relative_intensity_pct > 0}
    methods = _experiment(card)
    maxima = {hid: max(_observed_products(card, h.mz).values(), default=0) for hid, h in hypotheses.items()
              if h.mz is not None}
    direct = defaultdict(list)
    for fid, indexed in links.items():
        for pid, alt in indexed.values():
            if alt.source_kind == "precursor":
                direct[fid, pid].append(alt)
    channels = {}
    loss_keys = {(a.loss_exact_mass, a.loss_formula) for row in receipt.signals
                 if any(s.kind == "clause" and registered_rules().get((s.source, s.rule_key), {}).get("neutral_losses")
                        for s in row.sources)
                 for a in direct.get((row.formula_candidate_id, row.peak_id), ())}
    if loss_keys:
        try:
            _, channels, _ = match_scaffold_channels((), loss_keys, ())
        except (OSError, ValueError, sqlite3.Error):
            channels = {}
    for row in receipt.signals:
        fid, hid, pid = row.formula_candidate_id, row.precursor_hypothesis_id, row.peak_id
        formula, hyp = formulas.get(fid), hypotheses.get(hid)
        if (not formula or formula.precursor_hypothesis_id != hid or not hyp or hid not in maxima
                or hyp.adduct != card.spectrum.declared_adduct or pid not in products
                or products[pid].mz >= hyp.mz or len(direct[fid, pid]) != 1):
            continue
        alt = direct[fid, pid][0]
        if ({"[M+H]+": 1, "[M-H]-": -1}.get(hyp.adduct) != row.charge
                or any(getattr(row, k) != v for k, v in _identity(alt).items())):
            continue
        base = products[pid].relative_intensity_pct == maxima[hid]
        valid = tuple(src for src in row.sources if _corroborated(src, alt, digests, cells) and
                      (src.kind != "clause" or _clause_matches(
                          src, alt, hyp, methods, base, channels, products[pid].relative_intensity_pct)))
        if valid:
            result[fid][pid] = (alt, valid)
    if receipt.screening_rows and _SOURCE in digests and card.spectrum.declared_adduct == "[M+H]+":
        try:
            excerpt = (_ROOT / _SOURCE).read_text(encoding="utf-8").rstrip()
            lines, _, _, _, indexed, meta = _read_screening_table(excerpt)
        except (OSError, sqlite3.Error, ValueError, KeyError, IndexError):
            return result, screens
        for row in receipt.screening_rows:
            f = formulas.get(row.formula_candidate_id)
            if not f or row.rule_ref not in assessment.rule_refs:
                continue
            branches = _matching_rows(card, [f.model_dump()], indexed)
            if row.model_dump() in verified_screening_rows(branches, indexed, lines, row.rule_ref, meta["source_sha256"]):
                screens[f.candidate_id].append(row)
    return result, screens
