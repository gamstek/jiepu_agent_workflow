"""Join strict precursor fragments to S5 plans. All site suggestions are local to sampling."""
from dataclasses import dataclass

from ..spectrum.analysis_tools import CORE_SMILES
from .kg_compiled import compiled_matches, site_hints_from_matches
from .kg_decisions import decision_index
from .rule_checks import registered_rules
from ..scaffold.scaffold_composition_evidence import modification_loss_index
from .scaffold_rule_execution import _observed_products


@dataclass(frozen=True)
class SamplingBranch:
    hypothesis_id: str
    formula: str
    products: dict
    verified: dict


def sampling_index(assessment, card, fids):
    """Build once per assembly attempt. Include channels outside the S3 retrieval budget."""
    receipt = getattr(assessment, "kg_decision_evidence", None)
    if not receipt or receipt.attempt_id != assessment.attempt_id or not fids:
        return {}
    unique = set()
    links = modification_loss_index(assessment, card, fids, unique_direct=unique)
    signals, _ = decision_index(assessment, card, fids, links=links)
    hypotheses = {h.hypothesis_id: h for h in card.precursor_hypotheses}
    branches = {}
    for f in card.formula_candidates:
        fid = f.candidate_id
        h = hypotheses.get(f.precursor_hypothesis_id)
        if (fid not in links or f.mass_conflict or f.window != "standard" or f.ppm_abs > 5
                or not h or h.mz is None or h.adduct != card.spectrum.declared_adduct):
            continue
        products = {pid: float(value) for pid, value in _observed_products(card, h.mz).items()}
        verified = {}
        for lid, (pid, alt) in links[fid].items():
            if pid not in products or (fid, pid, lid) not in unique:
                continue
            # The table compiler rechecks its own sources. Only registered
            # clauses and graph cuts require a matching S3 signal as well.
            verified[pid] = signals.get(fid, {}).get(pid, (alt, ()))
        if verified:
            branches[fid] = SamplingBranch(h.hypothesis_id, f.formula, products, verified)
    return branches


def plan_sampling(branch, parent, plan, spectrum, strong_ids, trials):
    if (not branch or parent.family_id != "flavonoid" or parent.subtype != plan.get("core_subtype")
            or parent.core_smiles != CORE_SMILES.get(parent.subtype)):
        return (), (), (), {}
    hits = compiled_matches(plan, branch.verified, adduct=spectrum.declared_adduct,
                            intensities=branch.products, instrument=spectrum.instrument,
                            collision_energy_description=spectrum.collision_energy_description,
                            target_formula=branch.formula)
    hints = list(site_hints_from_matches(hits))
    signals, confirmed_trials = [], []
    for pid, (alt, sources) in branch.verified.items():
        active = [s for s in sources if not s.subtypes or parent.subtype in s.subtypes]
        if active and pid in strong_ids:
            signals.append((pid, branch.products[pid], alt))
        for source in active:
            if source.kind != "clause":
                continue
            rule = registered_rules().get((source.source, source.rule_key))
            if not rule:
                continue
            conditions = rule["structural_conditions"]
            counts = {name: conditions[key] for name in ("hydroxy", "methoxy")
                      if (key := "a_ring_" + name + "_count") in conditions}
            if counts:
                confirmed_trials.extend(t for t in trials if t["peak_id"] == pid and t["rule"] == source.rule_key
                                        and t["precursor_hypothesis_id"] == branch.hypothesis_id
                                        and t["formula_candidate_id"] == parent.formula_candidate_id
                                        and t["a_ring"] == counts)
            if conditions.get("b_ring_3_4_dihydroxy") and plan["expected_edits"].get("hydroxy", 0) >= 2:
                hints.append(dict(peak_id=pid, ring="B", counts={"hydroxy": 2}, minimum=True,
                                  positions={"hydroxy": ["3'", "4'"]}, intensity=branch.products[pid],
                                  source=source.source, rule_key=source.rule_key, sha256=source.sha256,
                                  unknown_conditions=source.unknown_conditions))
    audit = dict(formula_candidate_id=parent.formula_candidate_id, precursor_hypothesis_id=branch.hypothesis_id,
                 plan_id=plan.get("plan_id"), direct_peak_count=len(branch.verified), table_matches=hits,
                 site_hints=hints, use="sampling_only")
    return signals, confirmed_trials, hints, audit
