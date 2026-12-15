"""Publish conditional composition differences from verified FactCard records."""

from collections import defaultdict
from collections.abc import Iterable

from ..spectrum.peak_evidence import composition_relation_check
from ..core.schemas import FactCard, PeakAssignment, ScaffoldCompositionAlternative, ScaffoldCompositionEvidence
from ..spectrum.spectrum_evidence import fragment_mass_tier


def _records_by_id(records, field):
    return {getattr(record, field): record.model_dump() for record in records}


def program_composition_evidence(
    card: FactCard, active_formula_ids: Iterable[str],
) -> tuple[ScaffoldCompositionEvidence, ...]:
    """Verify all computed composition relations for active hypotheses."""
    active = set(active_formula_ids)
    if not active or not card.formula_loss_candidates:
        return ()

    formulas = _records_by_id(card.formula_candidates, "candidate_id")
    hypotheses = _records_by_id(card.precursor_hypotheses, "hypothesis_id")
    fragments = _records_by_id(card.fragment_formula_candidates, "candidate_id")
    observations = _records_by_id(card.neutral_losses, "observation_id")
    peaks = _records_by_id(card.spectrum.peaks, "peak_id")
    grouped = defaultdict(list)
    for record in card.formula_loss_candidates:
        if record.formula_candidate_id not in active:
            continue
        loss = record.model_dump()
        loss_id = record.candidate_id
        formula = formulas[loss["formula_candidate_id"]]
        hypothesis_id = formula["precursor_hypothesis_id"]
        observation = observations[loss["observation_id"]]
        if observation["precursor_hypothesis_id"] != hypothesis_id:
            continue
        hypothesis = hypotheses[hypothesis_id]
        target = fragments[loss["to_fragment_id"]]
        from_fragment_id = loss["from_fragment_id"]
        source = fragments.get(from_fragment_id)
        if (fragment_mass_tier(target) != "strict"
                or (from_fragment_id is not None and fragment_mass_tier(source) != "strict")):
            continue
        assignment_ref = {"loss_observation_id": loss["observation_id"]}
        valid, _ = composition_relation_check(assignment_ref, target, loss, fragments, observations, peaks,
                                              formula["candidate_id"], precursor_mz=hypothesis["mz"],
                                              adduct=hypothesis["adduct"], formulas=(formula,),
                                              precursor_hypotheses=(hypothesis,))
        if not valid:
            continue
        facts = (loss, observation, target, formula, hypothesis) if source is None else (
            loss, observation, target, formula, hypothesis, source)
        refs = tuple(dict.fromkeys(ref for fact in facts for ref in fact["evidence_refs"]))
        if not refs:
            continue
        from_peak_id = observation["from_peak_id"]
        source_mz = hypothesis["mz"] if source is None else peaks[from_peak_id]["mz"]
        grouped[(formula["candidate_id"], hypothesis_id, target["peak_id"])].append(
            ScaffoldCompositionAlternative(loss_candidate_id=loss_id, observation_id=loss["observation_id"],
                loss_formula=loss["loss_formula"], loss_exact_mass=loss["exact_mass"],
                observed_delta_da=observation["delta_da"], error_mda=loss["error_mda"],
                source_kind="precursor" if source is None else "fragment", source_mz=source_mz,
                from_peak_id=from_peak_id, from_fragment_id=from_fragment_id,
                fragment_ion_formula=target["ion_formula"], fragment_candidate_id=target["candidate_id"],
                fragment_charge=target["charge"], evidence_refs=refs))

    return tuple(ScaffoldCompositionEvidence(formula_candidate_id=formula_id, precursor_hypothesis_id=hypothesis_id,
        peak_id=peak_id, observed_mz=peaks[peak_id]["mz"], alternatives=tuple(alternatives))
        for (formula_id, hypothesis_id, peak_id), alternatives in grouped.items())


def preserve_rule_hypothesis_compositions(candidates, audits, composition_evidence):
    """Keep a separately verified loss even if the model described it as a rule hypothesis."""
    branch_by_candidate = {candidate.candidate_id: candidate.formula_candidate_id for candidate in candidates}
    by_binding = {(group.formula_candidate_id, group.peak_id, relation.loss_candidate_id): relation
                  for group in composition_evidence for relation in group.alternatives}
    updates = []
    for index, audit in enumerate(audits):
        if audit.target_id not in branch_by_candidate:
            continue
        formula_id = branch_by_candidate[audit.target_id]
        rows = []
        for row in audit.rows:
            proposal = row.assignment
            if (not proposal or proposal.explanation_basis != "rule_hypothesis"
                    or row.program_composition_assignment or proposal.peak_id != row.peak_id):
                rows.append(row)
                continue
            verified = by_binding.get((formula_id, row.peak_id, proposal.loss_candidate_id))
            if (verified is None or proposal.fragment_candidate_id != verified.fragment_candidate_id
                    or proposal.loss_observation_id not in (None, verified.observation_id)):
                rows.append(row)
                continue
            composition = PeakAssignment(peak_id=row.peak_id, fragment_candidate_id=verified.fragment_candidate_id,
                loss_candidate_id=verified.loss_candidate_id, loss_observation_id=verified.observation_id,
                channel="程序核验的严格组成差量", explanation_basis="composition_relation",
                evidence_refs=verified.evidence_refs)
            rows.append(row.model_copy(update={"program_composition_assignment": composition}))
            updates.append(dict(candidate_id=audit.target_id, peak_id=row.peak_id,
                                loss_candidate_id=verified.loss_candidate_id))
        if tuple(rows) != audit.rows:
            audits[index] = audit.model_copy(update={"rows": tuple(rows)})
    return updates


def modification_compositions(assessment, card, payload):
    """Bind S3 annotations to the remaining S4 parents without changing model coverage."""
    if not assessment.program_composition_evidence:
        return {}
    hypotheses = {f.candidate_id: f.precursor_hypothesis_id for f in card.formula_candidates}
    ledger = {(g.formula_candidate_id, g.precursor_hypothesis_id, g.peak_id): g.alternatives
              for g in assessment.program_composition_evidence}
    audits = {a.target_id: a for a in assessment.peak_audits}
    visible = {r["candidate_id"]: r for r in
               (payload.get("fragment_relationships") or {}).get("formula_loss_candidates", ())}
    inherited = {}
    for parent in payload["scaffolds"]:
        sid, fid = parent["candidate_id"], parent["formula_candidate_id"]
        audit, hid = audits.get(sid), hypotheses.get(fid)
        if not audit or not hid:
            continue
        verified, delivered, pending, ambiguous = {}, {}, [], {}
        for row in audit.rows:
            pid = row.peak_id
            alternatives = ledger.get((fid, hid, pid), ())
            annotation = row.program_composition_assignment
            if not annotation and not (row.is_strong and not row.assignment and alternatives):
                continue
            # A clipped relationship view cannot make a multi-source peak unique.
            shown = []
            for alt in alternatives:
                relation = visible.get(alt.loss_candidate_id)
                if (relation and relation["formula_candidate_id"] == fid
                        and relation["observation_id"] == alt.observation_id
                        and relation["from_fragment_id"] == alt.from_fragment_id
                        and relation["to_fragment_id"] == alt.fragment_candidate_id
                        and relation["assignment_fields"]["peak_id"] == pid):
                    shown.append(alt.loss_candidate_id)
                if (annotation and annotation.peak_id == pid
                        and annotation.explanation_basis == "composition_relation"
                        and annotation.loss_candidate_id == alt.loss_candidate_id
                        and annotation.loss_observation_id == alt.observation_id
                        and annotation.fragment_candidate_id == alt.fragment_candidate_id
                        and annotation.evidence_refs == alt.evidence_refs):
                    verified[pid] = annotation
            if annotation:
                if pid in verified and annotation.loss_candidate_id in shown:
                    delivered[pid] = annotation.loss_candidate_id
                else:
                    pending.append(pid)
            if len(alternatives) > 1:
                ambiguous[pid] = dict(total=len(alternatives), visible_loss_ids=shown)
        if verified:
            inherited[sid] = verified
        if delivered or pending or ambiguous:
            parent["program_composition"] = dict(precursor_hypothesis_id=hid, by_peak=delivered,
                pending_peak_ids=pending, alternatives=ambiguous)
    if any("program_composition" in p for p in payload["scaffolds"]):
        payload["program_composition_scope"] = (
            "by_peak按峰号引用同分子式同前体的formula_loss_candidates。程序补录只核验组成，"
            "与模型归属、未解释强峰分列。alternatives列全部严格关系数及可见编号，pending_peak_ids待核验。"
            "同分支共享组成不能区分亚型或确定机理和位置。不要为提高覆盖率照抄补录。")
    return inherited


def inherit_compositions(audit, annotations):
    """Keep the independent S3 result even when S4 proposes another explanation."""
    if not annotations:
        return audit
    rows = tuple(row.model_copy(update={"program_composition_assignment": annotations[row.peak_id]})
                 if row.peak_id in annotations else row for row in audit.rows)
    return audit.model_copy(update={"rows": rows})


def modification_loss_index(assessment, card, formula_ids, *, unique_direct=None):
    """Recheck strict S4 anchors and methyl steps against the original facts.

    Reuse the S3 verifier with only the relevant input rows. Never infer uniqueness
    from the bounded request view or promote an absent/stale ledger entry.
    """
    index = defaultdict(dict)
    if not assessment.program_composition_evidence:
        return index
    losses = tuple(l for l in card.formula_loss_candidates if l.formula_candidate_id in formula_ids
                   and (l.from_fragment_id is None or l.loss_formula == "CH3"))
    observations = {l.observation_id for l in losses}
    subset = card.model_copy(update=dict(formula_loss_candidates=losses,
        neutral_losses=tuple(n for n in card.neutral_losses if n.observation_id in observations),
        fragment_formula_candidates=tuple(f for f in card.fragment_formula_candidates
                                          if f.formula_candidate_id in formula_ids)))
    verified = {(g.formula_candidate_id, g.precursor_hypothesis_id, g.peak_id, g.observed_mz):
                {a.loss_candidate_id: a for a in g.alternatives}
                for g in program_composition_evidence(subset, formula_ids)}
    if unique_direct is not None:
        # Test uniqueness against the full recomputation, even if a restored
        # ledger has lost an alternative. Never infer it from a packed prompt.
        for (fid, _, pid, _), rows in verified.items():
            direct = [a for a in rows.values() if a.source_kind == "precursor"]
            if len(direct) == 1:
                unique_direct.add((fid, pid, direct[0].loss_candidate_id))
    for g in assessment.program_composition_evidence:
        key = g.formula_candidate_id, g.precursor_hypothesis_id, g.peak_id, g.observed_mz
        if key in verified:
            for a in g.alternatives:
                if a == verified[key].get(a.loss_candidate_id):
                    index[g.formula_candidate_id][a.loss_candidate_id] = (g.peak_id, a)
    return index
