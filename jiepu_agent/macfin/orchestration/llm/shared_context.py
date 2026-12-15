"""One shared factual summary; detailed evidence stays in state and tool logs.

This is a deterministic projection of the S1 card plus explicitly appended S2
formula calculations, not a new stage assessment. Models share the current
revision, including weak peaks and
all retained formula candidates. No calculation or chemical filtering runs here.
"""
from collections import Counter

from ..core.schemas import Stage

FACT_SUMMARY_VERSION = "7"
STRONG_PEAK_THRESHOLD_PCT = 3


def fragment_support_summary(card):
    """Summarize observed peaks by formula and fragment mass tier."""
    strong_peaks = {p.peak_id for p in card.spectrum.peaks
                    if p.relative_intensity_pct > STRONG_PEAK_THRESHOLD_PCT}
    matched_peaks = {f.candidate_id: set() for f in card.formula_candidates}
    strict_peaks = {f.candidate_id: set() for f in card.formula_candidates}
    expanded_peaks = {f.candidate_id: set() for f in card.formula_candidates}
    candidate_counts = Counter()
    for fragment in card.fragment_formula_candidates:
        formula_id = fragment.formula_candidate_id
        matched_peaks[formula_id].add(fragment.peak_id)
        if fragment.mass_match_tier == "strict":
            strict_peaks[formula_id].add(fragment.peak_id)
        elif fragment.mass_match_tier == "expanded":
            expanded_peaks[formula_id].add(fragment.peak_id)
        candidate_counts[formula_id] += 1
    rows = []
    for formula in card.formula_candidates:
        formula_id = formula.candidate_id
        rows.append(dict(formula_candidate_id=formula_id, precursor_hypothesis_id=formula.precursor_hypothesis_id,
            matched_peak_count=len(matched_peaks[formula_id]),
            candidate_count=candidate_counts[formula_id],
            strong_matched_peak_ids=sorted(matched_peaks[formula_id] & strong_peaks),
            weak_matched_peak_ids=sorted(matched_peaks[formula_id] - strong_peaks),
            strict_matched_peak_count=len(strict_peaks[formula_id]),
            expanded_matched_peak_count=len(expanded_peaks[formula_id]),
            strict_strong_matched_peak_ids=sorted(strict_peaks[formula_id] & strong_peaks),
            expanded_strong_matched_peak_ids=sorted(expanded_peaks[formula_id] & strong_peaks)))
    return rows


def compact_fact_card(card):
    from ..spectrum.spectrum_evidence import spectrum_profile

    def reference(field):
        return "fact_card_evidence.json#/" + field

    fragments = card.fragment_formula_candidates
    return dict(
        summary_version=FACT_SUMMARY_VERSION, fact_card_id=card.fact_card_id, input_hash=card.input_hash,
        scope="S1原始输入与计算保留；S2回溯仅追加已计算的分子式假设，origin标记来源；质量冲突不等于通过质量校验",
        spectrum=dict(spectrum_id=card.spectrum.spectrum_id,
            precursor_mz=str(card.spectrum.precursor_mz) if card.spectrum.precursor_mz is not None else None,
            declared_adduct=card.spectrum.declared_adduct, precursor_source=card.spectrum.precursor_source,
            mass_convention=card.spectrum.mass_convention,mass_field=card.spectrum.mass_field,
            retention_time=str(card.spectrum.retention_time) if card.spectrum.retention_time is not None else None,
            retention_time_unit=card.spectrum.retention_time_unit,
            collision_energies_ev=[str(v) for v in card.spectrum.collision_energies_ev],
            collision_energy_description=card.spectrum.collision_energy_description,
            instrument=card.spectrum.instrument),
        input_fields=[r.model_dump(mode="json") for r in card.input_fields],
        precursor_hypotheses=[r.model_dump(mode="json") for r in card.precursor_hypotheses],
        spectrum_profiles=[dict(precursor_hypothesis_id=h.hypothesis_id,
            **spectrum_profile([dict(peak_id=p.peak_id,mz=p.mz,relative_intensity_pct=p.relative_intensity_pct)
                                for p in card.spectrum.peaks],h.mz)) for h in card.precursor_hypotheses],
        formula_search=card.formula_search.model_dump(mode="json") if card.formula_search else None,
        formula_searches=[s.model_dump(mode="json") for s in card.formula_searches],
        formula_candidates=[r.model_dump(mode="json") for r in card.formula_candidates],
        observed_isotopes=card.isotope_observed.model_dump(mode="json"),
        predicted_isotopes=[r.model_dump(mode="json") for r in card.isotope_predicted],
        peaks=[dict(peak_id=p.peak_id, mz=str(p.mz), relative_intensity_pct=str(p.relative_intensity_pct))
               for p in card.spectrum.peaks],
        coverage=card.coverage.model_dump(mode="json"),
        fragment_summary=dict(candidate_count=len(fragments),
            strong_threshold_pct=STRONG_PEAK_THRESHOLD_PCT,
            computation_status_counts=dict(Counter(r.status.value for r in card.fragment_computations)),
            by_formula=fragment_support_summary(card), details_ref=reference("fragment_formula_candidates"),
            computations_ref=reference("fragment_computations")),
        fragment_candidates=dict(
            columns=["candidate_id","formula_candidate_id","peak_id","ion_formula","charge","ppm_abs","search_tolerance_ppm","mass_match_tier"],
            rows=[[f.candidate_id,f.formula_candidate_id,f.peak_id,f.ion_formula,f.charge,str(f.ppm_abs),str(f.search_tolerance_ppm),f.mass_match_tier]
                  for f in fragments],
            evidence_refs=sorted({eid for f in fragments for eid in f.evidence_refs})),
        neutral_loss_summary=dict(observation_count=len(card.neutral_losses),
            status_counts=dict(Counter(r.match_status.value for r in card.neutral_losses)),
            details_ref=reference("neutral_losses")),
        precursor_losses=dict(columns=["observation_id","to_peak_id","delta_da","match_status","matched_formulas","precursor_hypothesis_id"],
            rows=[[r.observation_id,r.to_peak_id,str(r.delta_da),r.match_status.value,[m.formula for m in r.matches],r.precursor_hypothesis_id]
                  for r in card.neutral_losses if r.from_peak_id is None],
            evidence_refs=sorted({eid for r in card.neutral_losses if r.from_peak_id is None for eid in r.evidence_refs})),
        complementary_summary=dict(candidate_count=len(card.complementary_ions),
            search=card.complementary_search.model_dump(mode="json") if card.complementary_search else None,
            details_ref=reference("complementary_ions")),
        formula_loss_summary=dict(candidate_count=len(card.formula_loss_candidates),
            search=card.formula_loss_search.model_dump(mode="json") if card.formula_loss_search else None,
            by_formula=[dict(formula_candidate_id=f.candidate_id,
                candidate_count=sum(c.formula_candidate_id==f.candidate_id for c in card.formula_loss_candidates))
                for f in card.formula_candidates],details_ref=reference("formula_loss_candidates")),
        basic_peak_relationship_summary=dict(edge_count=len(card.basic_peak_relationships.edges) if card.basic_peak_relationships else 0,
            status=card.basic_peak_relationships.status.value if card.basic_peak_relationships else "not_run",
            evidence_refs=list(card.basic_peak_relationships.evidence_refs) if card.basic_peak_relationships else [],
            details_ref=reference("basic_peak_relationships")),
        missing_fields=[r.model_dump(mode="json") for r in card.missing_fields],
        errors=[r.model_dump(mode="json") for r in card.errors],
        evidence=[r.model_dump(mode="json") for r in card.evidence],
        evidence_store_ref="fact_card_evidence.json",
        detail_policy="明细由程序按当前任务补入；未展示不是no_match或not_run，弱峰未被删除")


def candidate_feedback(candidate):
    """Preserve reasoning and accepted assignments, without copying audit rows."""
    return candidate.model_dump(mode="json", exclude={"peak_audit"})


def retry_feedback(previous, stage, records,*,allowed_ids=None):
    """Only the immediately preceding attempt's checks, never its bulk inputs."""
    allowed = {"validate_structure"} if stage==Stage.ASSEMBLY else (
        {"modification_plan_check", "peak_assignment_audit"} if stage==Stage.MODIFICATION else (
        {"evaluate_scaffold"} if stage==Stage.SCAFFOLD else set()))
    outputs=[]
    for record in records:
        invocation=record.get("invocation", "")
        if (record.get("status")!="success" or record["tool"] not in allowed
                or not invocation.startswith(previous.attempt_id+":")):
            continue
        if allowed_ids is not None and record["call_id"] not in allowed_ids:continue
        arguments, output=record["arguments"], record["output"]
        if record["tool"]=="evaluate_scaffold":
            arguments=dict(candidate={k:v for k,v in arguments["candidate"].items()
                if k in ("candidate_id","formula_candidate_id","family_id","subtype","core_formula","core_smiles")})
            output={k:v for k,v in output.items() if k in ("checks","applicability","tool_verdict",
                "registered_definition","core_formula","core_smiles")}
        elif record["tool"]=="peak_assignment_audit":
            arguments={k:arguments[k] for k in ("formula_candidate_id", "precursor_mz", "strong_threshold_pct")
                       if k in arguments}
            output={k:v for k,v in output.items() if k!="rows"}
        elif record["tool"]=="modification_plan_check":
            arguments={k:arguments[k] for k in ("core_formula", "target_formula", "modifications",
                        "validated_core_smiles", "core_subtype", "family_id","inherited_core_formula",
                        "inherited_core_smiles") if k in arguments}
        outputs.append(dict(call_id=record["call_id"], tool=record["tool"], arguments=arguments, output=output,
            source_reference="tool_calls.json#"+record["call_id"]))
    feedback=dict(attempt_id=previous.attempt_id,
        errors=[e.model_dump(mode="json") for e in previous.errors], program_outputs=outputs,
        detail_policy="完整工具输入和审计行保存在日志；仅修复本轮错误，已接受结果继续继承")
    if previous.result and stage==Stage.ASSEMBLY:
        feedback["branches"]=[b.model_dump(mode="json") for b in previous.result.branches]
        feedback["structures"]=[dict(candidate_id=c.candidate_id, smiles=c.smiles,
            computed_formula=c.computed_formula, modification_candidate_id=c.modification_candidate_id,
            smiles_validity=c.smiles_validity, formula_match=c.formula_match,
            structure_features=c.structure_features.model_dump(mode="json") if c.structure_features else None) for c in previous.result.candidates]
    if previous.result and stage==Stage.MODIFICATION:
        feedback["previous_candidates"]=[candidate_feedback(c) for c in previous.result.candidates]
    if previous.result and stage==Stage.SCAFFOLD:
        feedback["previous_candidates"]=[c.model_dump(mode="json",exclude={"composition_options"})
                                           for c in previous.result.candidates]
        feedback["repair_candidate_ids"]=[c.candidate_id for c in previous.result.candidates
                                         if any(t.status=="fail" for t in c.evaluation_checks)]
        feedback["task"]="修复指定母核定义/ID；可仅返回修复候选，未修改的已接受候选由程序继承；不得把定义填写错误当化学否决"
    return feedback
