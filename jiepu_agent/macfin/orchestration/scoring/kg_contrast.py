"""Join S3 receipts to actual S5 graphs and score only independent S6 differences."""
from collections import defaultdict
from functools import lru_cache
from math import fsum

from ..kg.kg_decisions import decision_index
from ..assembly.modification_counts import _methyl_series
from ..kg.rule_checks import registered_rules
from ..scaffold.scaffold_composition_evidence import modification_loss_index
from .structure_contrast import cut_index, _witness, ion_signature


@lru_cache(maxsize=256)
def _features(smiles, subtype):
    from rdkit import Chem
    from ..reporting.prediction_records import POSITION_CORES, structure_positions
    mol = Chem.MolFromSmiles(smiles)
    if mol is None or subtype not in POSITION_CORES:
        return None
    positions = structure_positions(mol, subtype)
    if positions["status"] != "mapped_from_smiles":
        return None
    # The C4 carbonyl belongs to the mapped core, not to an arbitrary carbonyl.
    query = Chem.MolFromSmarts(POSITION_CORES[subtype])
    match = mol.GetSubstructMatch(query)
    mapped = {atom.GetAtomMapNum(): i for atom, i in zip(query.GetAtoms(), match)}
    if 4 not in mapped:
        return None
    c4 = mol.GetAtomWithIdx(mapped[4])
    facts = {f"a_ring_{name}_count": sum(p in {"5", "6", "7", "8"}
             for p in positions["named_positions"].get(name, ())) for name in ("hydroxy", "methoxy")}
    counts = positions["counts"]
    hydroxy = set(positions["named_positions"].get("hydroxy", ()))
    # Ring numbering can be reflected. Both ortho pairs about 4' describe the same requirement.
    facts.update(c3_hydroxy="3" in hydroxy,
                 b_ring_3_4_dihydroxy="4'" in hydroxy and bool({"3'", "5'"} & hydroxy),
                 b_ring_at_c3=3 in mapped and 101 in mapped and
                 mol.GetBondBetweenAtoms(mapped[3], mapped[101]) is not None)
    facts.update(c4_ketone=any(b.GetBondType() == Chem.BondType.DOUBLE and b.GetOtherAtom(c4).GetAtomicNum() == 8
                               for b in c4.GetBonds()), has_hydroxy=counts["hydroxy"] > 0,
                 polymethoxylated=counts["methoxy"] >= 2)
    return facts, counts


def _screen_matches(counts, screen):
    if counts["methyl"]:
        return False
    label = "+".join(("" if n == 1 else str(n)) + group for n, group in
                     ((counts["methoxy"], "OCH3"), (counts["hydroxy"], "OH")) if n)
    return label == screen.combination


def _rule_condition(rule, features):
    if not rule or not features:
        return None
    facts, counts = features
    required = rule["structural_conditions"]
    if not required or not required.keys() <= facts.keys():
        return None
    return all(facts[k] == v for k, v in required.items()) and all(
        counts.get(k, 0) >= n for k, n in rule["execution"]["minimum_modifications"].items())


def kg_context(state, candidates, *, links=None):
    """Join measurements once. The labels used by evaluation are never inputs."""
    assessment = state.scaffold_assessment
    receipt = getattr(assessment, "kg_decision_evidence", None)
    if not receipt or not candidates or not (receipt.signals or receipt.screening_rows):
        return {}
    card = state.facts_result.fact_card
    fids = {sc.formula_candidate_id for _, sc in candidates.values()}
    if links is None:
        links = modification_loss_index(assessment, card, fids)
    signals, screens = decision_index(assessment, card, fids, links=links)
    registry = registered_rules()
    formulas = {f.candidate_id: f for f in card.formula_candidates}
    hypotheses = {h.hypothesis_id: h for h in card.precursor_hypotheses}
    ctx = {}
    for cid, (structure, scaffold) in candidates.items():
        fid, subtype = scaffold.formula_candidate_id, scaffold.subtype
        if fid not in signals and fid not in screens:
            continue
        formula = formulas[fid]
        h = hypotheses[formula.precursor_hypothesis_id]
        idx = cut_index(structure.smiles, formula.formula)
        if idx is None:
            continue
        rows = [r for r in screens.get(fid, ()) if r.subtype == subtype]
        features = _features(structure.smiles, subtype)
        screen = next((r for r in rows if features and _screen_matches(features[1], r)), None)
        series = _methyl_series(links[fid]) if rows else []
        # A table row can guide counts only with two strict methyl steps
        # ending at the independently bound direct total on this branch.
        methyl = series[0] if len(series) == 3 else None
        data, blocked, conditional = {}, defaultdict(set), []
        for pid, (alt, sources) in signals.get(fid, {}).items():
            cells, clauses = [], {}
            for src in sources:
                if src.subtypes and subtype not in src.subtypes:
                    continue
                if src.kind != "clause":
                    cells.append(src)
                    continue
                rule = registry.get((src.source, src.rule_key))
                ok = _rule_condition(rule, features)
                if rule and rule["execution"].get("conditional_only"):
                    # Keep even a sub-threshold product visible to S6. Graph compatibility
                    # is not a successful rule claim or an independent scoring allowance.
                    conditional.append(dict(rule_key=src.rule_key, formula_candidate_id=fid,
                        precursor_hypothesis_id=h.hypothesis_id, peak_id=pid, graph_matches=ok,
                        fragment_id=alt.fragment_candidate_id, loss_id=alt.loss_candidate_id,
                        observation_id=alt.observation_id, limits=rule["execution"]["caution"]))
                    # Keep the result available for audit. The scoring intersection
                    # below excludes hints while allowing independent cut evidence.
                    if ok is not None:
                        clauses[src.rule_key] = ok
                    continue
                if ok is False:
                    blocked[pid].add(src.rule_key)
                if ok is None:
                    continue
                if (rule.get("neutral_losses") and rule["structural_conditions"].get("polymethoxylated")
                        and not (screen and methyl and methyl[0] != pid)):
                    continue
                clauses[src.rule_key] = ok
            if cells or clauses:
                data[pid] = dict(alt=alt, cells=cells, clauses=clauses)
        if methyl and features:
            pid, alt = methyl
            direct = [a for p, a in links[fid].values() if p == pid and a.source_kind == "precursor"]
            if len(direct) == 1:
                data.setdefault(pid, dict(alt=alt, cells=[], clauses={}))["screen"] = bool(screen)
        ctx[cid] = dict(fid=fid, h=h, index=idx, signals=data, blocked=blocked, screen=screen,
                        conditional_channels=conditional)
    return ctx


def _discrimination(peers, group, pid, alt):
    """Use comparable predicates only. Disjoint explanations stay unresolved."""
    ids = set(group)
    signals = {cid: peers[cid]["signals"][pid] for cid in ids}
    witnesses = {cid: _witness(peers[cid]["index"], alt.fragment_ion_formula, alt.fragment_charge)
                 for cid in ids}
    votes = {}
    if all(row["cells"] for row in signals.values()):
        votes["cell_and_cut"] = {cid for cid, hit in witnesses.items() if hit}
    shared = set.intersection(*(set(row["clauses"]) for row in signals.values()))
    shared.difference_update(check["rule_key"] for cid in ids
                             for check in peers[cid].get("conditional_channels", ()) if check["peak_id"] == pid)
    for key in sorted(shared):
        votes[key] = {cid for cid, row in signals.items() if row["clauses"][key]}
    if all("screen" in row for row in signals.values()):
        votes["SM-3_and_methyl_series"] = {cid for cid, row in signals.items() if row["screen"]}
    discriminating = {key: group for key, group in votes.items() if group and group != ids}
    if not discriminating:
        return {}, "no_difference"
    winners = set.intersection(*discriminating.values())
    if not winners:
        return {}, "conflicting_support"
    evidence = {}
    for cid in winners:
        note = dict(methods=list(discriminating))
        if "cell_and_cut" in discriminating:
            note.update(witnesses[cid], cells=[dict(source=s.source, line=s.line, kind=s.kind)
                                               for s in signals[cid]["cells"]])
        if peers[cid].get("screen") and ("SM-3_and_methyl_series" in discriminating
                                         or shared.intersection(discriminating)):
            screen = peers[cid]["screen"]
            note["screening"] = dict(rule_ref=screen.rule_ref, line=screen.line)
        evidence[cid] = note
    return evidence, "compared"


def compare_kg_graphs(state, rows, branches, ctx, cfg):
    """Supplement the existing graph comparison, conserving a single per-ion allowance."""
    groups = defaultdict(dict)
    for row in rows:
        cid = row["candidate_id"]
        if cid in branches:
            groups[branches[cid]][cid] = row["dimensions"]
    factors = cfg["assignment_factors"]
    headroom = factors["medium"] - factors["weak"]
    if not ctx or headroom <= 0 or not cfg["weights"]["peak_explainability"]:
        return {}
    result = {}
    for fid, group in groups.items():
        if len(group) < 2 or not group.keys() <= ctx.keys():
            continue
        scores = [d["peak_explainability"] for d in group.values()]
        if any(p.get("evaluation_basis") != "strong_products" for p in scores):
            continue
        h = ctx[next(iter(group))]["h"]
        products = {p.peak_id: float(p.relative_intensity_pct) for p in state.facts_result.fact_card.spectrum.peaks
                    if p.mz < h.mz and p.relative_intensity_pct > 0}
        total = fsum(products.values())
        common = set.intersection(*(set(ctx[cid]["signals"]) for cid in group))
        if not total or not common:
            continue
        ruled = {pid for p in scores for key in ("scored_rule_peak_ids", "scored_expanded_rule_peak_ids")
                 for pid in p[key]}
        ruled.update(pid for d in group.values() for key in ("strict_rule_peak_ids", "expanded_rule_peak_ids")
                     for pid in d["chemical_evidence"][key])
        reserved = {pid for p in scores for pid in p.get("reserved_peak_ids", ())}
        used = {pid for p in scores for pid in p.get("graph_contrast", {}).get("compared_peak_ids", ())}
        # Reserve even a weaker duplicate's signature if a previous dimension
        # already used it. Intensity order must not reopen that allowance.
        seen = {ion_signature(ctx[cid]["signals"][pid]["alt"]) for cid in group
                for pid in ruled | reserved | used if pid in ctx[cid]["signals"]}
        checks, support = {}, defaultdict(list)
        for pid in sorted(common, key=lambda p: (-products.get(p, 0), p)):
            alt = ctx[next(iter(group))]["signals"][pid]["alt"]
            signature = ion_signature(alt)
            if pid in ruled or pid in reserved or pid in used:
                checks[pid] = ("already_rule_scored" if pid in ruled else
                               "already_branch_compared" if pid in reserved else "already_graph_compared")
            elif products.get(pid, 0) <= cfg["strong_threshold_pct"]:
                checks[pid] = "weak_product"
            elif signature in seen:
                checks[pid] = "duplicate_ion"
            else:
                winners, checks[pid] = _discrimination(ctx, group, pid, alt)
                for cid, evidence in winners.items():
                    support[cid].append(dict(peak_id=pid, intensity=products[pid], fragment_id=alt.fragment_candidate_id,
                        ion=alt.fragment_ion_formula, loss_id=alt.loss_candidate_id, observation_id=alt.observation_id,
                        evidence_refs=list(alt.evidence_refs), **evidence))
            seen.add(signature)
        for cid in group:
            hits = support[cid]
            result[cid] = dict(formula_candidate_id=fid, precursor_hypothesis_id=h.hypothesis_id,
                product_intensity=total, checks=checks, support=hits, scope="conditional_kg_compatibility",
                additional_peak_points=round(100 * headroom * fsum(i["intensity"] for i in hits) / total, 4))
    return result
