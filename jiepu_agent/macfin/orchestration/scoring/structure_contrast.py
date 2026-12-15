"""S6 tie resolution by observed product compositions on candidate graphs.

Only the extra graph compatibility is scored. No virtual peak, absence penalty,
mechanistic assignment or position claim is inferred from a cut.
"""
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import combinations
from math import fsum

from ..spectrum.calculations import formula_counts
from ..scaffold.scaffold_composition_evidence import modification_loss_index


def _signature(counts):
    return tuple(sorted((e, n) for e, n in counts.items() if n))


@lru_cache(maxsize=256)
def cut_index(smiles, formula):
    """Index connected sides of one bridge cut or two cuts on the same ring.

    Atom H counts are read on the original graph, before any implicit capping.
    A witness refers to bond indices of the input SMILES, never a renumbered graph.
    Return None for unsupported graphs so the whole comparison can abstain.
    """
    from rdkit import Chem
    mol = Chem.MolFromSmiles(smiles)
    if mol is None or not 6 <= mol.GetNumAtoms() <= 64 or len(Chem.GetMolFrags(mol)) != 1:
        return None
    atoms = list(mol.GetAtoms())
    if any(a.GetSymbol() not in ("C", "N", "O") or a.GetIsotope() or a.GetFormalCharge()
           or a.GetNumRadicalElectrons() for a in atoms):
        return None
    total = Counter(a.GetSymbol() for a in atoms)
    total["H"] = sum(a.GetTotalNumHs() for a in atoms)
    if _signature(total) != _signature(formula_counts(formula)):
        return None
    graph = [[] for _ in atoms]
    cuts = set()
    for bond in mol.GetBonds():
        a, b, index = bond.GetBeginAtomIdx(), bond.GetEndAtomIdx(), bond.GetIdx()
        graph[a].append((b, index))
        graph[b].append((a, index))
        if not bond.IsInRing() and bond.GetBondType() == Chem.BondType.SINGLE:
            cuts.add((index,))
    oxygen_ring_cuts = set()
    for ring in mol.GetRingInfo().BondRings():
        members = {i for j in ring for i in (mol.GetBondWithIdx(j).GetBeginAtomIdx(),
                                               mol.GetBondWithIdx(j).GetEndAtomIdx())}
        # No calibrated way to assign aromatic substitution positions by
        # splitting an all-carbon aromatic ring.
        if all(atoms[i].GetIsAromatic() and atoms[i].GetAtomicNum() == 6 for i in members):
            continue
        pairs = set(combinations(sorted(ring), 2))
        cuts.update(pairs)
        if len(ring) == 6 and sorted(atoms[i].GetSymbol() for i in members) == ["C"] * 5 + ["O"]:
            oxygen_ring_cuts.update(pairs)
        if len(cuts) > 512:
            return None
    result = {}
    for cut in sorted(cuts, key=lambda c: (len(c), c)):
        seen, stack = {0}, [0]
        while stack:
            for other, edge in graph[stack.pop()]:
                if edge not in cut and other not in seen:
                    stack.append(other)
                    seen.add(other)
        # Do not rank on tiny terminal losses or still-connected fused rings.
        if min(len(seen), len(atoms) - len(seen)) < 3:
            continue
        part = Counter(atoms[i].GetSymbol() for i in seen)
        part["H"] = sum(atoms[i].GetTotalNumHs() for i in seen)
        for side, retained in ((part, seen), (total - part, set(range(len(atoms))) - seen)):
            result.setdefault(_signature(side), cut)
            if cut in oxygen_ring_cuts:
                # Sensitivity check only. A cut-end H can move to the other
                # side, conserving the parent inventory. Never a positive vote.
                for delta in (-1, 1):
                    if any((i in retained) == (delta < 0) and atoms[i].GetTotalNumHs()
                           and any(edge in cut for _, edge in graph[i]) for i in range(len(atoms))):
                        moved = side.copy()
                        moved["H"] += delta
                        result.setdefault(("alternative", _signature(moved)), (cut, delta))
    return result


def _witness(index, ion, charge, *, alternatives=False):
    # Undo only the declared adduct. A hypothetical hydrogen rearrangement
    # cannot supply a difference between competing structures.
    composition = formula_counts(ion)
    composition["H"] = composition.get("H", 0) - charge
    if composition["H"] < 0:
        return None
    cut = index.get(_signature(composition))
    if cut:
        return dict(bond_indices=list(cut), hydrogen_transfer=0)
    if alternatives and (other := index.get(("alternative", _signature(composition)))):
        return dict(bond_indices=list(other[0]), hydrogen_transfer=other[1])
    return None


def ion_signature(alt):
    return _signature(formula_counts(alt.fragment_ion_formula)), alt.fragment_charge


def _differences(indices, signals, *, rejected=None):
    """One vote per observed composition. An unresolved formula never votes."""
    seen = set()
    for pid, intensity, alt in sorted(signals, key=lambda item: (-item[1], item[0])):
        ion = alt.fragment_ion_formula
        signature = ion_signature(alt)
        if signature in seen:
            continue
        seen.add(signature)
        matches = {cid: _witness(index, ion, alt.fragment_charge, alternatives=True) for cid, index in indices.items()}
        if any(match and match["hydrogen_transfer"] for match in matches.values()):
            if rejected is not None:
                rejected.append(dict(peak_id=pid, fragment_id=alt.fragment_candidate_id,
                    loss_id=alt.loss_candidate_id, observation_id=alt.observation_id,
                    evidence_refs=list(alt.evidence_refs), matches=matches))
            continue
        if any(matches.values()) and not all(matches.values()):
            yield pid, intensity, alt, matches


def _select_differences(differences, common_strong):
    """Prioritize audited strong peaks. A lone weak or unassigned peak never wins.

    Secondary evidence needs two different heavy-atom partitions picking out
    exactly the same subset. Complementary sides of the same cut count once.
    Conflicting replicated subsets remain unresolved.
    """
    primary = {}
    strong_subsets = set()
    groups = defaultdict(dict)
    for row in differences:
        _, _, alt, matches = row
        subset = frozenset(cid for cid, witness in matches.items() if witness)
        sides = []
        for formula in (alt.fragment_ion_formula, alt.loss_formula):
            atoms = formula_counts(formula)
            atoms.pop("H", None)
            sides.append(_signature(atoms))
        partition = tuple(sorted(sides))
        if row[0] in common_strong:
            strong_subsets.add(subset)
            primary.setdefault(partition, row)
        groups[subset].setdefault(partition, row)
    if len(strong_subsets) > 1:
        # A nested subset could otherwise turn one additional, unreplicated
        # observation into a unique winner over an equally supported rival.
        return [], "unresolved"
    if primary:
        return list(primary.values()), "audited_strong"
    supported = [list(rows.values()) for rows in groups.values() if len(rows) >= 2]
    return (supported[0], "concordant_partitions") if len(supported) == 1 else ([], "unresolved")


def preview_coverage(smiles, existing, formula, signals):
    """Guide one S5 sample toward uncovered strong products within the existing pool."""
    if not signals or len(smiles) < 2:
        return {}
    anchors = [cut_index(s, formula) for s in existing]
    indices = {s: cut_index(s, formula) for s in smiles}
    if any(index is None for index in (*indices.values(), *anchors)):
        return {}
    coverage = defaultdict(dict)
    for pid, intensity, alt, matches in _differences(indices, signals):
        if any(_witness(index, alt.fragment_ion_formula, alt.fragment_charge) for index in anchors):
            continue
        for candidate, match in matches.items():
            if match:
                coverage[candidate][pid] = intensity
    best = max((fsum(hits.values()) for hits in coverage.values()), default=0)
    return {s: sorted(hits) for s, hits in coverage.items() if fsum(hits.values()) == best}


def compare_tied_graphs(state, rows, branch_by_id, cfg, *, links=None, audit=None):
    """Return per-candidate audit details for tied leaders on a single branch."""
    if len(rows) < 2 or not state.scaffold_assessment:
        return {}
    best = max(r["overall_score"] for r in rows)
    leaders = [r for r in rows if r["overall_score"] == best]
    if len(leaders) < 2:
        return {}
    ids = {r["candidate_id"] for r in leaders}
    branches = {branch_by_id.get(cid) for cid in ids}
    if None in branches or len(branches) != 1:
        return {}
    fid, = branches
    card = state.facts_result.fact_card
    formula = next((f for f in card.formula_candidates if f.candidate_id == fid), None)
    if not formula or formula.mass_conflict or formula.window != "standard":
        return {}
    hypothesis = next((h for h in card.precursor_hypotheses
                       if h.hypothesis_id == formula.precursor_hypothesis_id), None)
    if not hypothesis or hypothesis.adduct != card.spectrum.declared_adduct:
        return {}
    charge = {"[M+H]+": 1, "[M-H]-": -1}.get(hypothesis.adduct)
    factors = cfg["assignment_factors"]
    headroom = factors["medium"] - factors["weak"]
    if not charge or headroom <= 0 or not cfg["weights"]["peak_explainability"]:
        return {}
    peaks = [r["dimensions"]["peak_explainability"] for r in leaders]
    if any(p.get("evaluation_basis") != "strong_products" for p in peaks):
        return {}
    common = set.intersection(*(set(p["scored_composition_peak_ids"]) for p in peaks))
    ruled = {pid for p in peaks for k in ("scored_rule_peak_ids", "scored_expanded_rule_peak_ids")
             for pid in p[k]}
    ruled.update(pid for p in peaks for pid in p.get("reserved_peak_ids", ()))
    if cfg.get("kg_contrast") and getattr(state.scaffold_assessment, "kg_decision_evidence", None):
        ruled.update(pid for row in leaders for k in ("strict_rule_peak_ids", "expanded_rule_peak_ids")
                     for pid in row["dimensions"]["chemical_evidence"][k])
    products = {p.peak_id: float(p.relative_intensity_pct) for p in card.spectrum.peaks
                if p.mz < hypothesis.mz and p.relative_intensity_pct > 0}
    strong = {pid for pid, value in products.items() if value > cfg["strong_threshold_pct"]}
    if not common.intersection(strong):
        return {}
    # Recheck the S3 ledger against the original measurements, not the bounded
    # text sent to the model. Require a unique, strict, direct precursor route.
    anchors = defaultdict(list)
    if links is None:
        links = modification_loss_index(state.scaffold_assessment, card, {fid})
    for pid, alt in links.get(fid, {}).values():
        if (pid in products and pid not in ruled and alt.source_kind == "precursor"
                and alt.fragment_charge == charge and alt.evidence_refs):
            anchors[pid].append(alt)
    signals = [(pid, products[pid], values[0]) for pid, values in anchors.items() if len(values) == 1]
    if not signals:
        return {}
    indices = {s.candidate_id: cut_index(s.smiles, formula.formula)
               for s in state.structure_candidates.candidates if s.candidate_id in ids}
    if indices.keys() != ids or any(index is None for index in indices.values()):
        return {}
    rejected = []
    eligible = list(_differences(indices, signals, rejected=rejected))
    differences, basis = _select_differences(eligible, common & strong)
    if audit is not None and (eligible or rejected):
        audit.update(candidate_ids=sorted(ids), hydrogen_alternatives=rejected,
                     considered_peak_ids=[r[0] for r in eligible], status="inconsistent_or_insufficient")
    if not differences:
        return {}
    total = fsum(products.values())
    # Secondary signals carry only the configured weak fraction of the uplift.
    if basis == "concordant_partitions":
        headroom *= factors["weak"]
    result = {}
    for cid in ids:
        support = [dict(peak_id=pid, intensity=intensity, fragment_id=alt.fragment_candidate_id,
                        ion=alt.fragment_ion_formula, loss_id=alt.loss_candidate_id,
                        observation_id=alt.observation_id, evidence_refs=list(alt.evidence_refs), **matches[cid])
                   for pid, intensity, alt, matches in differences if matches[cid]]
        extra = headroom * 100 * fsum(row["intensity"] for row in support) / total
        result[cid] = dict(method="connected_cut_v2", formula_candidate_id=fid,
            precursor_hypothesis_id=hypothesis.hypothesis_id, adduct=hypothesis.adduct,
            base_total_score=best, product_intensity=total, basis=basis, additional_peak_points=round(extra, 4),
            compared_peak_ids=[d[0] for d in differences], support=support, scope="conditional_graph_compatibility")
    # Compare the winning subset to its closest rival. Intense products
    # compatible with both graphs cancel out, even in a multi-peak comparison.
    gains = sorted({row["additional_peak_points"] for row in result.values()}, reverse=True)
    if len(gains) < 2:
        return {}
    margin = (gains[0] - gains[1]) * cfg["weights"]["peak_explainability"] / 100
    minimum = cfg.get("graph_min_margin", 0)
    if audit is not None:
        audit.update(total_score_margin=round(margin, 6), minimum_margin=minimum,
                     status="below_margin" if margin < minimum else "accepted")
    if margin < minimum:
        return {}
    for row in result.values():
        row.update(total_score_margin=round(margin, 6), minimum_margin=minimum)
    return result
