"""Conditional S4 counts. Neither an elemental equality nor a KG hit proves a structure."""
from collections import Counter
import hashlib
import sqlite3

from ..spectrum.analysis_tools import CORE_SMILES, CORE_TEMPLATES, MODIFICATIONS
from ..spectrum.calculations import composition_check
from ..spectrum.peak_coverage import peak_coverage
from ..kg.kg_decisions import decision_index
from ..kg.pmf_screening import _SOURCE, _cells, _read_screening_table
from ..core.routing import usable_modification
from ..scaffold.scaffold_composition_evidence import modification_loss_index
from ..kg.scaffold_kg_store import load_scaffold_rule_catalog
from ..kg.scaffold_rule_execution import prefetched_kg_findings
from .structure_features import group_counts


_GROUPS = ("hydroxy", "methoxy", "methyl")
_SCOPE = (
    "core为母核自带基团，whole_by_option为按登记增量预计的整体计数，复杂修饰为null。"
    "甲氧基与羟基加C-甲基等元素。preferred_option_id仅提示优先比较，保留其他拆分和异构体。"
    "同一差量链不按峰数累加基团。KG条件、实验可比性、机理和位点待核验，参考表不能作峰归属。"
)


def _count_basis(parent, formula):
    """Follow S5's free-OH/OMe/C-Me convention only for additive, registered edits."""
    if (not parent.composition_options or CORE_TEMPLATES.get(parent.subtype) != (parent.family_id, parent.core_formula)
            or parent.core_smiles != CORE_SMILES.get(parent.subtype)):
        return None
    try:
        from rdkit import Chem
    except ImportError:
        return None
    core = Chem.MolFromSmiles(parent.core_smiles)
    if core is None:
        return None
    intrinsic = group_counts(core)[0]
    sites = sum(a.GetAtomicNum() == 6 and a.GetIsAromatic() and a.GetTotalNumHs() == 1 for a in core.GetAtoms())
    whole, unavailable = {}, []
    for option in parent.composition_options:
        oid = option.option_id
        if not oid or oid in whole or option.core_formula != parent.core_formula:
            return None
        increments = Counter()
        for m in option.modifications:
            increments[m.name] += m.count
            unit = MODIFICATIONS.get(m.name)
            if (not unit or increments[m.name] > unit[1] or len(m.element_deltas) != len(unit[0])
                    or {d.element: d.count for d in m.element_deltas} != unit[0]):
                return None
        if not composition_check(option.core_formula, [m.model_dump() for m in option.modifications], formula)["matches"]:
            return None
        simple = set(increments) <= set(_GROUPS)
        whole[oid] = {k: intrinsic[k] + increments[k] for k in _GROUPS} if simple else None
        if not simple or not increments or sum(increments.values()) > sites:
            unavailable.append(oid)
    result = dict(core={k: intrinsic[k] for k in _GROUPS}, whole_by_option=whole)
    if unavailable:
        result.update(outside_aromatic_site_edits=unavailable)
    return result


def _methyl_series(links):
    """One strict direct CH3 loss plus a second product, with exact ion continuity."""
    starts, totals, steps, alcohols = {}, {}, [], []
    for pid, alt in links.values():
        if alt.from_fragment_id is None:
            if alt.loss_formula == "CH3":
                starts[alt.fragment_candidate_id] = (pid, alt)
            elif alt.loss_formula == "C2H6":
                totals[alt.fragment_candidate_id] = (pid, alt)
            elif alt.loss_formula == "CH4O":
                alcohols.append((pid, alt))
        elif alt.loss_formula == "CH3":
            steps.append((pid, alt))
    for pid, step in steps:
        start, end = starts.get(step.from_fragment_id), totals.get(step.fragment_candidate_id)
        if start and end and start[0] == step.from_peak_id and pid == end[0] and pid != start[0]:
            return [start, end, (pid, step)]
    for start in starts.values():
        for other in alcohols:
            if start[0] != other[0]:
                return [start, other]
    return list(starts.values())[:1]


def _matched_reference(record, formula, pid):
    """Reference-layer cell alignment is a lookup hint, never a diagnostic rule."""
    kg = record.get("scaffold_kg_retrieval", {})
    if kg.get("status") not in ("ready", "included"):
        return None
    for item in kg.get("fact_checks", ()):
        if item.get("status") != "signal_only" or item["source"] in kg.get("stale_sources", ()):
            continue
        for match in item["matches"]:
            if (match["formula_candidate_id"] != formula.candidate_id
                    or match["precursor_hypothesis_id"] != formula.precursor_hypothesis_id):
                continue
            for cell in match.get("verified_cells", ()):
                if cell["kind"] == "loss" and cell["formula"] == "CH3" and pid in cell["peaks"]:
                    return dict(source=item["source"], line=cell["line"], peak_id=pid, status="signal_only")
    return None


def _conditional_rules(execution, catalog, parent, formula, links, first_pid):
    """Require the S3 channel, its measured ion and a distinct product on this branch."""
    bound = {(r["rule_key"], r["peak_id"], r["fragment_candidate_id"], r.get("loss_candidate_id"))
             for r in prefetched_kg_findings(execution) if r["formula_candidate_id"] == formula.candidate_id
             and r["precursor_hypothesis_id"] == formula.precursor_hypothesis_id}
    ions = {(p, a.fragment_candidate_id): lid for lid, (p, a) in links.items() if a.source_kind == "precursor"}
    for check in execution.get("checks", ()):
        key = check["rule_key"]
        rule = catalog.get(key)
        if (not rule or check["status"] != "conditional_support"
                or check["formula_candidate_id"] != formula.candidate_id
                or check["precursor_hypothesis_id"] != formula.precursor_hypothesis_id
                or parent.subtype not in check["supporting_subtypes"]
                or parent.subtype not in rule["scope"]["subtype"]
                or "conflict" in check["experiment_scope"].values()
                or check.get("required_structure") != rule["structural_conditions"]):
            continue
        minimum = dict(rule["execution"]["minimum_modifications"])
        for name in ("hydroxy", "methoxy"):
            ring = rule["structural_conditions"].get("a_ring_" + name + "_count", 0)
            if ring:
                minimum[name] = max(ring, minimum.get(name, 0))
        for signal in check["signals"]:
            pid, ion, loss = signal["peak_id"], signal["fragment_candidate_id"], signal.get("loss_candidate_id")
            if ((key, pid, ion, loss) not in bound or pid == first_pid or (pid, ion) not in ions
                    or (loss and ions[pid, ion] != loss) or signal["competing_loss_candidate_ids"]):
                continue
            yield dict(rule=key, peak_id=pid, minimum_added=minimum, limits=check["limits"])
            break


def _screening_row(record, formula, parent, options, allowed):
    """Check a neutral-formula cell and its *stated counts*, never nominal m/z.

    This does not validate the input mass convention or use the PMF table's
    alternative chalcone core convention for the registered C15H12O core.
    """
    column = {"flavone": 0, "flavanone": 1}.get(parent.subtype)
    rule = next((r for r in record.get("scaffold_program_rule_tables", ())
                 if r["source"] == _SOURCE and r["evidence_id"] in allowed), None)
    if column is None or not rule:
        return None
    try:
        lines, _, _, _, indexed, _ = _read_screening_table(rule["excerpt"])
    except (OSError, sqlite3.Error, ValueError, KeyError, IndexError):
        return None
    for line, pairs in indexed.items():
        if pairs[column][0] != formula.formula:
            continue
        label = _cells(lines[line - 1])[0]
        for oid, counts in options.items():
            expected = "+".join(("" if n == 1 else str(n)) + group
                                for n, group in ((counts["methoxy"], "OCH3"), (counts["hydroxy"], "OH")) if n)
            if not counts["methyl"] and expected == label:
                return dict(option_id=oid, rule_ref=rule["evidence_id"], line=line, scope="neutral_formula_only")
    return None


def _ring_trials(execution, catalog, parent, formula, links):
    """Keep alternatives apart. A conditional channel guides sampling only."""
    if (formula.mass_conflict or formula.window != "standard" or formula.ppm_abs > 5
            or parent.family_id != "flavonoid" or parent.core_smiles != CORE_SMILES.get(parent.subtype)):
        return []
    trials = []
    for row in _conditional_rules(execution, catalog, parent, formula, links, None):
        conditions = catalog[row["rule"]]["structural_conditions"]
        required = {k: conditions["a_ring_" + k + "_count"] for k in ("hydroxy", "methoxy")
                    if "a_ring_" + k + "_count" in conditions}
        if required:
            trials.append(dict(rule=row["rule"], peak_id=row["peak_id"], a_ring=required,
                               formula_candidate_id=formula.candidate_id,
                               precursor_hypothesis_id=formula.precursor_hypothesis_id, limits=row["limits"]))
    return trials


def _compare(parent, basis, formula, hypothesis, links, record, catalog, allowed, strong, screens=()):
    """Propose a comparison order only when independent checks narrow a real tie."""
    options = {oid: counts for oid, counts in basis["whole_by_option"].items() if counts is not None}
    if (len(options) < 2 or parent.family_id != "flavonoid" or formula.mass_conflict
            or formula.window != "standard" or formula.ppm_abs > 5 or not catalog):
        return {}
    series = _methyl_series(links)
    if not series:
        return {}
    pid = series[0][0]
    audit = dict(formula_candidate_id=formula.candidate_id, precursor_hypothesis_id=hypothesis.hypothesis_id,
                 mass_convention=hypothesis.mass_convention, precursor_confirmed=hypothesis.confirmed,
                 loss_ids=[a.loss_candidate_id for _, a in series],
                 strong_product_ids=sorted({p for p, _ in series} & strong))
    reference = _matched_reference(record, formula, pid)
    if reference:
        audit["kg_reference"] = reference
    rules = list(_conditional_rules(record["scaffold_kg_rule_execution"], catalog, parent, formula, links, pid))
    if rules:
        basis["conditional_rules"] = rules
    # Do not infer OMe multiplicity from the number of products. A second
    # methyl-bearing product or a separately bound rule motivates considering
    # an OMe split. C-Me and other origins remain possible.
    needs = [r["minimum_added"] for r in rules if r["minimum_added"].get("methoxy")]
    # Automatically extracted reference cells are trace information only.
    # Their retrieval budget, inclusion or omission must not change the order.
    series_match = len(series) > 1
    if not needs and not series_match:
        return audit
    feasible = [oid for oid, counts in options.items() if counts["methoxy"]
                and all(counts[name] - basis["core"][name] >= n for req in needs for name, n in req.items())]
    preferred = None
    if len(feasible) == 1:
        preferred = feasible[0]
        basis["comparison"] = "另有条件性甲氧基通道" if needs else "多峰差量提示比较含甲氧基的等式拆分"
    elif (len(series) == 3 or (series_match and screens)) and hypothesis.adduct == "[M+H]+" and audit["strong_product_ids"]:
        row = _screening_row(record, formula, parent, options, allowed)
        exact = row and any(r.line == row["line"] and r.rule_ref == row["rule_ref"]
                            and r.subtype == parent.subtype for r in screens)
        if row and row["option_id"] in feasible and (len(series) == 3 or exact):
            preferred = row["option_id"]
            basis["screening_reference"] = row
            basis["comparison"] = "多峰差量与筛表中性式相容，仅在OH/OMe假设下优先比较"
            if exact:
                audit["exact_screening_line"] = row["line"]
    if preferred and any(options[preferred][name] - basis["core"][name] < n
                         for r in rules for name, n in r["minimum_added"].items()):
        basis["comparison"] = "条件性通道要求的基团数存在竞争解释，保留等式拆分"
    elif preferred and preferred not in basis.get("outside_aromatic_site_edits", ()):
        basis["preferred_option_id"] = preferred
        if not audit["strong_product_ids"]:
            basis["comparison"] += "。差量仅见弱峰，不能区分C-甲基来源"
    audit.update({k: basis[k] for k in ("preferred_option_id", "comparison", "screening_reference",
                                        "conditional_rules") if k in basis})
    return audit


def prepare_count_review(assessment, card, payload, records):
    """Annotate each open parent and retain hidden loss IDs only in the local audit."""
    record = next((r for r in reversed(records) if r.get("stage") == "S3"
                   and r.get("attempt_id") == assessment.attempt_id and r.get("status") == "returned"
                   and r.get("scaffold_kg_rule_execution")), {})
    parents = {s.candidate_id: s for s in assessment.candidates}
    formulas = {f.candidate_id: f for f in card.formula_candidates}
    hypotheses = {h.hypothesis_id: h for h in card.precursor_hypotheses}
    peaks = {p.peak_id: p.relative_intensity_pct for p in card.spectrum.peaks}
    tasks = {t["scaffold_candidate_id"]: t for t in payload["missing_branch_tasks"]}
    audits = {a.target_id: a for a in assessment.peak_audits}
    fids = {s["formula_candidate_id"] for s in payload["scaffolds"]}
    index = modification_loss_index(assessment, card, fids)
    kg, screens = decision_index(assessment, card, fids, links=index)
    visible = {r["candidate_id"]: r for r in
               (payload.get("fragment_relationships") or {}).get("formula_loss_candidates", ())}
    review, signals = {}, {}
    catalog = None
    for row in payload["scaffolds"]:
        sid, fid = row["candidate_id"], row["formula_candidate_id"]
        parent, formula = parents[sid], formulas[fid]
        hypothesis = hypotheses[formula.precursor_hypothesis_id]
        basis = _count_basis(parent, formula.formula)
        if not basis:
            continue
        row["count_basis"] = basis
        links = {lid: pair for lid, pair in index.get(fid, {}).items() if peaks[pair[0]] > 0
                 and pair[1].fragment_charge == (1 if hypothesis.adduct.endswith("+") else -1)}
        audit = audits.get(sid)
        verified = {pid: alt.loss_candidate_id for pid, (alt, sources) in kg.get(fid, {}).items()
                    if any(not s.subtypes or parent.subtype in s.subtypes for s in sources)}
        if verified:
            review[sid] = dict(kg_checked_losses=verified)
        missing = set(audit.unexplained_strong_peak_ids) if audit else set()
        no_anchor = audit and not peak_coverage(audit)["explained_strong_peak_count"]
        if audit and (no_anchor or missing.intersection(verified)):
            # Let the model inspect a short, visible, branch-specific entry point.
            # No program annotation is converted into a model assignment.
            anchors = []
            for lid, (pid, a) in links.items():
                relation = visible.get(lid)
                if (relation and (no_anchor or (pid in verified and pid in missing))
                        and a.source_kind == "precursor" and relation["from_fragment_id"] is None
                        and (peaks[pid] > audit.strong_threshold_pct or audit.spectrum_profile.get("weak_fragmentation"))
                        and relation["formula_candidate_id"] == fid and relation["to_fragment_id"] == a.fragment_candidate_id
                        and relation["observation_id"] == a.observation_id and relation["assignment_fields"]["peak_id"] == pid):
                    anchors.append(lid)
            if anchors:
                tasks[sid]["inspect_loss_ids"] = sorted(anchors, key=lambda lid: (
                    links[lid][0] not in verified, -peaks[links[lid][0]]))[:2]
                instruction = "。核对所列关系的assignment_fields，有依据才补peak_assignments"
                if instruction not in tasks[sid]["task"]:
                    tasks[sid]["task"] += instruction
        if (not record or not audit or not links
                or hypothesis.adduct != card.spectrum.declared_adduct
                or hypothesis.adduct not in ("[M+H]+", "[M-H]-")):
            continue
        if catalog is None:
            try:
                catalog = load_scaffold_rule_catalog()["rules"]
            except (OSError, sqlite3.Error, KeyError, ValueError):
                catalog = {}
        strong = {r.peak_id for r in audit.rows if r.is_strong and r.status != "precursor"}
        execution = record["scaffold_kg_rule_execution"]
        if getattr(assessment, "kg_decision_evidence", None):
            bound = {(pid, src.rule_key) for pid, (_, sources) in kg.get(fid, {}).items()
                     for src in sources if src.kind == "clause" and parent.subtype in src.subtypes}
            execution = dict(execution, checks=[dict(c, signals=[s for s in c["signals"]
                if (s["peak_id"], c["rule_key"]) in bound]) for c in execution.get("checks", ())])
        detail = _compare(parent, basis, formula, hypothesis, links,
                          dict(record, scaffold_kg_rule_execution=execution), catalog,
                          payload["allowed_evidence_ids"], strong, screens.get(fid, ()))
        trials = _ring_trials(execution, catalog, parent, formula, links) if catalog else []
        if trials or detail:
            review.setdefault(sid, {}).update(detail)
            if trials:
                review[sid]["ring_trials"] = trials
        if not detail:
            continue
        signals[fid] = dict(precursor_hypothesis_id=hypothesis.hypothesis_id,
            losses=[dict(peak_id=links[lid][0], from_peak_id=links[lid][1].from_peak_id,
                         formula=links[lid][1].loss_formula) for lid in detail["loss_ids"]])
        if preferred := basis.get("preferred_option_id"):
            row["composition_options"] = sorted(row["composition_options"], key=lambda o: o["option_id"] != preferred)
    if any("count_basis" in s for s in payload["scaffolds"]):
        payload["count_scope"] = _SCOPE
    if signals:
        payload["count_signals"] = signals
    return review


def count_review_record(state, scope, records, branches, generated):
    """Keep evidence for inherited parents on the final S4 receipt, off the wire."""
    s3_id = state.scaffold_assessment.attempt_id
    result = dict(s3_attempt_id=s3_id, branches=dict(branches), generated=generated)
    closed = set(scope["completed_scaffold_ids"])
    if closed and state.modification_assessment:
        previous = state.modification_assessment.attempt_id
        prior = next((r.get("modification_count_review", {}) for r in reversed(records)
                      if r.get("stage") == "S4" and r.get("attempt_id") == previous
                      and r.get("status") == "returned"), {})
        if prior.get("s3_attempt_id") == s3_id:
            kept = {k: v for k, v in prior["branches"].items() if k in closed}
            if kept:
                result["retained_from_attempt_id"] = previous
                result["branches"].update(kept)
    return result if result["branches"] or generated else {}


def _same_option(candidate, option):
    def counts(modifications):
        totals = Counter()
        for unit in modifications:
            totals[unit.name] += unit.count
        return totals
    return candidate.core_formula == option.core_formula and counts(candidate.modifications) == counts(option.modifications)


def count_supplements(assessment, payload, candidates, prior, submitted_ids):
    """Generate spare-slot proposals for the *same* parent. Reaudit in the normal S4 loop.

    Do not rescue a failed proposal, assume a position, or use the program-only
    ledger as a model assignment. Reserve a slot per missing parent before
    spending spare capacity on an alternative.
    """
    parents = {s.candidate_id: s for s in assessment.candidates}
    audits = {a.target_id: a for a in assessment.peak_audits}
    existing = {c.candidate_id for c in (*prior, *candidates)}
    remaining = 5 - len(existing)
    if remaining <= 0 or not any(usable_modification(c) for c in candidates):
        return
    targets = payload["scaffolds"]
    missing = {p["candidate_id"] for p in targets} - {c.scaffold_candidate_id for c in candidates}
    for row in sorted(targets, key=lambda r: r["candidate_id"] not in missing):
        sid = row["candidate_id"]
        parent = parents[sid]
        basis = row.get("count_basis")
        if not basis or not parent.evidence_refs or parent.applicability != "applicable":
            continue
        if sid in missing:
            if remaining <= 0 or len(parent.composition_options) != 1:
                continue
            option = parent.composition_options[0]
            if option.option_id in basis.get("outside_aromatic_site_edits", ()):
                continue
            source_id, source_audit = sid, audits.get(sid)
            reason = "only_registered_option"
        else:
            preferred = basis.get("preferred_option_id")
            if not preferred or remaining <= len(missing):
                continue
            option = next(o for o in parent.composition_options if o.option_id == preferred)
            plans = [c for c in candidates if c.scaffold_candidate_id == sid]
            if any(_same_option(c, option) for c in plans):
                continue
            base = next((c for c in plans if all(m.name in _GROUPS for m in c.modifications)
                         and usable_modification(c)), None)
            if not base:
                continue
            source_id, source_audit = base.candidate_id, base.peak_audit
            reason = "equivalent_composition"
        if (not source_audit or not source_audit.evidence_refs or source_audit.annotation_errors
                or source_audit.target_id != source_id):
            continue
        shared = [r for r in source_audit.rows if r.assignment and r.status == "composition_supported"
                  and r.evidence_layers.ion_formula == "pass" and not any(c.status == "fail" for c in r.checks)
                  and r.mass_match_tier == "strict" and r.evidence_layers.element_difference == "pass"
                  and r.assignment.explanation_basis == "composition_relation" and r.assignment.region == "unknown"
                  and not (r.assignment.rule_refs or r.assignment.rule_claims)]
        if not any(r.is_strong for r in shared):
            continue
        digest = hashlib.sha256((sid + "|" + option.option_id).encode()).hexdigest()[:16]
        cid = "s4-count-" + digest
        if cid in existing or cid in submitted_ids:
            continue
        remaining -= 1
        missing.discard(sid)
        existing.add(cid)
        yield dict(candidate_id=cid, scaffold_candidate_id=sid, composition_option_id=option.option_id,
                   evidence_refs=parent.evidence_refs, peak_assignments=tuple(r.assignment for r in shared)), dict(
            source_id=source_id, scaffold_candidate_id=sid, reason=reason, composition_option_id=option.option_id,
            shared_composition_peaks=[r.peak_id for r in shared])


def order_count_candidates(candidates, assessment, payload):
    """Move a usable comparison first within its parent only, retaining all other proposals."""
    parents = {s.candidate_id: s for s in assessment.candidates}
    for row in payload["scaffolds"]:
        preferred = row.get("count_basis", {}).get("preferred_option_id")
        if not preferred:
            continue
        sid = row["candidate_id"]
        option = next(o for o in parents[sid].composition_options if o.option_id == preferred)
        slots = [i for i, c in enumerate(candidates) if c.scaffold_candidate_id == sid
                 and all(m.name in _GROUPS for m in c.modifications) and usable_modification(c)]
        ordered = sorted((candidates[i] for i in slots), key=lambda c: not _same_option(c, option))
        for i, candidate in zip(slots, ordered):
            candidates[i] = candidate
