"""Complementary S6 branch-level scoring inputs independent of model text.

KG clauses and compiled table cells are audited via kg_decisions/kg_contrast.
This module handles the two complementary cross-branch checks not covered there:
1) Same-reference dual named-loss + m/z strict relative channels across subtypes.
2) Strict strong CH3 + CH4O direct-loss pair for O-methylation vs C-methylation splits.
"""
from collections import defaultdict

from ..spectrum.calculations import calc
from ..assembly.modification_counts import _count_basis, _same_option
from ..scaffold.scaffold_channel_alignment import reference_channel_losses
from ..core.schemas import CountPreference
from ..spectrum.spectrum_evidence import channel_evidence


def _support(kind, pid, alt, refs, **details):
    return dict(kind=kind, peak_id=pid, fragment_id=alt.fragment_candidate_id,
                loss_id=alt.loss_candidate_id, observation_id=alt.observation_id,
                loss_formula=alt.loss_formula, evidence_refs=sorted(set(alt.evidence_refs).union(refs)), **details)


def _aligned_channels(parents, adduct, peaks, direct, tool_refs):
    """An absolute table hit AND the same strict named loss, unique in comparable tables."""
    tables = {p.subtype: calc._CLASS_TO_TABLE.get(p.subtype) for p in parents}
    channels = {name: reference_channel_losses(table, adduct) for name, table in tables.items()}
    if len(tables) < 2 or not all(channels.values()):
        return
    listed = defaultdict(set)
    for name, mapping in channels.items():
        for loss in mapping.values():
            listed[loss].add(name)
    for parent in parents:
        name = parent.subtype
        refs = {ref for check in parent.evaluation_checks if check.status == "pass"
                and check.check_id == parent.candidate_id + ":diagnostic_channels"
                and check.target_id == parent.candidate_id for ref in check.evidence_refs if ref in tool_refs}
        if not refs:
            continue
        hits, _, _ = channel_evidence(calc, tables[name], peaks, adduct, capture_source=True)
        aligned = defaultdict(dict)
        for hit in hits:
            pid, channel = hit["peak_id"], hit["channel"]
            alt = direct.get(pid)
            if not alt or channels[name].get(channel) != alt.loss_formula or not hit["compound"]:
                continue
            aligned[hit["compound"]].setdefault(alt.loss_formula, hit)
        # One paid discriminator, corroborated by another loss of that standard.
        # The other subtype's unlisted channel is unknown, never a penalty.
        choices = [(hit, group) for group in aligned.values() if len(group) > 1
                   for loss, hit in group.items() if listed[loss] == {name}]
        if choices:
            hit, group = max(choices, key=lambda pair: (pair[0]["obs_int"], pair[0]["peak_id"]))
            pid = hit["peak_id"]
            other = next(h["peak_id"] for h in group.values() if h["peak_id"] != pid)
            yield parent.candidate_id, _support("aligned_relative", pid, direct[pid], refs,
                channel=hit["channel"], reference_table=tables[name], reference_compound=hit["compound"],
                corroboration=_support("anchor", other, direct[other], (),
                    channel=group[direct[other].loss_formula]["channel"]), compared_subtypes=sorted(tables))


def count_preferences(receipt):
    """Keep only the linked S4 comparison, including evidence retained on repair."""
    return tuple(CountPreference(scaffold_candidate_id=sid, **{field: row[field] for field in (
        "formula_candidate_id", "precursor_hypothesis_id", "preferred_option_id", "loss_ids")})
        for sid, row in receipt.get("branches", {}).items() if row.get("preferred_option_id"))


def _count_split(parent, formula, mods, preference):
    """Only compare registered, equivalent splits which actually compete in S5."""
    basis = _count_basis(parent, formula.formula)
    if not basis:
        return set()
    available = {}
    for mod in mods:
        for option in parent.composition_options:
            counts = basis["whole_by_option"][option.option_id]
            if (counts and option.option_id not in basis.get("outside_aromatic_site_edits", ())
                    and mod.composition_option_id in (None, option.option_id) and _same_option(mod, option)):
                available[mod.candidate_id] = (counts["methoxy"], option.option_id)
    if not any(n == 0 for n, _ in available.values()):
        return set()
    return {mid for mid, (n, oid) in available.items() if n > 0 and oid == preference.preferred_option_id}


def branch_support(state, entries, links, cfg):
    """Produce per-graph offers. Only the shared peak allocator can award points."""
    card = state.facts_result.fact_card
    tools = {e.evidence_id: e.description for e in card.evidence + state.evidence_registry if e.kind == "tool"}
    hypotheses = {h.hypothesis_id: h for h in card.precursor_hypotheses}
    peaks = [p.model_dump() for p in card.spectrum.peaks]
    result = defaultdict(list)
    for fid, group in entries.items():
        formula = group[0][3]
        hyp = hypotheses.get(formula.precursor_hypothesis_id)
        if (len(group) < 2 or not hyp or formula.mass_conflict or formula.window != "standard"
                or formula.ppm_abs > 5 or hyp.adduct != card.spectrum.declared_adduct
                or hyp.adduct not in ("[M+H]+", "[M-H]-")):
            continue
        strong = {p.peak_id: float(p.relative_intensity_pct) for p in card.spectrum.peaks
                  if float(p.mz) < float(hyp.mz) - .01 and p.relative_intensity_pct > cfg["strong_threshold_pct"]}
        anchors = defaultdict(list)
        for pid, alt in links.get(fid, {}).values():
            if pid in strong and alt.source_kind == "precursor":
                anchors[pid].append(alt)
        direct = {pid: rows[0] for pid, rows in anchors.items() if len(rows) == 1
                  and rows[0].fragment_charge == (1 if hyp.adduct.endswith("+") else -1)
                  and rows[0].evidence_refs and set(rows[0].evidence_refs) <= tools.keys()}
        if not direct:
            continue
        parents = {sc.candidate_id: sc for _, _, sc, _ in group}
        channels = defaultdict(list)
        for sid, offer in _aligned_channels(parents.values(), hyp.adduct, peaks, direct,
                                            {k for k, v in tools.items() if v == "evaluate_scaffold"}):
            channels[sid].append(offer)
        # Two distinct strict products. CH3 alone or repeated CH3 cannot distinguish
        # O-methylation from C-methylation. Count the CH4O endpoint once, never infer n.
        preferred = {}
        for preference in state.modification_assessment.count_preferences:
            sid = preference.scaffold_candidate_id
            if (preference.formula_candidate_id != fid or preference.precursor_hypothesis_id != hyp.hypothesis_id
                    or sid not in parents or len(preference.loss_ids) != 2):
                continue
            losses = {a.loss_formula: p for p, a in direct.items() if a.loss_candidate_id in preference.loss_ids}
            if losses.keys() != {"CH3", "CH4O"}:
                continue
            mods = {m.candidate_id: m for _, m, sc, _ in group if sc.candidate_id == sid}
            for mid in _count_split(parents[sid], formula, mods.values(), preference):
                preferred[mid] = losses
        for structure, mod, sc, _ in group:
            offers = result[structure.candidate_id]
            features = structure.structure_features
            if (features and features.consistency_status == "pass" and features.evidence_refs
                    and all(tools.get(r) == "validate_structure" for r in features.evidence_refs)
                    and mod.candidate_id in preferred and features.counts.get("methoxy")):
                losses = preferred[mod.candidate_id]
                pid, other = losses["CH4O"], losses["CH3"]
                offers.append(_support("methyl_pair", pid, direct[pid],
                    [*features.evidence_refs, *direct[other].evidence_refs],
                    composition_option_id=mod.composition_option_id,
                    corroboration=_support("anchor", other, direct[other], ())))
            offers.extend(channels[sc.candidate_id])
    return result
