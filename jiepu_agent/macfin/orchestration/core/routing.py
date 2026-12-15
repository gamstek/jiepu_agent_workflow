"""Pure routing decisions. Nodes never choose the next stage."""
from dataclasses import dataclass

from .schemas import CheckStatus, ScaffoldCandidate, Stage
from .state import WorkflowState
from ..spectrum.peak_coverage import peak_coverage

RESULT_FIELDS = {
    Stage.FACTS: "facts_result", Stage.FORMULA: "formula_assessment",
    Stage.RETRIEVAL: "retrieval_result",
    Stage.SCAFFOLD: "scaffold_assessment", Stage.MODIFICATION: "modification_assessment",
    Stage.ASSEMBLY: "structure_candidates", Stage.REPORT: "validation_report",
}


@dataclass(frozen=True)
class RouteDecision:
    next_stage: Stage | None
    reason: str
    retain_ids: tuple[str, ...] = ()
    early_exit: bool = False
    backtrack: bool = False
    excluded_families: tuple[str, ...] = ()
    alternative_families: tuple[str, ...] = ()


def usable_scaffold(candidate: ScaffoldCandidate, excluded: tuple[str, ...]) -> bool:
    if candidate.family_id in excluded or not candidate.evidence_refs:
        return False
    if any(c.check_id == candidate.candidate_id+":generic_core_definition" and c.status == CheckStatus.FAIL
           for c in candidate.evaluation_checks):
        return False  # Unknown template coverage cannot waive an explicit core contradiction.
    if candidate.applicability == "applicable":
        return candidate.tool_verdict != "reject"
    # Template coverage remains unknown. An independently checked core
    # definition permits further hypothesis analysis, not a family verdict.
    if candidate.applicability == "needs_review" and candidate.tool_verdict != "reject":
        checks=candidate.evaluation_checks
        checked=bool(candidate.core_formula and candidate.core_smiles) and not any(c.status==CheckStatus.FAIL for c in checks) and any(
            c.check_id==candidate.candidate_id+":generic_core_definition" and c.status==CheckStatus.PASS
            and c.target_id==candidate.candidate_id and c.evidence_refs for c in checks)
        # S4 is also an analysis stage. A recorded coverage gap may proceed for
        # review/repair without pretending that a core definition already passed.
        review=any(c.check_id==candidate.candidate_id+":template_applicability" and c.status==CheckStatus.UNKNOWN
                   and c.target_id==candidate.candidate_id and c.evidence_refs for c in checks)
        return checked or review
    # A model objection alone does not overrule a tool. The node's fixed
    # applicability checker must supply a positive, evidenced review.
    return (candidate.applicability == "not_applicable"
            and bool(candidate.applicability_checks)
            and all(c.status == CheckStatus.PASS and c.target_id == candidate.candidate_id
                    and c.evidence_refs for c in candidate.applicability_checks))


def _exit(reason: str) -> RouteDecision:
    return RouteDecision(Stage.REPORT, reason, early_exit=True)


def usable_structure(candidate) -> bool:
    return (candidate.smiles_validity == CheckStatus.PASS and candidate.formula_match == CheckStatus.PASS
            and all(check.status == CheckStatus.PASS for check in candidate.checks))


def usable_modification(candidate) -> bool:
    checks=candidate.consistency_checks
    audit=candidate.peak_audit
    if audit and audit.annotation_errors:return False
    coverage=peak_coverage(audit)
    partial_evidence=bool(audit and audit.target_id==candidate.candidate_id and audit.evidence_refs
        and (coverage["explained_strong_peak_count"]>0 or coverage["weak_combination_support"]["eligible"]))
    if not partial_evidence:return False
    generic=any(c.check_id==candidate.candidate_id+":generic_core_definition" and c.status==CheckStatus.PASS
                and c.target_id==candidate.candidate_id and c.evidence_refs for c in checks)
    # Unknown peak completeness permits candidate generation with some audited
    # evidence. It does not waive any failed annotation, chemistry or core check.
    def accepted(check):
        if not check.evidence_refs:return False
        if check.status==CheckStatus.PASS:return True
        if check.status!=CheckStatus.UNKNOWN:return False
        if partial_evidence and check.check_id==candidate.candidate_id+":strong_peak_audit":
            return check.target_id==candidate.candidate_id and set(check.evidence_refs)<=set(audit.evidence_refs)
        return generic and check.check_id==candidate.candidate_id+":registered_composition"
    return bool(checks) and all(accepted(c) for c in checks)


def assembly_admission(candidate):
    coverage=peak_coverage(candidate.peak_audit)
    ready=usable_modification(candidate)
    return dict(candidate_id=candidate.candidate_id,eligible=ready,
        scope="weak_spectrum_candidate_generation" if ready and coverage["weak_combination_support"]["eligible"] else
              "candidate_generation_with_peak_gaps" if ready and coverage["status"]=="partial" else
              "candidate_generation" if ready else "blocked",
        peak_explanation_coverage=coverage,
        evidence_limits=dict(expanded_matches_are_strict=False,missing_peaks_are_veto=False,
            unique_structure_confirmed=False),
        reason="仅允许生成待验证结构；弱谱组合/扩展质量窗命中不升级为严格质量确证，未解释强峰及缺峰适用性继续保留为风险" if ready else
            "母核/组成、有效引用或最低峰证据检查未通过；待补正后再组装")


def route_after(state: WorkflowState) -> RouteDecision:
    stage = state.current_stage
    result = getattr(state, RESULT_FIELDS[stage])
    if result is None or result.status == "failed":
        return _exit(f"{stage.value}: no usable stage result")
    if stage == Stage.FACTS:
        card = result.fact_card
        if card is None or not card.precursor_hypotheses or not card.formula_candidates:
            return _exit("S1: no usable precursor/formula hypothesis chain")
        return RouteDecision(Stage.FORMULA, "fact card available")
    if stage == Stage.FORMULA:
        if not result.active_formula_ids:
            return _exit("S2: no active formula candidates")
        return RouteDecision(Stage.RETRIEVAL, "formula candidates retained; check spectral libraries")
    if stage == Stage.RETRIEVAL:
        return RouteDecision(Stage.SCAFFOLD, "library evidence recorded; absence is not chemical rejection")
    if stage == Stage.SCAFFOLD:
        usable = tuple(c.candidate_id for c in result.candidates
                       if usable_scaffold(c, state.excluded_family_ids)
                       and (not state.allowed_backtrack_family_ids or c.family_id in state.allowed_backtrack_family_ids))
        if not usable:
            return _exit("S3: no template-supported or program-checked core definition; preserve scaffold hypotheses for S6")
        return RouteDecision(Stage.MODIFICATION, "scaffolds retained for modification analysis; template gaps remain unverified", usable)
    if stage == Stage.MODIFICATION:
        if not result.candidates:
            return _exit("S4: no modification candidates")
        passed = tuple(c.candidate_id for c in result.candidates if usable_modification(c))
        if passed:
            gaps=any(peak_coverage(c.peak_audit)["status"]=="partial" for c in result.candidates if c.candidate_id in passed)
            return RouteDecision(Stage.ASSEMBLY, "candidate generation allowed; unexplained strong peaks retained as risks" if gaps else
                "consistent modification candidates retained", passed)
        # Missing/unknown evidence is not a chemical contradiction.
        all_contradicted = all(any(check.status == CheckStatus.FAIL and check.evidence_refs
                                  and check.failure_scope == "family"
                                  for check in c.consistency_checks)
                               for c in result.candidates)
        if not all_contradicted:
            return _exit("S4: consistency evidence incomplete; no chemical backtrack")
        scaffolds = {c.candidate_id: c for c in state.scaffold_assessment.candidates}
        failed_families = tuple(sorted({scaffolds[c.scaffold_candidate_id].family_id
                                        for c in result.candidates}))
        excluded = set(state.excluded_family_ids) | set(failed_families)
        alternatives = (set(state.scaffold_assessment.alternative_family_ids)
                        | {c.family_id for c in scaffolds.values()}) - excluded
        if state.backtrack_count >= state.policy.max_backtracks:
            return _exit("S4: chemical contradiction; backtrack budget exhausted")
        if not alternatives:
            return _exit("S4: chemical contradiction; no alternative family declared")
        # Re-entry spends a new attempt; never reset the node's run-wide budget.
        if any(state.cycle_attempts(s) >= 1 + state.policy.max_retries_per_stage for s in (Stage.SCAFFOLD, Stage.MODIFICATION)):
            return _exit("S4: chemical contradiction; stage attempt budget exhausted")
        return RouteDecision(Stage.SCAFFOLD, "S4 consistency failed; try a different family",
                             backtrack=True, excluded_families=failed_families,
                             alternative_families=tuple(sorted(alternatives)))
    if stage == Stage.ASSEMBLY:
        valid = tuple(c.candidate_id for c in result.candidates
                      if usable_structure(c))
        if not valid:
            return _exit("S5: no program-validated structures")
        return RouteDecision(Stage.REPORT, "program-valid structures ready for verification", valid)
    return RouteDecision(None, "report complete")
