"""Fixed real stages with recorded checks and traceable peak hypotheses."""
import importlib.util
import json
from typing import Annotated, Literal

from pydantic import ConfigDict, Field, ValidationError, WithJsonSchema, create_model, field_validator

from ..spectrum.analysis_tools import CORE_SMILES, MODIFICATIONS, MOD_ALIASES
from ..spectrum.calculations import FactCardBuilder, library
from ..llm.protocol import RULE_PRIORITIES, STAGE_INSTRUCTIONS, legacy_context, FORMULA_RECONSIDERATION, ABSTENTION_SUMMARY
from ..llm.context_policy import STAGE_TOOLS,skill_eligibility,rule_eligibility
from .routing import usable_structure, usable_modification, usable_scaffold, assembly_admission
from .schemas import (
    CheckResult, Contract, CoreComposition, Evidence, FormulaAssessment, FragmentRelationships,
    Modification, ModificationAssessment, ModificationCandidate, PeakAssignment, PeakAudit,
    RejectedCandidate, ScaffoldAssessment, ScaffoldCandidate, ScaffoldPendingCandidate, Stage, StructureCandidate,
    StructureCandidates, Text, UnresolvedQuestion, ValidationReport, WorkflowError,
    ReportSynthesis,CandidateAssessment,RetrievalResult,LibrarySearch,FormulaSelection,TemplateCoverage,
    CandidateBranch,StructuralFeatures,HypothesisLibrarySearch,FormulaProposal,FormulaReviewRecord,
)
from .workflow import NodeOutput, RetryableNodeError, WorkflowInterrupted
from ..llm.model_client import ModelInputBudgetExceeded
from ..spectrum.family_review import FamilyReviews
from ..reporting.reporting import report_packet,validate_synthesis,inherited_rule_excerpts,abstention_packet,normalize_program_references
from ..llm.rule_context import RuleRetriever, screen_modification_terms
from ..llm.experience import memory_configuration
from ..llm.shared_context import compact_fact_card,retry_feedback
from ..llm.stage_input import project_stage_input
from ..scaffold.scaffold_constraints import scaffold_fingerprint,scaffold_failure_history
from ..scaffold.scaffold_reference_scope import reference_scope,reference_identity
from ..assembly.modification_scope import modification_scope,scope_modification_payload,closed_submission
from .schemas import ExperienceRetrieval,RuleTopic
from ..reporting.report_facts import count_label_conflict
from ..llm.reference_validation import reference_issues
from ..kg.rule_checks import catalog as diagnostic_catalog
from ..assembly.structure_repair import assembly_repair_task,failed_structure_history,structure_identity,verified_site_edits
from ..assembly.structure_assembly import matched_ring_trials, program_site_options
from ..assembly.assembly_scope import MAX_STRUCTURE_CANDIDATES,PROGRAM_SOURCE,branch_scope,retain_structures,scoped_payload
from ..scoring.branch_contrast import count_preferences
from ..scoring.candidate_ranking import check_position_conclusions,structure_comparison
from ..scoring.scoring import score_candidates
from ..spectrum.peak_relation_context import relation_view,bound_relation
from ..spectrum.fragment_paths import path_search_inputs
from ..spectrum.precursors import formula_precursor,hypothesis_context
from ..spectrum.peak_coverage import peak_coverage
from ..scaffold.scaffold_evidence_plan import (build_scaffold_evidence_plan, missing_rule_signal_peaks,
                                     with_scaffold_decision_projection, with_scaffold_rule_execution)
from ..kg.pmf_screening import with_pmf_screening_projection
from ..scaffold.scaffold_composition_evidence import (inherit_compositions, modification_compositions,
    preserve_rule_hypothesis_compositions, program_composition_evidence)
from ..scaffold.scaffold_gap_review import hydrate_scaffold_ranking_gaps
from ..scaffold.scaffold_local_review import (LOCAL_REVIEW_INSTRUCTIONS, LOCAL_REVIEW_TASK, LocalScaffoldPeak, ScaffoldLocalReview,
                                    KG_RANKING_REVIEW_INSTRUCTIONS, KGObservationReview, ScaffoldKGRankingReview, kg_observation_audit, peak_review_assignments,
                                    review_lookup, scaffold_peak_review, validated_kg_promotion)
from ..scaffold.scaffold_candidate_review import scaffold_candidate_review
from ..scaffold.scaffold_channel_alignment import check_assignment_channels
from ..scaffold.scaffold_evidence_matrix import build_candidate_matrix
from ..kg.scaffold_rule_execution import evaluate_scaffold_rules, lookup_scaffold_kg, prefetched_kg_findings, rank_kg_targets
from ..kg.scaffold_kg_retrieval import retrieve_references
from ..kg.kg_decisions import decision_evidence
from ..kg.kg_sampling import plan_sampling, sampling_index

FAMILY = Literal["flavonoid", "rotenoid", "anthraquinone", "stilbenoid", "coumarin", "chromone",
                 "lignan", "terpenoid", "steroid", "alkaloid", "phenolic_acid", "other"]


def pending_scaffold_combinations(plan, reviewed):
    resolved = {(candidate.formula_candidate_id, candidate.subtype) for candidate in reviewed}
    return tuple(ScaffoldPendingCandidate(formula_candidate_id=row["formula_candidate_id"],
        precursor_hypothesis_id=row["precursor_hypothesis_id"], family_id=row["family_id"], subtype=row["subtype"],
        status=row["status"], evidence_refs=row.get("evidence_refs", ())) for row in plan.get("candidates", ())
        if row["status"] != "hard_conflict" and (row["formula_candidate_id"], row["subtype"]) not in resolved)


def pending_scaffold_formulas(plan, reviewed):
    resolved = {candidate.formula_candidate_id for candidate in reviewed}
    pending = [row["formula_candidate_id"] for row in plan.get("pending_formula_branches", ())
               if row["formula_candidate_id"] not in resolved]
    if not pending:
        return ()
    return (UnresolvedQuestion(question="分子式 " + "、".join(pending) + " 的模板外母核待核验",
                               missing_evidence=("scaffold_outside_registered_templates",)),)


def pending_scaffold_ranking_gaps(plan):
    return tuple(UnresolvedQuestion(
        question=f"分支 {row['formula_candidate_id']}/{row['precursor_hypothesis_id']} "
                 f"的 {row['subtype']} 诊断依据仍待核验",
        missing_evidence=("scaffold_rival_diagnostic_source",))
        for row in plan.get("ranking_gap_review", {}).get("comparisons", ())
        if row["status"] == "source_still_unverified")


def modification_repair_needed(*,passed,incomplete,context_requested,missing_definition,reference_errors,can_retry,branch_errors=False):
    return bool(can_retry and (reference_errors or branch_errors or incomplete or missing_definition or not passed and context_requested))


def program_fallback_needed(branch_candidates,can_fill):
    """Fill omissions immediately and repair failures at the end of the retry budget."""
    return can_fill and not any(usable_structure(c) for c in branch_candidates)


def structure_branch_state(model_valid,program_valid,can_retry,plan_available):
    if model_valid:return "ready","已有通过检查的结构；仍是候选"
    if program_valid:return "ready","程序组装的候选已通过结构有效性、目标式和适用的母核及基团检查；位置待验证"
    if can_retry:return "pending","该修饰分支尚无可交付结构，需独立修复"
    if plan_available:return "budget_exhausted","未收敛/预算耗尽；有限程序组装未产出可保留结构；非化学否决"
    return "budget_exhausted","未收敛/预算耗尽；该连接方式超出程序组装范围；非化学否决"


def branch_gap_details(branches,candidates):
    """Report the checks that actually failed for each unfinished scaffold branch."""
    details=[]
    for branch in branches:
        if branch.status in ("ready","excluded"):continue
        plans=[c for c in candidates if c.scaffold_candidate_id==branch.target_id
               and not usable_modification(c)]
        if not plans:
            details.append(f"{branch.target_id}：尚无候选，需补母核定义/组成选项")
            continue
        items=[]
        for candidate in plans:
            failed=[f"{t.check_id.rsplit(':',1)[-1]}={t.status.value}"
                    for t in candidate.consistency_checks if t.status.value!="pass"]
            coverage=peak_coverage(candidate.peak_audit) if candidate.peak_audit else {}
            if coverage:
                failed.append(f"已解释强峰数={coverage.get('explained_strong_peak_count',0)}")
                missing=coverage.get("unexplained_strong_peak_ids") or []
                if missing:failed.append("未解释峰="+",".join(missing))
            elif candidate.peak_audit is None:
                failed.append("peak_audit=missing")
            items.append(f"{candidate.candidate_id}："+("；".join(failed) or "未通过项见repair_task"))
        details.append(f"{branch.target_id}："+" | ".join(items))
    return details


class FormulaChoice(Contract):
    active_formula_ids: Annotated[tuple[Text, ...], Field(max_length=10)]
    rejected: tuple[RejectedCandidate, ...] = ()
    unresolved: tuple[UnresolvedQuestion, ...] = ()
    analysis: tuple[CandidateAssessment, ...] = ()

    @classmethod
    def for_candidates(cls, eligible_ids: tuple[str, ...]):
        candidate_id = Annotated[Literal[eligible_ids], WithJsonSchema({"type": "string", "enum": list(eligible_ids)})]
        return create_model(cls.__name__, __base__=cls,
            active_formula_ids=(Annotated[tuple[candidate_id, ...], Field(max_length=10)], ...))


def _scope_formula_fact_card(summary, eligible_ids):
    summary["formula_candidates"] = [
        row for row in summary["formula_candidates"] if row["candidate_id"] in eligible_ids]
    summary["predicted_isotopes"] = [
        row for row in summary["predicted_isotopes"] if row["formula_candidate_id"] in eligible_ids]
    for key in ("fragment_summary", "formula_loss_summary"):
        summary[key]["by_formula"] = [
            row for row in summary[key]["by_formula"] if row["formula_candidate_id"] in eligible_ids]
    fragments = summary["fragment_candidates"]
    formula_column = fragments["columns"].index("formula_candidate_id")
    fragments["rows"] = [row for row in fragments["rows"] if row[formula_column] in eligible_ids]
    summary["formula_selection_scope"] = "候选及其逐分子式明细限程序准入项；原始搜索与计算总量见事实卡摘要，完整明细保存在证据文件。"


class FormulaReviewChoice(Contract):
    formula_proposals: Annotated[tuple[FormulaProposal, ...], Field(max_length=3)]
    reason: Annotated[Text, Field(max_length=1200)]


class ScaffoldProposal(Contract):
    candidate_id: Text
    formula_candidate_id: Text
    family_id: FAMILY
    subtype: Text = Field(description="已登记母核选择catalog精确subtype ID；不合并多个母核名")
    core_formula: Text | None = Field(default=None,description="仅模板外母核填写；已登记母核由程序加载，省略本字段")
    core_smiles: Text | None = Field(default=None,description="仅模板外母核填写；已登记母核由程序加载，省略本字段")
    possible_modifications: tuple[Text, ...] = ()
    evidence_refs: Annotated[tuple[Text, ...], Field(min_length=1)]
    peak_assignments: tuple[PeakAssignment, ...] = ()
    analysis: CandidateAssessment | None = None


class ScaffoldChoice(Contract):
    formula_proposals: Annotated[tuple[FormulaProposal, ...], Field(max_length=3)] = ()
    candidates: Annotated[tuple[ScaffoldProposal, ...], Field(max_length=3)]
    alternative_family_ids: tuple[FAMILY, ...] = ()
    unresolved: tuple[UnresolvedQuestion, ...] = ()
    requested_rule_topics: tuple[RuleTopic, ...] = ()


class ScaffoldKGChoice(ScaffoldChoice):
    model_config = ConfigDict(title="ScaffoldChoice")
    kg_observation_reviews: tuple[KGObservationReview, ...] = ()

    @field_validator("kg_observation_reviews", mode="before")
    @classmethod
    def valid_observation_reviews(cls, value):
        """Optional citation errors leave the evidence pending without rejecting the analysis."""
        if not isinstance(value, (list, tuple)):
            return ()
        reviews = []
        for row in value:
            try:
                reviews.append(KGObservationReview.model_validate(row))
            except ValidationError:
                continue
        return reviews


class ModificationProposal(Contract):
    candidate_id: Text
    scaffold_candidate_id: Text
    composition_option_id: Text | None = None
    core_formula: Text | None = None
    core_smiles: Text | None = None
    modifications: tuple[Modification, ...] = ()
    position_hypotheses: tuple["ModificationPosition", ...] = ()
    evidence_refs: Annotated[tuple[Text, ...], Field(min_length=1)]
    peak_assignments: tuple[PeakAssignment, ...] = ()
    analysis: CandidateAssessment | None = None


class ModificationPosition(Contract):
    modification_name: Text
    position_candidates: tuple[Text, ...]
    evidence_refs: tuple[Text, ...] = ()


ModificationProposal.model_rebuild()


class ModificationChoice(Contract):
    formula_proposals: Annotated[tuple[FormulaProposal, ...], Field(max_length=3)] = ()
    candidates: Annotated[tuple[ModificationProposal, ...], Field(max_length=5)]
    unresolved: tuple[UnresolvedQuestion, ...] = ()
    requested_rule_topics: tuple[RuleTopic, ...] = ()


class StructureEdit(Contract):
    atom_index: Annotated[int, Field(ge=0)]
    modification_name: Literal["hydroxy", "methoxy", "methyl"]


class StructureProposal(Contract):
    candidate_id: Text
    modification_candidate_id: Text
    smiles: Text | None = None
    assembly_plan_id: Text | None = None
    site_edits: Annotated[tuple[StructureEdit, ...], Field(max_length=20)] = ()
    stereo_ambiguity: tuple[Text, ...] = ()
    analysis: CandidateAssessment | None = None


class StructureChoice(Contract):
    candidates: Annotated[tuple[StructureProposal, ...], Field(max_length=8)]
    unresolved: tuple[UnresolvedQuestion, ...] = ()


class RealNodes:
    def __init__(self,client,runner,*,elements="CHNO",max_peaks=20,max_formulas=12,family_reviews=None,memory_config=None):
        self.client,self.runner = client,runner
        self.facts = FactCardBuilder(runner,elements=elements,max_peaks=max_peaks,max_formulas=max_formulas)
        self.rules = RuleRetriever()
        self.family_reviews=family_reviews or FamilyReviews()
        self.memory_config=memory_config or memory_configuration(mode="disabled")
        self._context_evidence={}

    def trusted_evidence(self,state,*,include_current):
        if state.current_stage==Stage.FACTS:return ()  # S1 owns its immutable card evidence.
        evidence=[]
        for record in self.runner.records:
            if record.get("status")!="success":continue
            if not include_current and (record.get("invocation") or "").startswith(state.current_attempt_id+":"):continue
            evidence.append(Evidence(evidence_id=record["call_id"],kind="tool",
                reference="tool_calls.json#"+record["call_id"],description=record["tool"]))
        evidence.extend(e for e,owner in self._context_evidence.values()
                        if include_current or owner!=state.current_attempt_id)
        return tuple(evidence)

    @staticmethod
    def _check(target,name,status,reason,ev,scope="candidate"):
        return CheckResult(check_id=f"{target}:{name}",target_id=target,status=status,
                           reason=reason,evidence_refs=(ev.evidence_id,),failure_scope=scope)

    def _candidate_choice(self,state,stage,payload,choice_model,proposal_model):
        """Keep validated candidates after the client's audited grammar repairs."""
        try:
            return self.client.request(stage,STAGE_INSTRUCTIONS[stage],payload,choice_model),[]
        except RetryableNodeError as original_error:
            record=next((r for r in reversed(self.client.records) if r.get("attempt_id")==state.current_attempt_id),None)
            # A cancelled request may have a received, not-yet-validated reply.
            # Replaying it raises validation errors while its status is still
            # "returned". It is equally eligible for item-level recovery.
            if not record or record.get("status") not in ("invalid_output","returned"):raise
            content=record.get("normalized_response",record.get("response",""))
            if content.startswith("```"):content=content.split("\n",1)[-1].rsplit("```",1)[0]
            try:
                raw=json.loads(content)
                if not isinstance(raw,dict) or not isinstance(raw.get("candidates"),list):raise ValueError("not a candidate envelope")
                # Retain the original array budget and validate all global fields.
                limit=5 if stage==Stage.MODIFICATION else 8
                if len(raw["candidates"])>limit:raise ValueError("candidate budget exceeded")
                base=choice_model.model_validate({**raw,"candidates":[]})
            except (ValueError,TypeError):
                if record.get("output_failure_kind")=="json_syntax":
                    raise RetryableNodeError("JSON语法未通过；只在已有重试预算内处理格式，不将其作为化学失败："+record.get("output_validation_error","")) from original_error
                raise RetryableNodeError("节点JSON或全局契约无效，不能逐候选恢复") from original_error
            accepted=[];issues=[]
            for index,item in enumerate(raw["candidates"]):
                try:accepted.append(proposal_model.model_validate(item))
                except (ValidationError,ValueError,TypeError) as exc:
                    issues.append(dict(candidate_index=index,candidate_id=item.get("candidate_id") if isinstance(item,dict) else None,
                        scaffold_candidate_id=item.get("scaffold_candidate_id") if isinstance(item,dict) else None,
                        modification_candidate_id=item.get("modification_candidate_id") if isinstance(item,dict) else None,
                        reason="候选字段不符合Schema："+str(exc)[:1800]))
            if not issues:raise  # Failure was not confined to individual candidates.
            recovered=choice_model.model_validate({**base.model_dump(),"candidates":tuple(accepted)})
            record.update(status="returned",partial_candidate_recovery=True,candidate_schema_issues=issues,
                original_validation_status="invalid_output")
            self.client.persist()
            return recovered,issues

    def _payload(self,state,stage,*,formula_selection_ids=None,**extra):
        card = state.facts_result.fact_card
        active = set(state.formula_assessment.active_formula_ids) if state.formula_assessment else {f.candidate_id for f in card.formula_candidates}
        if formula_selection_ids is not None:
            active = set(formula_selection_ids)
        formulas = [f.model_dump(mode="json") for f in card.formula_candidates if f.candidate_id in active]
        terms = [f["formula"] for f in formulas]
        if state.scaffold_assessment:
            terms += [c.subtype for c in state.scaffold_assessment.candidates if c.subtype]
            terms += [m for c in state.scaffold_assessment.candidates for m in c.possible_modifications]
            if any("OCH3" in t or "OMe" in t for t in terms):terms.append("methoxy")
        if "scaffold_screen" in extra:
            # Arithmetic compatibility selects knowledge to read, not a scaffold
            # verdict. Do not require a second strong methyl-loss peak before
            # supplying the OH-PMF exception needed to interpret this spectrum.
            terms += screen_modification_terms(extra["scaffold_screen"])
            peak_map={p.peak_id:p for p in card.spectrum.peaks}
            fragment_peaks={f.candidate_id:f.peak_id for f in card.fragment_formula_candidates}
            terms += [m["modification"] for row in extra["scaffold_screen"]["rows"] for m in row["direct_unit_loss_matches"]
                if peak_map[fragment_peaks[m["to_fragment_id"]]].relative_intensity_pct>3]
            methyl_losses={r["loss_formula"] for f in extra.get("candidate_evidence_comparison",()) for r in f["precursor_products"]
                if r["loss_formula"] in ("CH3","C2H6","C3H9") and peak_map[r["to_peak_id"]].relative_intensity_pct>3}
            if len(methyl_losses)>=2:terms.append("methoxy")  # trigger knowledge, not a chemical verdict
        if stage==Stage.ASSEMBLY and state.modification_assessment:
            used={c.scaffold_candidate_id for c in state.modification_assessment.candidates}
            terms=[c.subtype for c in state.scaffold_assessment.candidates if c.candidate_id in used and c.subtype]
            terms += [m.name for c in state.modification_assessment.candidates for m in c.modifications]
        if "galloyl" in terms:terms += ["gallate","没食子酰"]
        if "scaffold_screen" in extra:terms += [r["subtype"] for r in extra["scaffold_screen"]["rows"]]
        capabilities=[]
        if spectrum_instrument:=card.spectrum.instrument:
            if "dart" in spectrum_instrument.lower():capabilities.append("dart_instrument")
            if "maldi" in spectrum_instrument.lower():capabilities.append("maldi_instrument")
        previous=state.attempt_history[-1] if state.attempt_history and state.attempt_history[-1].stage_id==stage else None
        requested=previous.result.requested_rule_topics if previous and previous.result else ()
        if stage==Stage.MODIFICATION and state.scaffold_assessment:
            requested=tuple(dict.fromkeys((*requested,*state.scaffold_assessment.requested_rule_topics)))
        if stage==Stage.MODIFICATION and previous and previous.result:
            terms += [m.name for c in previous.result.candidates for m in c.modifications]
            if any(c.peak_audit and c.peak_audit.unexplained_strong_peak_ids for c in previous.result.candidates):
                requested=tuple(dict.fromkeys((*requested,"basic_fragmentation","scaffold_comparison")))
        if stage in (Stage.SCAFFOLD,Stage.MODIFICATION):
            from ..spectrum.spectrum_evidence import spectrum_profile
            profiles=[dict(precursor_hypothesis_id=h.hypothesis_id,**spectrum_profile(
                [dict(peak_id=p.peak_id,mz=p.mz,relative_intensity_pct=p.relative_intensity_pct) for p in card.spectrum.peaks],h.mz))
                for h in card.precursor_hypotheses
                if any(f["precursor_hypothesis_id"]==h.hypothesis_id for f in formulas)]
            if any(p["weak_fragmentation"] for p in profiles):
                terms += ["弱峰","缺峰","连续丢失"]
                requested=tuple(dict.fromkeys((*requested,"basic_fragmentation","scaffold_comparison")))
        retrieved = self.rules.retrieve(stage,terms,card.spectrum.declared_adduct,capabilities,requested_topics=requested)
        known = {e.evidence_id for e in card.evidence+state.evidence_registry}
        evidence = tuple(e for e,_ in retrieved if e.evidence_id not in known)
        for e,_ in retrieved:self._context_evidence[e.evidence_id]=(e,state.current_attempt_id)
        experience=None
        if state.policy.memory_read:
            keywords=[card.spectrum.spectrum_id,str(card.spectrum.precursor_mz),*[f["formula"] for f in formulas[:2]],*terms[-2:]]
            data,ev=self.runner.call("retrieve_experience",query=" ".join(keywords),keywords=keywords,
                configuration=self.memory_config,stage=stage.value)
            experience=ExperienceRetrieval(**data,evidence_refs=(ev.evidence_id,))
            evidence+=(ev,)
        summary = compact_fact_card(card)
        if formula_selection_ids is not None:
            _scope_formula_fact_card(summary, active)
        payload = dict(fact_card=summary, precursor_interpretation=hypothesis_context(card,active),
            spectrum_metadata={"precursor_mz":str(card.spectrum.precursor_mz),
            "mass_convention":card.spectrum.mass_convention,"mass_field":card.spectrum.mass_field,
            "declared_adduct":card.spectrum.declared_adduct,"polarity": "positive" if card.spectrum.declared_adduct.endswith("+") else "negative",
            "polarity_source":"computed_from_declared_adduct_not_independently_confirmed",
            "collision_energy":card.spectrum.collision_energy_description},
            formula_candidates=formulas,observed_isotopes=card.isotope_observed.model_dump(mode="json"),
            missing_fields=[m.model_dump() for m in card.missing_fields],
            rules=[dict(evidence_id=e.evidence_id,source=e.reference,excerpt=t) for e,t in retrieved],
            allowed_evidence_ids=sorted(known|{e.evidence_id for e in evidence}),
            context_manifest=self.rules.last_selection,
            excluded_families=state.excluded_family_ids,allowed_backtrack_families=state.allowed_backtrack_family_ids)
        payload["reference_namespaces"]=dict(
            evidence_refs="只引用allowed_evidence_ids中的完整ID；call-为实际工具，rule-为规则，不可交换前缀",
            rule_refs="只引用实际规则ID，不引用call-或program_fact:",
            program_fact="program_fact:是执行状态断言，不是工具/规则证据")
        review_requests = state.formula_review_request
        if formula_selection_ids is not None:
            eligible_pairs = {(f["precursor_hypothesis_id"], f["formula"]) for f in formulas}
            review_requests = tuple(p for p in review_requests if (p.precursor_hypothesis_id, p.formula) in eligible_pairs)
        payload["formula_review"]=dict(used=state.formula_review_count,
            remaining=state.policy.max_formula_reviews-state.formula_review_count,
            requests=[p.model_dump(mode="json") for p in review_requests],
            scope="补充分子式只能追加计算；原始输入质量不改写；回溯后重新分析下游")
        payload["diagnostic_rule_catalog"]=diagnostic_catalog({e.evidence_id:e.reference for e in card.evidence+state.evidence_registry+tuple(e for e,_ in retrieved) if e.kind=="rule"})
        if experience:payload["experience_retrieval"]=experience.model_dump(mode="json")
        if state.retrieval_result:
            payload["library_retrieval"] = state.retrieval_result.model_dump(mode="json")
        if stage == Stage.FORMULA:
            payload["predicted_isotopes"] = summary["predicted_isotopes"]
        if stage in (Stage.SCAFFOLD,Stage.MODIFICATION):
            fragments = [f for f in card.fragment_formula_candidates if f.formula_candidate_id in active]
            computed={r.peak_id for r in card.fragment_computations if r.formula_candidate_id in active and r.status.value!="not_run"}
            if not card.fragment_computations:computed=set(card.coverage.computed_peak_ids)
            payload["peaks"] = [dict(peak_id=p.peak_id,mz=str(p.mz),relative_intensity_pct=str(p.relative_intensity_pct))
                                for p in card.spectrum.peaks if p.peak_id in computed]
            payload["fragment_formula_candidates"] = [dict(candidate_id=f.candidate_id,formula_candidate_id=f.formula_candidate_id,
                peak_id=f.peak_id,ion_formula=f.ion_formula,charge=f.charge,ppm_abs=str(f.ppm_abs),
                search_tolerance_ppm=str(f.search_tolerance_ppm),mass_match_tier=f.mass_match_tier,
                evidence_refs=f.evidence_refs) for f in fragments]
            payload["complementary_ions"] = [c.model_dump(mode="json") for c in card.complementary_ions]
            payload["precursor_losses"] = [dict(observation_id=n.observation_id,to_peak_id=n.to_peak_id,delta_da=str(n.delta_da),
                match_status=n.match_status.value,matches=[m.formula for m in n.matches],evidence_refs=n.evidence_refs)
                for n in card.neutral_losses if n.from_peak_id is None]
        if state.scaffold_assessment and stage != Stage.SCAFFOLD:
            payload["scaffolds"] = [dict(candidate_id=c.candidate_id,formula_candidate_id=c.formula_candidate_id,
                family_id=c.family_id,subtype=c.subtype,core_formula=c.core_formula,core_smiles=c.core_smiles or CORE_SMILES.get(c.subtype),
                applicability=c.applicability,evaluation_checks=[t.model_dump(mode="json") for t in c.evaluation_checks],
                composition_options=[o.model_dump(mode="json") for o in c.composition_options],
                peak_assignments=[a.model_dump(mode="json") for a in c.peak_assignments],
                evidence_refs=c.evidence_refs,
                analysis=c.analysis.model_dump(mode="json") if c.analysis else None) for c in state.scaffold_assessment.candidates]
            audit_errors={a.target_id:list(a.annotation_errors) for a in state.scaffold_assessment.peak_audits}
            for row in payload["scaffolds"]:row["annotation_errors"]=audit_errors.get(row["candidate_id"],[])
            if stage == Stage.MODIFICATION:
                payload["unexplained_strong_peaks"] = {a.target_id:a.unexplained_strong_peak_ids for a in state.scaffold_assessment.peak_audits}
                payload["modification_catalog"] = {name:dict(net_element_changes=delta,max_count=limit) for name,(delta,limit) in MODIFICATIONS.items()}
        if state.modification_assessment:
            payload["modification_branches"]=[b.model_dump(mode="json") for b in state.modification_assessment.branches]
            payload["modifications"] = [dict(candidate_id=c.candidate_id,scaffold_candidate_id=c.scaffold_candidate_id,
                core_formula=c.core_formula,core_smiles=c.core_smiles,
                modifications=[m.model_dump(mode="json") for m in c.modifications],
                consistency_checks=[t.model_dump(mode="json") for t in c.consistency_checks],
                position_checks=[t.model_dump(mode="json") for t in c.position_checks],
                assembly_admission=assembly_admission(c),
                peak_evidence_limits=[dict(peak_id=r.peak_id,status=r.status,evidence_layers=r.evidence_layers.model_dump(mode="json"))
                    for r in c.peak_audit.rows if r.assignment] if c.peak_audit else [],
                analysis=c.analysis.model_dump(mode="json") if c.analysis else None,
                peak_assignments=[a.model_dump(mode="json") for a in c.peak_assignments]) for c in state.modification_assessment.candidates]
        if stage==Stage.ASSEMBLY and any(a.stage_id==Stage.ASSEMBLY for a in state.attempt_history):
            payload["assembly_repair_task"]=assembly_repair_task(state,self.runner.records,payload["allowed_evidence_ids"])
        if state.attempt_history and state.attempt_history[-1].stage_id == stage:
            previous=state.attempt_history[-1]
            feedback=retry_feedback(previous,stage,self.runner.records,allowed_ids=payload["allowed_evidence_ids"])
            prior_model=next((r for r in reversed(self.client.records) if r.get("attempt_id")==previous.attempt_id),None)
            if prior_model and prior_model.get("reference_issues"):
                feedback["reference_issues"]=prior_model["reference_issues"]
                feedback["reference_repair_candidates"]=prior_model.get("reference_repair_candidates",[])
            if prior_model and prior_model.get("candidate_issues"):
                feedback["candidate_issues"]=prior_model["candidate_issues"]
            if stage==Stage.MODIFICATION and (previous.result or state.modification_assessment):
                payload["repair_task"]=self._repair_task(state,previous.result or state.modification_assessment)
            if stage==Stage.ASSEMBLY and state.structure_candidates:
                payload["accepted_structures"]=[c.model_dump(mode="json",exclude={"analysis"})
                    for c in state.structure_candidates.candidates if usable_structure(c)]
                payload["structure_branches"]=[b.model_dump(mode="json") for b in state.structure_candidates.branches]
            payload["previous_attempt"]=feedback
        payload.update(extra)
        if stage==Stage.SCAFFOLD:
            payload=project_stage_input(payload)
        return payload,evidence

    @staticmethod
    def _experience(payload):
        value=payload.get("experience_retrieval")
        return ExperienceRetrieval(**value) if value else None

    @staticmethod
    def _repair_task(state,result):
        card=state.facts_result.fact_card;peaks={p.peak_id:p for p in card.spectrum.peaks}
        fragment_map={f.candidate_id:f for f in card.fragment_formula_candidates}
        scaffolds={c.candidate_id:c for c in state.scaffold_assessment.candidates};targets=[]
        relations=state.scaffold_assessment.fragment_relationships
        for c in result.candidates:
            if usable_modification(c):continue
            sc=scaffolds.get(c.scaffold_candidate_id)
            fid=sc.formula_candidate_id if sc else None
            missing=[]
            for t in c.consistency_checks:
                if t.status=="pass":continue
                name=t.check_id.rsplit(":",1)[-1]
                if name in ("core_definition","generic_core_definition"):
                    missing.append(dict(check=name,status=t.status.value,need=["core_formula","core_smiles"]))
                elif name=="registered_composition":
                    missing.append(dict(check=name,status=t.status.value,need=["composition_options"]))
            if not c.peak_audit:
                targets.append(dict(candidate_id=c.candidate_id,scaffold_candidate_id=c.scaffold_candidate_id,
                    formula_candidate_id=fid,missing_checks=missing,unexplained_peaks=[],annotation_errors=(),
                    spectrum_profile={},assembly_admission=assembly_admission(c)))
                continue
            rows=[]
            repair_peaks=list(c.peak_audit.unexplained_strong_peak_ids)
            if c.peak_audit.spectrum_profile.get("weak_fragmentation"):
                weak=sorted((p for p in card.spectrum.peaks if 0<p.relative_intensity_pct<=3
                    and any(f.formula_candidate_id==fid and f.peak_id==p.peak_id for f in card.fragment_formula_candidates)),
                    key=lambda p:-p.relative_intensity_pct)
                repair_peaks=list(dict.fromkeys([*repair_peaks,*(p.peak_id for p in weak[:2])]))
            for pid in repair_peaks:
                fragments=[f for f in card.fragment_formula_candidates if f.peak_id==pid and f.formula_candidate_id==fid]
                incoming=[n for n in card.neutral_losses if n.to_peak_id==pid and n.precursor_hypothesis_id==formula_precursor(card,fid).hypothesis_id]
                losses=[f for f in relations.formula_loss_candidates if f.formula_candidate_id==fid and f.to_fragment_id in {f.candidate_id for f in fragments}] if relations else []
                related={f.observation_id for f in losses}
                incoming.sort(key=lambda n:(n.observation_id not in related,n.from_peak_id is not None,not bool(n.matches),
                    -(float(peaks[n.from_peak_id].relative_intensity_pct) if n.from_peak_id else 100),float(n.delta_da)))
                audit_row=next(r for r in c.peak_audit.rows if r.peak_id==pid)
                rows.append(dict(peak=peaks[pid].model_dump(mode="json"),fragment_candidates=[f.model_dump(mode="json") for f in fragments],
                    evidence_layers=audit_row.evidence_layers.model_dump(mode="json"),
                    incoming_losses=[dict(n.model_dump(mode="json"),source_kind="precursor" if n.from_peak_id is None else "fragment",
                        derived_compositions=[bound_relation(f.model_dump(mode="json"),fragment_map)
                        for f in losses if f.observation_id==n.observation_id][:4],
                        source_fragment_candidates=[f.model_dump(mode="json") for f in card.fragment_formula_candidates
                            if f.peak_id==n.from_peak_id and f.formula_candidate_id==fid])
                        for n in incoming[:6]]))
            targets.append(dict(candidate_id=c.candidate_id,scaffold_candidate_id=c.scaffold_candidate_id,
                formula_candidate_id=fid,missing_checks=missing,unexplained_peaks=rows,annotation_errors=c.peak_audit.annotation_errors,
                spectrum_profile=c.peak_audit.spectrum_profile,assembly_admission=assembly_admission(c)))
        proposed={c.scaffold_candidate_id for c in result.candidates}
        for sc in scaffolds.values():
            if sc.candidate_id in proposed:continue
            checks={t.check_id.rsplit(":",1)[-1]:t.status.value for t in sc.evaluation_checks}
            missing=[]
            if checks.get("core_definition") not in (None,"pass") or checks.get("generic_core_definition") not in (None,"pass"):
                name="generic_core_definition" if "generic_core_definition" in checks else "core_definition"
                missing.append(dict(check=name,status=checks.get(name,"unknown"),need=["core_formula","core_smiles"]))
            if not sc.composition_options or checks.get("registered_composition") not in (None,"pass"):
                missing.append(dict(check="registered_composition",status=checks.get("registered_composition","unknown"),
                    need=["composition_options"]))
            targets.append(dict(candidate_id=None,scaffold_candidate_id=sc.candidate_id,
                formula_candidate_id=sc.formula_candidate_id,missing_checks=missing,unexplained_peaks=[],
                annotation_errors=(),spectrum_profile={},assembly_admission=None,
                note="尚无候选，需补母核定义/组成选项"))
        return dict(task="仅补充/修正待修复分支，已有通过方案由程序保留；不能把组成差量当机理确证。"
            "missing_checks逐项给出缺失的具体核对项：need含core_formula/core_smiles时补齐母核定义，"
            "need含composition_options时补齐组成方案，不要整段重述或重交已通过分支；"
            "未提案分支candidate_id为null，note写明尚无候选，需补母核定义/组成选项。"
            "前体到碎片或碎片间差量可声明explanation_basis=composition_relation、region=unknown并引用loss_candidate_id。from_fragment_id=null且source_kind=precursor表示声明前体，不填写虚构来源ff；fragment_candidate_id仍须填写目标碎片候选ID。程序按声明加合物和母式复核前体，其他加合物保持未验证；不编造规则引用，无关系的离子式匹配仍不通过强峰覆盖",targets=targets,
            branches=[b.model_dump(mode="json") for b in result.branches if b.status not in ("ready","excluded")],
            exhausted_if_still_incomplete="预算耗尽仍保留缺口；有可用方案继续S5，没有可用方案进入S6，不默认通过")

    @staticmethod
    def _relationship_view(relations,card=None,active_formula_ids=()):
        return relation_view(relations,card,active_formula_ids)

    def _fixed_formula_review(self, state):
        """One explicit proposal request per review round, including resume.

        A received reply can be reused on a later S2 selection retry. A failed
        proposal request does not become an unbounded paid request loop.
        """
        from ..spectrum.formula_review import review_packet, add_seed_evidence, build_review_pool
        payload = review_packet(state, self.client.records)
        # Keep tool invocation order stable on interruption/resume. Subsequent
        # S2 selection retries reuse the cached tool result and original reply.
        seed_ev,seed_data=add_seed_evidence(state,self.runner,payload)
        proposal_payload = payload
        notes=();choice=None
        saved = []
        for row in self.client.records:
            if row.get("stage") != "S2": continue
            messages = row.get("request", {}).get("messages", ())
            if not messages: continue
            previous = json.loads(messages[-1]["content"])
            if previous.get("task") == "formula_review" and previous.get("formula_review_round") == state.formula_review_count:
                saved.append(row)
        try:
            if not payload["rules"]:
                notes=(UnresolvedQuestion(question="复核没有可用的已加载规则片段，不新增模型提案；仍核算已有上游提案",
                    missing_evidence=("applicable_formula_review_rules",)),)
            elif saved:
                record = saved[-1]
                proposal_payload = json.loads(record["request"]["messages"][-1]["content"])
                if record.get("status") != "returned" or not record.get("response"):
                    raise RetryableNodeError("本轮复核请求已失败或未完整返回，不自动重复请求")
                content = record.get("normalized_response",record["response"])
                if content.startswith("```"):content=content.split("\n",1)[-1].rsplit("```",1)[0]
                choice = FormulaReviewChoice.model_validate_json(content)
            else:
                choice = self.client.request(Stage.FORMULA, FORMULA_RECONSIDERATION, payload, FormulaReviewChoice)
        except (RetryableNodeError, ValueError) as exc:
            notes=(UnresolvedQuestion(question="额外分子式复核未取得有效结构化回复，仍处理已预核算种子及上游提案："+str(exc)[:500],
                missing_evidence=("valid_formula_review_response",)),)
        known={e.evidence_id for e in state.facts_result.fact_card.evidence+state.evidence_registry}
        seed_evidence=tuple(e for e in self.runner.evidence if e.evidence_id not in known)
        accepted,review_records=build_review_pool(state,state.formula_review_request,
            choice.formula_proposals if choice else (),seed_data,seed_ev,state.evidence_registry+seed_evidence,proposal_payload)
        if choice:
            notes+=(UnresolvedQuestion(question="模型提案说明（不代表程序候选池为空，实际覆盖见逐项记录）："+choice.reason,
                missing_evidence=("independent_precursor_confirmation",)),)
        if any(r["status"]=="budget_deferred" for r in review_records):
            notes+=(UnresolvedQuestion(question="统一复核池仍有因预算尚未完成核算的候选，已在review_records逐项登记；不能作为排除",
                missing_evidence=("formula_review_budget",)),)
        return accepted,notes,review_records

    def formula(self,state):
        supplemental = None
        generated_proposals = None
        review_notes = ()
        review_records=[]
        if state.formula_review_trigger is not None:
            generated_proposals, review_notes, review_records = self._fixed_formula_review(state)
            known={e.evidence_id for e in state.facts_result.fact_card.evidence+state.evidence_registry}
            fresh=tuple(e for e in self.trusted_evidence(state,include_current=True) if e.evidence_id not in known)
            state = state.validated_update(formula_review_request=generated_proposals,evidence_registry=state.evidence_registry+fresh)
        if state.formula_review_request:
            from ..spectrum.formula_review import supplement_formulas
            supplemental = supplement_formulas(state, self.runner,review_records=review_records)
            owned = {e.evidence_id for e in supplemental.fact_card.evidence}
            state = state.attach_formula_supplement(supplemental,
                evidence_registry=tuple(e for e in state.evidence_registry if e.evidence_id not in owned))
        card=state.facts_result.fact_card
        data,ev=self.runner.call("formula_program_checks",formulas=[f.model_dump(mode="json") for f in card.formula_candidates],
            adduct=card.spectrum.declared_adduct,observed_status=card.isotope_observed.status.value,
            precursor_mz=str(card.spectrum.precursor_mz),peaks=[p.model_dump(mode="json") for p in card.spectrum.peaks],
            fragment_support=compact_fact_card(card)["fragment_summary"]["by_formula"],
            precursor_hypotheses=[h.model_dump(mode="json") for h in card.precursor_hypotheses])
        eligible_rows = [row for row in data["candidates"] if row["eligible"]]
        eligible_ids = tuple(row["candidate_id"] for row in eligible_rows)
        eligible = set(eligible_ids)
        payload,rules=self._payload(state,Stage.FORMULA,formula_selection_ids=eligible_ids,
            formula_program_checks=dict(data, candidates=eligible_rows),
            eligible_formula_ids=list(eligible_ids))
        missing_proposals=tuple(UnresolvedQuestion(question=f"补充分子式{p.formula}未追加事实卡，具体原因见统一复核记录；继续保留其他项的核算结果，不视为普遍化学否决",
            missing_evidence=("verified_fragment_support_for_formula_proposal",)) for p in state.formula_review_request
            if not any(f.origin=="fragment_hypothesis" and f.formula==p.formula and f.precursor_hypothesis_id==p.precursor_hypothesis_id
                       for f in card.formula_candidates))
        payload["allowed_evidence_ids"].append(ev.evidence_id)
        stop_review = state.formula_review_trigger is not None and not any(
            f.origin == "fragment_hypothesis" and f.candidate_id in eligible for f in card.formula_candidates)
        selection_requested=bool(eligible and not stop_review)
        choice = FormulaChoice(active_formula_ids=())
        if selection_requested:
            choice = self.client.request(Stage.FORMULA, STAGE_INSTRUCTIONS[Stage.FORMULA], payload,
                FormulaChoice.for_candidates(eligible_ids))
        if stop_review:
            review_notes += (UnresolvedQuestion(question="本轮预算内核算未得到可继续分析的新候选；仍未核算的项单列保留，不能声称全部候选不成立",
                missing_evidence=("supported_additional_formula",)),)
        if not set(choice.active_formula_ids)<=eligible:
            raise RetryableNodeError(f"分子式选择引用了程序检查未通过或不存在的候选：{set(choice.active_formula_ids)-eligible}")
        checks=tuple(self._check(r["candidate_id"],t["name"],t["status"],t["reason"],ev) for r in data["candidates"] for t in r["checks"])
        warnings=data["input_consistency"]["warnings"]
        checks+=tuple(self._check("input_consistency",w["code"],"unknown",w["reason"]+"；"+w["action"],ev) for w in warnings)
        rejected=tuple(RejectedCandidate(candidate_id=r["candidate_id"],reason="；".join(t["reason"] for t in r["checks"] if t["status"]=="fail"),
            evidence_refs=(ev.evidence_id,)) for r in data["candidates"] if not r["eligible"])
        rejected_ids={r.candidate_id for r in rejected}
        all_ids={f.candidate_id for f in card.formula_candidates}
        model_rejected={r.candidate_id:r for r in choice.rejected}
        if not set(model_rejected)<=all_ids or set(model_rejected)&set(choice.active_formula_ids):
            raise RetryableNodeError("分子式排除记录引用不存在或同时被保留的候选")
        records=[]
        formula_analysis={a.target_id:a for a in choice.analysis if a.target_kind=="formula"}
        for f in card.formula_candidates:
            if f.candidate_id in choice.active_formula_ids:
                analysis=formula_analysis.get(f.candidate_id)
                supports=tuple(s for s in analysis.supports if s.evidence_refs) if analysis else ()
                disposition="retained"
                reason="；".join(s.text for s in supports) if supports else "模型选择继续分析，但未记录具体保留理由"
                refs=tuple(dict.fromkeys(ref for s in supports for ref in s.evidence_refs))
            elif f.candidate_id in rejected_ids:
                r=next(r for r in rejected if r.candidate_id==f.candidate_id)
                disposition,reason,refs="program_rejected",r.reason,r.evidence_refs
            elif f.candidate_id in model_rejected:
                r=model_rejected[f.candidate_id]
                disposition,reason,refs="model_rejected",r.reason,r.evidence_refs
            else:
                disposition,reason,refs="not_selected",("模型本轮未选中，未记录具体取舍理由；不作化学否决" if selection_requested else
                    "本轮未执行模型选择；未得到可继续分析的复核新候选，既有候选未再次选择，不作化学否决"),()
            records.append(FormulaSelection(candidate_id=f.candidate_id,disposition=disposition,reason=reason,evidence_refs=refs))
        for row in review_records:
            cid=row.get("fact_card_candidate_id")
            if cid:
                row["program_eligible"]=cid in eligible
                row["selected_by_s2"]=cid in choice.active_formula_ids
        return NodeOutput(FormulaAssessment(attempt_id=state.current_attempt_id,status="partial",active_formula_ids=choice.active_formula_ids,
            analysis=choice.analysis,selection_records=tuple(records),review_records=tuple(FormulaReviewRecord(**r) for r in review_records),
            experience_retrieval=self._experience(payload),
            checks=checks,rejected=rejected+tuple(r for r in choice.rejected if r.candidate_id not in rejected_ids),
            unresolved=choice.unresolved+review_notes+missing_proposals+tuple(UnresolvedQuestion(question=w["reason"]+"；"+w["action"],
                missing_evidence=("verified_precursor_and_mass_convention",)) for w in warnings),
            rule_refs=tuple(r["evidence_id"] for r in payload["rules"])),rules+(ev,),supplemental_facts=supplemental,
            reviewed_formula_proposals=generated_proposals)

    def retrieval(self,state):
        card=state.facts_result.fact_card
        active=set(state.formula_assessment.active_formula_ids)
        searches=[];evidence=[]
        for h in card.precursor_hypotheses:
            formulas=[f for f in card.formula_candidates if f.candidate_id in active and f.precursor_hypothesis_id==h.hypothesis_id]
            if not formulas:continue
            data,ev=self.runner.call("search_spectral_library",precursor_mz=str(h.mz),adduct=h.adduct,
                peaks=[(str(p.mz),str(p.relative_intensity_pct)) for p in card.spectrum.peaks],
                formulas=[f.formula for f in formulas],sources=library.library_sources())
            data={**data,"matches":[dict(m,precursor_hypothesis_id=h.hypothesis_id) for m in data["matches"]]}
            searches.append(HypothesisLibrarySearch(precursor_hypothesis_id=h.hypothesis_id,query_precursor_mz=h.mz,
                formula_candidate_ids=tuple(f.candidate_id for f in formulas),search=LibrarySearch(**data),evidence_refs=(ev.evidence_id,)))
            evidence.append(ev)
        if not searches:raise RetryableNodeError("活动分子式未绑定可检索的前体假设")
        combined=searches[0].search.model_dump()
        source_map={}
        for s in searches:
            for source in s.search.sources:
                key=(source.path,source.sha256)
                if key not in source_map or source.status=="available":source_map[key]=source
        matches=tuple(m for s in searches for m in s.search.matches)
        statuses={s.search.status for s in searches}
        status="matched" if matches else "partial" if "partial" in statuses or len(statuses)>1 else searches[0].search.status
        combined.update(matches=matches,sources=tuple(source_map.values()),status=status,incomplete=any(s.search.incomplete for s in searches) or len(statuses)>1,
            limitations=tuple(dict.fromkeys(v for s in searches for v in s.search.limitations))+(
                "按活动分子式绑定的前体假设分别检索；逐假设来源与查询质量见hypothesis_searches；匹配不确认质量字段含义",))
        return NodeOutput(RetrievalResult(attempt_id=state.current_attempt_id,status="completed",
            query_input_hash=state.input_hash,search=LibrarySearch(**combined),hypothesis_searches=tuple(searches),
            evidence_refs=tuple(e.evidence_id for e in evidence)),tuple(evidence))

    def _audit(self,state,target_id,formula_id,assignments,paths,extra_rules,formula_losses=(),strict=True,core_subtype=None):
        card=state.facts_result.fact_card
        hypothesis=formula_precursor(card,formula_id)
        computed=[c.peak_id for c in card.fragment_computations if c.formula_candidate_id==formula_id and c.status.value!="not_run"]
        rule_sources={e.evidence_id:e.reference for e in state.evidence_registry+extra_rules if e.kind=="rule"}
        data,ev=self.runner.call_peak_audit(peaks=card.spectrum.peaks,
            precursor_mz=str(hypothesis.mz),computed_peak_ids=computed,
            fragments=card.fragment_formula_candidates,paths=paths,
            assignments=[a.model_dump(mode="json") for a in assignments],formula_candidate_id=formula_id,allowed_rule_ids=sorted(rule_sources),
            formula_losses=formula_losses,loss_observations=card.neutral_losses,core_subtype=core_subtype,
            adduct=card.spectrum.declared_adduct,rule_sources=rule_sources,
            formulas=[f.model_dump(mode="json") for f in card.formula_candidates if f.candidate_id==formula_id],
            precursor_hypotheses=[h.model_dump(mode="json") for h in card.precursor_hypotheses])
        if strict and data["invalid_assignments"]:
            raise RetryableNodeError("峰归属引用无效："+"；".join(data["invalid_assignments"][:6]))
        return PeakAudit(target_id=target_id,rows=tuple(data["rows"]),unexplained_strong_peak_ids=tuple(data["unexplained_strong_peak_ids"]),
                          spectrum_profile=data["spectrum_profile"],missing_peak_applicability=data["missing_peak_applicability"],
                          evidence_refs=(ev.evidence_id,),annotation_errors=tuple(data["invalid_assignments"])),ev

    def _scaffold_local_review(self, state, model_record, plan, payload, screen, relations, rules,
                               candidates, audits, composition_evidence, deferred, admitted):
        ready = [candidate for candidate in candidates if admitted(candidate)]
        kg_audit = model_record.get("scaffold_kg_rule_execution")
        kg_evidence = []
        if kg_audit is not None:
            kg_targets = rank_kg_targets(plan["program_rule_execution"], plan, ready) if ready else []
            used = {(row["rule_key"], row["formula_candidate_id"], row["precursor_hypothesis_id"], row["peak_id"],
                     row["observation_id"]) for row in kg_audit.get("first_observation_review", {}).get("reviews", ())
                    if row["status"] == "used"}
            remaining = [target for target in kg_targets if not all(
                (target["rule_key"], target["formula_candidate_id"], target["precursor_hypothesis_id"],
                 target["peak_id"], observation_id) in used for observation_id in target.get("observation_ids", (None,)))]
            if remaining:
                kg_evidence = lookup_scaffold_kg(remaining)
            kg_audit.update(lookup_targets=kg_targets,
                            post_review_targets=remaining,
                            lookup_status="found" if kg_evidence else "no_records" if remaining
                            else "resolved_in_first" if kg_targets else "not_needed")
            self.client.persist()
        if not ready:
            return ()
        slots = 3 - len(candidates)
        scope = model_record["scaffold_input_scope"]
        short_packet = "reviewed_pairs" in scope
        target_candidates = scaffold_candidate_review(plan, payload, screen, ready, scope,
            proposals=deferred) if slots and short_packet else []
        target_peaks = scaffold_peak_review(ready, audits, composition_evidence) if short_packet else []
        if not (target_candidates or target_peaks or kg_evidence):
            return ()
        exact_peaks = [t for t in target_peaks if len(t["alternatives"]) == 1]
        ambiguous_peaks = [t for t in target_peaks if len(t["alternatives"]) > 1]
        conditions = plan["required_records"]["conditions"]
        request = dict(task=LOCAL_REVIEW_TASK, candidate_slots=slots,
            comparison_conditions={key: conditions[key] for key in (
                "collision_energy_status", "collision_energies_ev", "instrument_status", "instrument",
                "experiment_comparability", "hard_missing_peak_veto")},
            candidates=[dict(candidate_id=c.candidate_id, formula_candidate_id=c.formula_candidate_id,
                             subtype=c.subtype) for c in ready],
            candidate_targets=target_candidates, peak_targets=ambiguous_peaks)
        if kg_evidence:
            request["kg_ranking_evidence"] = kg_evidence
        audit_record = dict(candidate_targets=[dict(formula_candidate_id=t["formula_candidate_id"],
            subtype=t["subtype"], support_peak_ids=t["support_peak_ids"],
            retention_anchor_peak_ids=t["retention_anchor_peak_ids"],
            retention_anchors=t["retention_anchors"],
            unverified_comparison_subtypes=t["unverified_comparison_subtypes"],
            verified_fragment_steps=[row["loss_candidate_id"] for row in t["verified_fragment_steps"]])
            for t in target_candidates],
            peak_targets=[dict(formula_candidate_id=t["formula_candidate_id"], peak_id=t["peak_id"],
                               candidate_ids=t["candidate_ids"]) for t in target_peaks])
        model_record["scaffold_local_review"] = audit_record
        review = ScaffoldLocalReview()
        status = "program_only"
        if target_candidates or ambiguous_peaks or kg_evidence:
            options = {}
            if short_packet and (ambiguous_peaks or target_candidates):
                extra = review_lookup(state.facts_result.fact_card, screen, payload, scope, request,
                    matrix=plan.get("candidate_evidence_matrix"), sources=plan.get("bound_sources", ()))
                if extra:
                    audit_record["lookup"] = extra["query"]
                    options["scaffold_plan"] = {"review_lookup": extra}
            try:
                instructions = LOCAL_REVIEW_INSTRUCTIONS + (KG_RANKING_REVIEW_INSTRUCTIONS if kg_evidence else "")
                review_type = ScaffoldKGRankingReview if kg_evidence else ScaffoldLocalReview
                review = self.client.request(Stage.SCAFFOLD, instructions, request, review_type, **options)
                status = "reviewed"
            except ModelInputBudgetExceeded:
                status = "input_budget_exceeded"
            except RetryableNodeError:
                status = "reply_unusable"
        additions = peak_review_assignments(review.peak_assignments, ambiguous_peaks)
        exact_selections = [LocalScaffoldPeak(formula_candidate_id=t["formula_candidate_id"], peak_id=t["peak_id"],
            loss_candidate_id=t["alternatives"][0]["loss_candidate_id"], candidate_ids=t["candidate_ids"]) for t in exact_peaks]
        program_additions = peak_review_assignments(exact_selections, exact_peaks)
        audit_by_id = {audit.target_id: index for index, audit in enumerate(audits)}
        added = []
        adopted, program_adopted = [], []
        for index, candidate in enumerate(candidates):
            extra = additions.get(candidate.candidate_id, ())
            program_extra = program_additions.get(candidate.candidate_id, ())
            if not extra and not program_extra:
                continue
            audit_index = audit_by_id[candidate.candidate_id]
            previous = audits[audit_index]
            audit, ev = self._audit(state, candidate.candidate_id, candidate.formula_candidate_id,
                candidate.peak_assignments + extra + program_extra, relations.paths, rules, relations.formula_loss_candidates,
                strict=False, core_subtype=candidate.subtype)
            accepted = tuple(row.assignment for row in audit.rows if row.assignment is not None)
            if not set(candidate.peak_assignments) <= set(accepted):
                continue
            verified_program = {a.peak_id: a for a in program_extra if a in accepted}
            prior_rows = {row.peak_id: row for row in previous.rows}
            rows = tuple(prior_rows[row.peak_id].model_copy(
                update={"program_composition_assignment": verified_program[row.peak_id]})
                if row.peak_id in verified_program else row for row in audit.rows)
            unexplained = set(audit.unexplained_strong_peak_ids) | (
                verified_program.keys() & set(previous.unexplained_strong_peak_ids))
            audits[audit_index] = audit.model_copy(update={"rows": rows,
                "unexplained_strong_peak_ids": tuple(row.peak_id for row in rows if row.peak_id in unexplained),
                "annotation_errors": tuple(dict.fromkeys(previous.annotation_errors + audit.annotation_errors))})
            candidates[index] = candidate.model_copy(update={
                "peak_assignments": tuple(row.assignment for row in rows if row.assignment is not None)})
            added.append(ev)
            adopted.extend(dict(candidate_id=candidate.candidate_id, peak_id=a.peak_id, loss_candidate_id=a.loss_candidate_id)
                           for a in extra if a in accepted)
            program_adopted.extend(dict(candidate_id=candidate.candidate_id, peak_id=a.peak_id,
                loss_candidate_id=a.loss_candidate_id) for a in verified_program.values())

        target_by_pair = {(row["formula_candidate_id"], row["subtype"]): row for row in target_candidates}
        decisions = {pair: dict(formula_candidate_id=pair[0], subtype=pair[1], status="pending") for pair in target_by_pair}
        for pending in review.pending_candidates:
            pair = pending.formula_candidate_id, pending.subtype
            if pair in decisions:
                decisions[pair].update(reason=pending.reason)
        occupied = {c.candidate_id for c in candidates}
        admitted_ids = []
        for selection in review.candidates:
            if len(admitted_ids) >= slots:
                break
            pair = selection.formula_candidate_id, selection.subtype
            target = target_by_pair.pop(pair, None)
            if not target:
                continue
            if selection.support_peak_id not in target["support_peak_ids"]:
                decisions[pair].update(status="unbound_peak")
                continue
            support = next((row for row in target["retention_anchors"] if row["peak_id"] == selection.support_peak_id), None)
            if support is None:
                decisions[pair].update(status="reference_context_only",
                                       reason="所选峰缺少足以区分候选的核验依据，保留待核验")
                continue
            refs = tuple(dict.fromkeys(support["evidence_refs"]))
            required_rule = support.get("rule_ref")
            if not refs or not set(refs) <= set(target["evidence_refs"]) or (required_rule and required_rule not in refs):
                decisions[pair].update(status="unbound_reference")
                continue
            cid = f"sc-local-{selection.formula_candidate_id}-{selection.subtype}"
            while cid in occupied:
                cid += "-local"
            analysis = CandidateAssessment(target_id=cid, target_kind="scaffold", confidence_level=selection.confidence_level,
                supports=[dict(text=f"{selection.support_peak_id}。{selection.reason}", evidence_refs=refs)],
                uncertainty="当前局部观测支持保留该候选，实验条件与结构归属仍待核验")
            proposal = ScaffoldProposal(candidate_id=cid, formula_candidate_id=selection.formula_candidate_id,
                family_id=target["family_id"], subtype=selection.subtype, analysis=analysis,
                evidence_refs=refs)
            evaluation, ev = self.runner.call("evaluate_scaffold", candidate=proposal.model_dump(mode="json"), screen=screen)
            checks = tuple(self._check(cid, t["name"], t["status"], t["reason"], ev) for t in evaluation["checks"])
            candidate = ScaffoldCandidate(**proposal.model_dump(exclude={"core_formula", "core_smiles"}),
                core_formula=evaluation.get("core_formula"), core_smiles=evaluation.get("core_smiles"),
                tool_verdict=evaluation["tool_verdict"], applicability=evaluation["applicability"],
                applicability_checks=tuple(t for t in checks if t.check_id.endswith(":template_applicability")),
                evaluation_checks=checks, composition_options=tuple(CoreComposition(**o) for o in evaluation["composition_options"]))
            if any(t.status == "fail" for t in checks) or not admitted(candidate):
                decisions[pair].update(status="program_review_failed")
                continue
            candidates.append(candidate)
            occupied.add(cid)
            admitted_ids.append(cid)
            decisions[pair].update(status="retained", candidate_id=cid, support_peak_id=selection.support_peak_id,
                                   support_anchor=support, evidence_refs=refs, reason=selection.reason)
            audit, audit_ev = self._audit(state, cid, selection.formula_candidate_id, (), relations.paths, rules,
                relations.formula_loss_candidates, strict=False, core_subtype=selection.subtype)
            audits.append(audit)
            added.extend((ev, audit_ev))
        audit_record.update(status=status, adopted_peaks=adopted, program_peaks=program_adopted,
                            admitted_candidate_ids=admitted_ids, candidate_decisions=list(decisions.values()))
        if kg_evidence:
            kg_audit["observation_review"] = kg_observation_audit(getattr(review, "kg_observation_reviews", ()), kg_evidence)
        promotion = getattr(review, "kg_promotion", None)
        if promotion is not None:
            first = ready[0].candidate_id
            ranked_ids = {candidate.candidate_id for candidate in ready}
            proof = validated_kg_promotion(promotion, kg_evidence, first, ranked_ids)
            kg_audit["ranking_decision"] = dict(promotion.model_dump(mode="json"), applied=proof is not None)
            if proof is not None:
                before = next(i for i, c in enumerate(candidates) if c.candidate_id == first)
                promoted = next(i for i, c in enumerate(candidates) if c.candidate_id == promotion.supported_candidate_id)
                candidates.insert(before, candidates.pop(promoted))
        if getattr(self.client.settings, "s3_review_pool", False):
            missing_reason = {
                "input_budget_exceeded": "input_budget_exceeded",
                "reply_unusable": "reply_unusable",
            }.get(status, "no_verified_selection")
            occupied_peaks = {(row["candidate_id"], row["peak_id"]) for row in adopted + program_adopted}
            pending_peaks = [
                dict(formula_candidate_id=t["formula_candidate_id"],
                     precursor_hypothesis_id=t["precursor_hypothesis_id"], peak_id=t["peak_id"],
                     candidate_id=cid, reason=missing_reason if t in ambiguous_peaks else "program_check_pending")
                for t in target_peaks for cid in t["candidate_ids"] if (cid, t["peak_id"]) not in occupied_peaks
            ]
            audit_record["pending_peaks"] = pending_peaks
            for pair, decision in decisions.items():
                target = next(t for t in target_candidates if (t["formula_candidate_id"], t["subtype"]) == pair)
                decision["precursor_hypothesis_id"] = target.get("precursor_hypothesis_id")
                if decision["status"] == "pending":
                    decision.setdefault("reason", missing_reason)
            if kg_evidence:
                for item in kg_audit["observation_review"]["unreviewed"]:
                    item["reason"] = missing_reason
        self.client.persist()
        return tuple(added)

    def scaffold(self,state):
        card=state.facts_result.fact_card
        settings = getattr(self.client, "settings", None)
        evidence_first = getattr(settings, "s3_context_mode", "") == "evidence_first"
        execute_kg_rules = evidence_first and getattr(settings, "s3_kg_rule_execution", False)
        decision_projection = evidence_first and getattr(settings, "s3_decision_projection", True)
        formulas=[f.model_dump(mode="json") for f in card.formula_candidates if f.candidate_id in state.formula_assessment.active_formula_ids]
        if card.formula_loss_search is None or card.basic_peak_relationships is None:
            raise RetryableNodeError("事实卡缺少S1元素差量与基础峰关系记录；请用当前代码新建运行，不在S3补算旧卡")
        active=set(state.formula_assessment.active_formula_ids)
        loss_data=dict(rows=[f.model_dump(mode="json") for f in card.formula_loss_candidates if f.formula_candidate_id in active])
        loss_refs=card.formula_loss_search.evidence_refs
        basic_refs=card.basic_peak_relationships.evidence_refs
        source_options = dict(capture_source=True, precursor_adducts={h.hypothesis_id: h.adduct
            for h in card.precursor_hypotheses}) if evidence_first else {}
        screen,screen_ev=self.runner.call("scaffold_screen",formulas=formulas,peaks=[dict(peak_id=p.peak_id,mz=str(p.mz),intensity=str(p.relative_intensity_pct))
            for p in card.spectrum.peaks],adduct=card.spectrum.declared_adduct,formula_losses=loss_data["rows"],**source_options)
        source_screen = screen
        if evidence_first:
            screen = {key: value for key, value in screen.items() if key != "source_evidence"}
        data,path_ev=self.runner.call("fragment_relationships",
            peak_intensities={p.peak_id:float(p.relative_intensity_pct) for p in card.spectrum.peaks},formula_losses=loss_data["rows"],
            basic_relationships=card.basic_peak_relationships.model_dump(mode="json"),
            **path_search_inputs(card, formulas, loss_data["rows"], source_screen))
        relations=FragmentRelationships(**data,formula_loss_candidates=loss_data["rows"],
            evidence_refs=tuple(dict.fromkeys((path_ev.evidence_id,*loss_refs,*basic_refs))))
        evidence_summary=[]
        fragment_map={f.candidate_id:f for f in card.fragment_formula_candidates}
        peak_map={p.peak_id:p for p in card.spectrum.peaks}
        for formula in formulas:
            direct=[r for r in loss_data["rows"] if r["formula_candidate_id"]==formula["candidate_id"] and r["from_fragment_id"] is None]
            # Balanced per-formula view; one formula's abundant alternative ion
            # formulas must not crowd out another formula's direct losses.
            direct.sort(key=lambda r:(-float(peak_map[fragment_map[r["to_fragment_id"]].peak_id].mz),r["error_mda"]))
            evidence_summary.append(dict(formula_candidate_id=formula["candidate_id"],
                template_support=[dict(subtype=r["subtype"],direct_unit_loss_matches=r["direct_unit_loss_matches"]) for r in screen["rows"] if r["formula_candidate_id"]==formula["candidate_id"]],
                precursor_products=[dict(**r,to_peak_id=fragment_map[r["to_fragment_id"]].peak_id,
                    product_ion_formula=fragment_map[r["to_fragment_id"]].ion_formula) for r in direct[:16]],
                total_direct_loss_candidates=len(direct),evidence_refs=[screen_ev.evidence_id,*loss_refs,*basic_refs,path_ev.evidence_id]))
        payload,rules=self._payload(state,Stage.SCAFFOLD,scaffold_screen=screen,
            fragment_relationships=self._relationship_view(relations,card,state.formula_assessment.active_formula_ids),
            candidate_evidence_comparison=evidence_summary)
        # Keep the complete screen in tool_calls; the model needs candidate options
        # and selected diagnostics, not duplicate rows for every reference compound.
        payload["scaffold_screen"]=dict(screen,rows=[dict(row,diagnostic_hits=row["diagnostic_hits"][:6],
            intensity_ratios=row["intensity_ratios"][:3],contrasting_channels=row["contrasting_channels"][:3],
            missing_peak_applicability=dict(row["missing_peak_applicability"],rows=row["missing_peak_applicability"]["rows"][:2]))
            for row in screen["rows"]])
        payload["scaffold_screen"]["evidence_refs"] = [screen_ev.evidence_id]
        payload["allowed_evidence_ids"] += [screen_ev.evidence_id,path_ev.evidence_id]
        failed_before=scaffold_failure_history(self.client.records,state.formula_review_count)
        # A temporary JSON/schema failure has no result. It must not erase the
        # accepted siblings and repair ledger from the latest substantive attempt.
        previous=next((a for a in reversed(state.attempt_history) if a.stage_id==Stage.SCAFFOLD
            and a.formula_review_round==state.formula_review_count and a.result is not None),None)
        def admitted(candidate):
            return usable_scaffold(candidate,state.excluded_family_ids) and (
                not state.allowed_backtrack_family_ids or candidate.family_id in state.allowed_backtrack_family_ids)
        needs_alternative=bool(previous and previous.result is not None
            and not any(admitted(c) for c in previous.result.candidates))
        payload["scaffold_repair_task"]=dict(pair_constraints_ref="scaffold_screen.core_pair_constraints",
            previous_failed_definitions=list(failed_before.values()),
            reason="no_usable_scaffold" if needs_alternative else "check_core_definitions",
            require_different_combination=needs_alternative,
            active_formula_ids=list(state.formula_assessment.active_formula_ids),
            remaining_attempts_after_this=max(0,1+state.policy.max_retries_per_stage-state.cycle_attempts(Stage.SCAFFOLD)),
            task="按元素差量核对母核和目标；同一失败组合不能换ID重复提交。修复字段错误时实际改变错误定义；已有合格候选由程序继承，模板空缺仍可提出有依据的其他定义。"
                 +("上轮没有可用母核：必须根据当前峰证据选择不同的分子式/母核组合，或提交有依据且元素自洽的模板外母核定义；"
                   "不能仅改ID、说明或置信度。若需新增分子式，提交有证据的formula_proposals交S2复核，不自行激活或改写输入；"
                   "没有依据时明确缺口，不编造可通过的组合。" if needs_alternative else ""))
        retained=[c for c in previous.result.candidates if admitted(c)
            and not any(t.status=="fail" for t in c.evaluation_checks)] if previous and previous.result else []
        payload,pending_references,closed_reference_ids=reference_scope(payload,previous,self.client.records,retained)
        if pending_references:
            payload["scaffold_repair_task"].update(reason="candidate_reference_repair",require_different_combination=False,
                task="本次仅修复scaffold_reference_repair_task指定候选的引用；已通过候选由程序继承，不重新推理或提交其他组合")
        evidence_plan = {}
        composition_evidence = ()
        request_payload = payload
        if evidence_first:
            composition_evidence = program_composition_evidence(card, state.formula_assessment.active_formula_ids)
            evidence_plan = build_scaffold_evidence_plan(card, formulas, source_screen, payload,
                composition_evidence=composition_evidence)
            if execute_kg_rules:
                execution = evaluate_scaffold_rules(card, evidence_plan, payload, composition_evidence)
                extra_peaks = missing_rule_signal_peaks(evidence_plan, execution)
                if extra_peaks:
                    evidence_plan = build_scaffold_evidence_plan(card, formulas, source_screen, payload,
                        composition_evidence=composition_evidence, additional_diagnostic_peaks=extra_peaks)
                evidence_plan, request_payload = with_scaffold_rule_execution(evidence_plan, payload, execution)
            if pending_references:
                evidence_plan["full_review_reasons"].append("candidate_reference_repair")
            elif needs_alternative:
                evidence_plan["full_review_reasons"].append("previous_combination_review")
            if execute_kg_rules:
                evidence_plan = with_pmf_screening_projection(evidence_plan, card, formulas)
            if decision_projection:
                evidence_plan = hydrate_scaffold_ranking_gaps(evidence_plan, composition_evidence)
            original_plan = evidence_plan
            evidence_plan = with_scaffold_decision_projection(
                evidence_plan, request_payload, composition_evidence=composition_evidence,
                enabled=decision_projection, relationships=relations)
            is_smaller = getattr(self.client, "scaffold_projection_is_smaller", None)
            if (evidence_plan["packet"].get("decision_evidence") and is_smaller
                    and not is_smaller(original_plan["packet"], evidence_plan["packet"])):
                evidence_plan = with_scaffold_decision_projection(
                    original_plan, request_payload, composition_evidence=composition_evidence, enabled=False,
                    relationships=relations)
                evidence_plan["decision_projection"]["status"] = "not_smaller"
            if getattr(settings, "s3_candidate_matrix", True) and not pending_references:
                evidence_plan["candidate_evidence_matrix"] = build_candidate_matrix(evidence_plan, request_payload)
            if execute_kg_rules:
                evidence_plan["kg_retrieval"] = retrieve_references(
                    request_payload, evidence_plan, composition_evidence, card.spectrum.declared_adduct,
                    getattr(self.rules, "kg_mixed_polarity_files", ()), card=card,
                    terms=getattr(self.rules, "kg_terms", ()), capabilities=getattr(self.rules, "kg_capabilities", ()))
            if getattr(settings, "s3_targeted_retry", False):
                evidence_plan["followup_context"] = {
                    "run_id": state.run_id,
                    "formula_review_round": state.formula_review_count,
                    "closed_candidate_ids": sorted(closed_reference_ids),
                }
        kg_decisions = decision_evidence(state.current_attempt_id, evidence_plan, composition_evidence)
        try:
            initial_execution = evidence_plan.get("program_rule_execution", {})
            has_kg_evidence = bool(initial_execution.get("channel_evidence", {}).get("bindings"))
            choice_type = ScaffoldKGChoice if has_kg_evidence else ScaffoldChoice
            choice = self.client.request(Stage.SCAFFOLD, STAGE_INSTRUCTIONS[Stage.SCAFFOLD], request_payload,
                                         choice_type, **({"scaffold_plan": evidence_plan} if evidence_first else {}))
        except ModelInputBudgetExceeded as exc:
            retained_ids = {c.candidate_id for c in retained}
            audits = tuple(a for a in previous.result.peak_audits if a.target_id in retained_ids) if previous else ()
            pending = pending_scaffold_combinations(evidence_plan, retained)
            message = str(exc) + (f"；保留{len(pending)}项未完成核验的母核组合" if pending else "")
            gap = UnresolvedQuestion(question=message, missing_evidence=("scaffold_input_budget",))
            return NodeOutput(ScaffoldAssessment(attempt_id=state.current_attempt_id,status="partial",
                candidates=tuple(retained), peak_audits=audits,
                unresolved=(gap,)+pending_scaffold_formulas(evidence_plan, retained)+pending_scaffold_ranking_gaps(evidence_plan),
                fragment_relationships=relations,
                pending_candidates=pending,
                program_composition_evidence=composition_evidence,
                kg_decision_evidence=kg_decisions,
                template_coverage=tuple(TemplateCoverage(**r) for r in screen["template_coverage"])),
                (*rules,screen_ev,path_ev))
        candidates,audits,added,rejected=[],[],list(rules)+[screen_ev,path_ev],[]
        formula_map={f["candidate_id"]:f["formula"] for f in formulas}
        model_record = getattr(self.client, "last_record", None)
        if not model_record or model_record.get("attempt_id") != state.current_attempt_id:
            model_record=next(r for r in reversed(self.client.records) if r.get("attempt_id")==state.current_attempt_id)
        if "ranking_gap_review" in evidence_plan:
            model_record["scaffold_ranking_gap_review"] = evidence_plan["ranking_gap_review"]
        if (kg_audit := model_record.get("scaffold_kg_rule_execution")) is not None:
            findings = prefetched_kg_findings(kg_audit)
            if findings:
                kg_audit["first_observation_review"] = kg_observation_audit(
                    getattr(choice, "kg_observation_reviews", ()), findings)
        allowed_rules={e.evidence_id for e in card.evidence+state.evidence_registry+rules if e.kind=="rule"}
        input_scope = model_record.get("scaffold_input_scope", {})
        allowed_evidence_ids = input_scope.get("evidence_ids", payload["allowed_evidence_ids"])
        allowed_rules.intersection_update(input_scope.get("rule_ids", allowed_rules))
        reference_proposals=dict(pending_references)
        reference_errors={cid:[i for i in payload.get("scaffold_reference_repair_task",{}).get("reference_issues",())
            if i["candidate_id"]==cid] for cid in pending_references}
        seen=set()
        failures=[]
        unseen_loss_refs = []
        unseen_assignment_refs = []
        channel_conflicts = []
        deferred_proposals = []
        short_review_pairs = input_scope.get("reviewed_pairs")
        if short_review_pairs is not None:
            short_review_pairs = {tuple(row) for row in short_review_pairs}
        assignment_scope = {field: set(input_scope[field + "s"])
            for field in ("peak_id", "fragment_candidate_id", "path_id", "loss_observation_id")
            if field + "s" in input_scope}
        for c in choice.candidates:
            if pending_references and c.candidate_id in closed_reference_ids:
                model_record.setdefault("ignored_completed_scaffold_submissions",[]).append(dict(candidate_id=c.candidate_id,
                    reason="已通过母核由程序继承，引用修复不重新核算"));continue
            if pending_references and c.candidate_id not in pending_references:
                rejected.append(RejectedCandidate(candidate_id=c.candidate_id,reason="不属于本次引用修复目标；未作为化学否决"));continue
            if c.candidate_id in seen:
                rejected.append(RejectedCandidate(candidate_id=c.candidate_id,reason="母核候选ID重复，本轮重复项未处理"));continue
            seen.add(c.candidate_id)
            if "loss_candidate_ids" in input_scope:
                visible = set(input_scope["loss_candidate_ids"])
                assignments = tuple(a for a in c.peak_assignments if a.loss_candidate_id is None or a.loss_candidate_id in visible)
                if len(assignments) != len(c.peak_assignments):
                    unseen_loss_refs.extend(dict(candidate_id=c.candidate_id, peak_id=a.peak_id,
                        loss_candidate_id=a.loss_candidate_id) for a in c.peak_assignments if a not in assignments)
                    c = c.model_copy(update={"peak_assignments": assignments})
            if assignment_scope:
                assignments = []
                for assignment in c.peak_assignments:
                    missing = {field: getattr(assignment, field) for field, visible in assignment_scope.items()
                               if getattr(assignment, field) is not None and getattr(assignment, field) not in visible}
                    if missing:
                        unseen_assignment_refs.append(dict(candidate_id=c.candidate_id, peak_id=assignment.peak_id,
                                                           references=missing))
                    else:
                        assignments.append(assignment)
                if len(assignments) != len(c.peak_assignments):
                    c = c.model_copy(update={"peak_assignments": tuple(assignments)})
            proposal=c.model_dump(mode="json")
            if c.candidate_id in pending_references and reference_identity(proposal)!=reference_identity(pending_references[c.candidate_id]):
                reference_errors[c.candidate_id]=[dict(candidate_id=c.candidate_id,field_path="$.candidates",
                    reference_id="",reason="引用修复改变了母核/组成/峰式或通道，保留原提案，只修引用及相关analysis")]
                continue
            invalid_refs=reference_issues(proposal,allowed_evidence_ids,allowed_rules)
            if c.analysis and c.analysis.target_kind != "scaffold":
                invalid_refs.append(dict(field_path="$.analysis.target_kind", reference_id=c.analysis.target_kind,
                    reason="母核分析的target_kind必须是scaffold；无法确认时可省略analysis", suggested_id="scaffold"))
            if c.analysis and c.analysis.target_id != c.candidate_id:
                invalid_refs.append(dict(field_path="$.analysis.target_id", reference_id=c.analysis.target_id,
                    reason="母核分析的target_id必须取同一候选的candidate_id；无法确认时可省略analysis", suggested_id=c.candidate_id))
            if invalid_refs:
                reference_errors[c.candidate_id]=[dict(candidate_id=c.candidate_id,formula_candidate_id=c.formula_candidate_id,
                    **issue) for issue in invalid_refs]
                reference_proposals[c.candidate_id]=proposal
                rejected.append(RejectedCandidate(candidate_id=c.candidate_id,reason="候选引用待修复，非化学否决："+
                    "；".join(i["field_path"]+"="+i["reference_id"] for i in invalid_refs)))
                continue
            reference_errors.pop(c.candidate_id,None);reference_proposals.pop(c.candidate_id,None)
            if c.formula_candidate_id not in state.formula_assessment.active_formula_ids:
                rejected.append(RejectedCandidate(candidate_id=c.candidate_id,reason="提案引用未激活分子式；未作为家族反证",evidence_refs=(screen_ev.evidence_id,)))
                continue
            if short_review_pairs is not None and (c.formula_candidate_id, c.subtype) not in short_review_pairs:
                deferred_proposals.append(c)
                continue
            fingerprint=scaffold_fingerprint(c.model_dump(mode="json"),formula_map[c.formula_candidate_id])
            if fingerprint in failed_before:
                prior=failed_before[fingerprint]
                rejected.append(RejectedCandidate(candidate_id=c.candidate_id,
                    reason="相同内容的失败母核提案重复提交；换ID不构成修复："+prior["reason"],evidence_refs=tuple(prior["evidence_refs"])))
                model_record.setdefault("ignored_repeated_scaffold_failures",[]).append(dict(candidate_id=c.candidate_id,fingerprint=fingerprint))
                continue
            evaluation,ev=self.runner.call("evaluate_scaffold",candidate=c.model_dump(mode="json"),screen=screen)
            checks=tuple(self._check(c.candidate_id,t["name"],t["status"],t["reason"],ev) for t in evaluation["checks"])
            bad=[t for t in checks if t.status=="fail"]
            if bad:
                failures.append(dict(fingerprint=fingerprint,formula_review_round=state.formula_review_count,
                    candidate_id=c.candidate_id,formula_candidate_id=c.formula_candidate_id,subtype=c.subtype,
                    target_formula=formula_map[c.formula_candidate_id],reason="；".join(t.reason for t in bad),evidence_refs=[ev.evidence_id]))
                failed_before[fingerprint]=failures[-1]
            if evaluation.get("proposal_failure_code")=="core_exceeds_target":
                rejected.append(RejectedCandidate(candidate_id=c.candidate_id,reason=failures[-1]["reason"],evidence_refs=(ev.evidence_id,)))
                added.append(ev)
                continue
            if (evidence_first and getattr(settings, "s3_candidate_matrix", True)
                    and getattr(settings, "s3_relative_channels", True)):
                c, conflicts = check_assignment_channels(c, evidence_plan)
                channel_conflicts.extend(conflicts)
            audit,audit_ev=self._audit(state,c.candidate_id,c.formula_candidate_id,c.peak_assignments,relations.paths,rules,relations.formula_loss_candidates,strict=False,core_subtype=c.subtype)
            accepted=tuple(row.assignment for row in audit.rows if row.assignment)
            candidates.append(ScaffoldCandidate(**c.model_dump(exclude={"peak_assignments","core_formula","core_smiles"}),peak_assignments=accepted,
                core_formula=evaluation.get("core_formula"),core_smiles=evaluation.get("core_smiles"),
                tool_verdict=evaluation["tool_verdict"],applicability=evaluation["applicability"],
                applicability_checks=tuple(t for t in checks if t.check_id.endswith(":template_applicability")),evaluation_checks=checks,
                composition_options=tuple(CoreComposition(**o) for o in evaluation["composition_options"])))
            audits.append(audit);added.extend((ev,audit_ev))
        model_record["scaffold_proposal_failures"]=failures
        if channel_conflicts:
            model_record["scaffold_channel_conflicts"] = channel_conflicts
        if unseen_loss_refs:
            model_record["unseen_scaffold_loss_refs"] = unseen_loss_refs
        if unseen_assignment_refs:
            model_record["unseen_scaffold_assignment_refs"] = unseen_assignment_refs
        if deferred_proposals:
            model_record["scaffold_deferred_proposals"] = [proposal.model_dump(mode="json") for proposal in deferred_proposals]
        model_record["reference_issues"]=[i for rows in reference_errors.values() for i in rows]
        model_record["reference_repair_candidates"]=list(reference_proposals.values())
        self.client.persist()
        # A retry may return only repaired candidates. Keep previously accepted
        # hypotheses and their annotations, with their original evidence links.
        if previous and previous.result:
            present={c.candidate_id for c in candidates}
            for c in previous.result.candidates:
                if c.candidate_id not in present and not any(t.status=="fail" for t in c.evaluation_checks):
                    candidates.append(c)
                    audits.extend(a for a in previous.result.peak_audits if a.target_id==c.candidate_id)
        omitted=[]
        if len(candidates)>3:
            prior_ids=[c.candidate_id for c in previous.result.candidates] if previous and previous.result else []
            preferred={cid:i for i,cid in enumerate(prior_ids)}
            ordered=sorted(candidates,key=lambda c:preferred.get(c.candidate_id,len(preferred)))
            kept={c.candidate_id for c in ordered[:3]}
            omitted=[c.candidate_id for c in candidates if c.candidate_id not in kept]
            candidates=[c for c in candidates if c.candidate_id in kept]
            audits=[a for a in audits if a.target_id in kept]
        if evidence_first and not previous and (short_review_pairs is not None
                or "scaffold_kg_rule_execution" in model_record):
            added.extend(self._scaffold_local_review(state, model_record, evidence_plan, payload, screen, relations, rules,
                candidates, audits, composition_evidence, deferred_proposals, admitted))
            resolved = {(candidate.formula_candidate_id, candidate.subtype) for candidate in candidates if admitted(candidate)}
            deferred_proposals = [p for p in deferred_proposals if (p.formula_candidate_id, p.subtype) not in resolved]
        if decision_projection:
            preserved = preserve_rule_hypothesis_compositions(candidates, audits, composition_evidence)
            if preserved:
                model_record["scaffold_preserved_rule_compositions"] = preserved
                self.client.persist()
        unresolved=choice.unresolved+tuple(UnresolvedQuestion(question="母核"+a.target_id+"峰归属需修复："+"；".join(a.annotation_errors[:5]),
            missing_evidence=("valid_peak_assignment_rule_and_channel",)) for a in audits if a.annotation_errors)
        unresolved += tuple(UnresolvedQuestion(
            question=f"{r['candidate_id']} 的 {r['peak_id']} 所报通道 {r['channel']} 要求差量 {r['expected']}，"
                     f"实际绑定差量为 {r['observed']}。仅保留组成关系，该通道及对应解释待核验。",
            missing_evidence=("consistent_precursor_loss_channel",)) for r in channel_conflicts)
        if unseen_loss_refs:
            unresolved+=(UnresolvedQuestion(question="部分峰归属引用了本次未发送的组成关系，见模型调用记录",
                missing_evidence=("visible_loss_candidate",)),)
        if unseen_assignment_refs:
            unresolved+=(UnresolvedQuestion(question="部分峰归属引用了本次未发送的峰、离子式、路径或质量差，见模型调用记录",
                missing_evidence=("visible_peak_assignment_evidence",)),)
        if model_record.get("scaffold_quarantined_peak_assignments"):
            unresolved+=(UnresolvedQuestion(question="部分模型峰归属的组成关系编号格式无效，已隔离该归属，原提案见模型调用记录",
                missing_evidence=("valid_loss_candidate_id",)),)
        if deferred_proposals:
            deferred_names = "、".join(f"{p.formula_candidate_id}/{p.subtype}" for p in deferred_proposals)
            unresolved+=(UnresolvedQuestion(question=f"提案 {deferred_names} 超出短包可复核范围，留待完整核验",
                missing_evidence=("full_scaffold_review",)),)
        represented={c.formula_candidate_id for c in candidates}
        if omitted:unresolved+=(UnresolvedQuestion(question="S3重试合并后超出3个候选预算，未继续的提案："+
            ",".join(omitted)+"；只表示预算省略，不构成化学否决，原提案保留在model_calls",missing_evidence=("scaffold_candidate_budget",)),)
        unresolved+=tuple(UnresolvedQuestion(question=f"分子式{f['candidate_id']}尚无母核提案；模板覆盖和最多3个提案的预算不构成化学排除",
            missing_evidence=("scaffold_hypothesis_review",)) for f in formulas if f["candidate_id"] not in represented)
        invalid=[c for c in candidates if any(t.status=="fail" for t in c.evaluation_checks)]
        number=state.cycle_attempts(Stage.SCAFFOLD)
        no_usable=not any(admitted(c) for c in candidates)
        can_retry=number<1+state.policy.max_retries_per_stage
        repair=(bool(invalid) or no_usable or bool(reference_proposals)) and can_retry
        if reference_proposals:
            unresolved+=tuple(UnresolvedQuestion(question="母核"+cid+"的引用尚未修复；"+
                ("仅补查本候选，已通过候选继承" if can_retry else "尝试预算耗尽，未进入可交付母核；其他已通过候选保留"),
                missing_evidence=("valid_candidate_evidence_references",)) for cid in reference_proposals)
        program_proposals=()
        strong_ids={p.peak_id for p in card.spectrum.peaks if float(p.relative_intensity_pct)>3}
        active_ids=state.formula_assessment.active_formula_ids if state.formula_assessment else ()
        strict_support={fid:{r.peak_id for r in card.fragment_formula_candidates
            if r.formula_candidate_id==fid and r.mass_match_tier=="strict" and r.peak_id in strong_ids}
            for fid in active_ids}
        # The extra-formula precheck never requires the old candidates to have
        # strict support first; it only records whether support is thin or no
        # element-feasible registered core exists.
        from ..spectrum.formula_review import scaffold_formula_supplement_needed
        if scaffold_formula_supplement_needed(screen,active_ids,strict_support,bool(payload["rules"]),
                no_usable,repair,state.formula_review_count,state.policy.max_formula_reviews):
            program_proposals,precheck_ev=self._formula_supplement_precheck(state,payload,card,strong_ids)
            added.append(precheck_ev)
            if program_proposals:
                unresolved+=(UnresolvedQuestion(question="本轮母核尝试预算用尽，且活动分子式strict碎片支持不足或没有元素可行的已登记母核；"
                    "程序已从已加载规则表预核算有限额外中性分子式，逐项记录strict/expanded/范围内无匹配/未计算；"
                    "满足strict与第二项独立支持的假设交S2既有一次复核，前体5ppm失败与扩展窗口分别保留，不判质量通过",
                    missing_evidence=("strict_fragment_support_for_additional_formula",)),)
        if invalid:
            unresolved+=tuple(UnresolvedQuestion(question=f"母核{c.candidate_id}定义提案待修复；不否决其类别分析："+
                "；".join(t.reason for t in c.evaluation_checks if t.status=="fail"),
                missing_evidence=("consistent_core_definition",)) for c in invalid)
        if no_usable:
            unresolved+=(UnresolvedQuestion(question="本轮尚无可用母核；"+
                ("使用剩余预算按失败约束提出不同且有依据的分子式/母核组合" if repair else "本轮母核尝试预算已用完，保留候选与缺口；不构成全部母核或分子式的化学排除"),
                missing_evidence=("alternative_scaffold_combination",)),)
        errors=(WorkflowError(error_type="ScaffoldReferenceError",message="仅修复母核候选引用："+
            ",".join(reference_proposals)+"；具体字段见reference_issues，已通过候选继承，不重新生成",retryable=True),) if repair and reference_proposals else (
            WorkflowError(error_type="ScaffoldCombinationIncomplete",message=
            "本轮无可用母核；按失败指纹及元素约束提出不同且有依据的分子式/母核组合或模板外定义；不得换ID重复失败方案",retryable=True),) if repair and no_usable else (
            WorkflowError(error_type="ScaffoldDefinitionError",message="母核定义待修复："+
            "；".join(c.candidate_id+"："+"；".join(t.reason for t in c.evaluation_checks if t.status=="fail") for c in invalid)
            +"；改变实际错误定义或选择其他有依据组合，仅改ID不构成修复；已有合格候选保留",retryable=True),) if repair else ()
        pending = pending_scaffold_combinations(evidence_plan, (c for c in candidates if admitted(c)))
        unresolved += pending_scaffold_formulas(evidence_plan, (c for c in candidates if admitted(c)))
        unresolved += pending_scaffold_ranking_gaps(evidence_plan)
        if deferred_proposals:
            existing_pairs = {(row.formula_candidate_id, row.subtype) for row in pending}
            precursor_by_formula = {row["candidate_id"]: row["precursor_hypothesis_id"] for row in formulas}
            for proposal in deferred_proposals:
                pair = (proposal.formula_candidate_id, proposal.subtype)
                if pair not in existing_pairs:
                    pending += (ScaffoldPendingCandidate(formula_candidate_id=proposal.formula_candidate_id,
                        precursor_hypothesis_id=precursor_by_formula[proposal.formula_candidate_id],
                        family_id=proposal.family_id, subtype=proposal.subtype, status="template_gap",
                        evidence_refs=(screen_ev.evidence_id,)),)
                    existing_pairs.add(pair)
        return NodeOutput(ScaffoldAssessment(attempt_id=state.current_attempt_id,status="failed" if repair else "partial",
            candidates=tuple(candidates),errors=errors,formula_proposals=tuple(choice.formula_proposals)+tuple(program_proposals),
            experience_retrieval=self._experience(payload),requested_rule_topics=choice.requested_rule_topics,
            alternative_family_ids=choice.alternative_family_ids,rejected=tuple(rejected),unresolved=unresolved,fragment_relationships=relations,
            pending_candidates=pending,
            program_composition_evidence=composition_evidence,
            kg_decision_evidence=kg_decisions,
            peak_audits=tuple(audits),template_coverage=tuple(TemplateCoverage(**r,evidence_refs=(screen_ev.evidence_id,)) for r in screen["template_coverage"]),
            rule_refs=tuple(r["evidence_id"] for r in payload["rules"] if r["evidence_id"] in allowed_rules)),tuple(added))

    def _formula_supplement_precheck(self,state,payload,card,strong):
        """Bounded program precheck when S3 or S4 exhausts without a usable plan.

        Precursor enumeration stays at 5 ppm. Extra neutral formulas come only
        from already loaded rule tables; their actual ppm is recorded as an
        extended-window hypothesis. Fragments are still searched at 20 ppm and
        classified per item, so an extended precursor never downgrades a
        actually strict fragment hit.
        """
        # Reuse composition tables already loaded in earlier stages (for
        # example the S3 screening table); no new skill is loaded here.
        from ..reporting.reporting import inherited_rule_excerpts
        rules=list(payload["rules"])
        seen={r["evidence_id"] for r in rules}
        inherited=inherited_rule_excerpts(self.client.records,state.evidence_registry,limit=12,
            terms=("methoxy","甲氧"),adduct=card.spectrum.declared_adduct,include_program_tables=True)
        for e,text in inherited:
            if any("screening-table" in r["source"] or "composition" in r["source"] for r in rules):
                break
            if e.evidence_id not in seen and ("screening-table" in e.reference or "composition" in e.reference):
                rules.append(dict(evidence_id=e.evidence_id,source=e.reference,excerpt=text));seen.add(e.evidence_id)
        data,ev=self.runner.call("formula_review_seeds",rules=rules,
            precursor_hypotheses=[h.model_dump(mode="json") for h in card.precursor_hypotheses],
            peaks=[dict(peak_id=p.peak_id,mz=str(p.mz),relative_intensity_pct=str(p.relative_intensity_pct))
                   for p in card.spectrum.peaks],
            existing_formulas=[dict(formula=f.formula,precursor_hypothesis_id=f.precursor_hypothesis_id)
                               for f in card.formula_candidates])
        proposals=[]
        for seed in data.get("evaluated_candidates",()):
            strict=[pid for pid in seed.get("strict_support_peak_ids",()) if pid in strong]
            support=[pid for pid in seed.get("verified_support_peak_ids",()) if pid in strong]
            if (not seed.get("eligible_for_proposal") or not strict or len(support)<2
                    or not seed.get("rule_refs") or float(seed.get("ppm_abs",999))>20.0):
                continue
            proposals.append(FormulaProposal(formula=seed["formula"],
                precursor_hypothesis_id=seed["precursor_hypothesis_id"],
                reason=("程序预核算：前体仍按5ppm枚举未通过；在"+seed["precursor_hypothesis_id"]+
                        "质量解释下前体偏差"+f"{float(seed['ppm_abs']):.2f}"+"ppm；碎片统一按20ppm搜索，"
                        +str(len(strict))+"个不同强峰为strict命中；并有已加载规则表支持。"
                        "仅作暂定假设，不判质量通过，也不否定独立成立的碎片、组成或母核证据。"),
                support_peak_ids=tuple(dict.fromkeys((*strict,*support)))[:8],
                evidence_refs=(ev.evidence_id,),rule_refs=tuple(seed["rule_refs"])))
        return tuple(proposals[:3]),ev

    def modification(self,state):
        from ..assembly.modification_counts import prepare_count_review, count_supplements, order_count_candidates, count_review_record
        from ..assembly.modification_scope import unrepairable_catalog_gap

        payload,rules=self._payload(state,Stage.MODIFICATION)
        scaffolds={c.candidate_id:c for c in state.scaffold_assessment.candidates}
        card=state.facts_result.fact_card
        strong_ids={p.peak_id for p in card.spectrum.peaks if float(p.relative_intensity_pct)>3}
        known=card.evidence+state.evidence_registry+rules
        family_data,family_ev=self.runner.call("family_review_check",input_hash=state.input_hash,
            active_formula_ids=list(state.formula_assessment.active_formula_ids),
            scaffolds=[dict(candidate_id=c.candidate_id,family_id=c.family_id) for c in scaffolds.values()],
            peak_ids=[p.peak_id for p in card.spectrum.peaks],evidence_ids=[e.evidence_id for e in known if e.kind=="tool"],
            rule_ids=[e.evidence_id for e in known if e.kind=="rule" and e.reference.startswith("skills/")],
            reviews=self.family_reviews.model_dump(mode="json"))
        family_checks=tuple(self._check(r["scaffold_candidate_id"],"family_review",r["status"],r["reason"],family_ev,"family")
            for r in family_data["rows"])
        vetoes={c.target_id:c for c in family_checks if c.status=="fail"}
        veto_candidates=[ModificationCandidate(candidate_id="family-veto-"+sid,scaffold_candidate_id=sid,
            consistency_checks=(CheckResult(**dict(c.model_dump(),target_id="family-veto-"+sid,check_id="family-veto-"+sid+":family_review")),),
            evidence_refs=(family_ev.evidence_id,)) for sid,c in vetoes.items()]
        payload["scaffolds"]=[c for c in payload["scaffolds"] if c["candidate_id"] not in vetoes]
        payload["family_review_checks"]=family_data
        payload["allowed_evidence_ids"].append(family_ev.evidence_id)
        if not payload["scaffolds"]:
            return NodeOutput(ModificationAssessment(attempt_id=state.current_attempt_id,status="partial",
                candidates=tuple(veto_candidates),family_checks=family_checks,experience_retrieval=self._experience(payload)),rules+(family_ev,))
        scope=modification_scope(state,vetoes)
        if not scope["target_scaffold_ids"] and state.modification_assessment:
            retained=tuple(c for c in state.modification_assessment.candidates if c.candidate_id in scope["retained_candidate_ids"])
            branches=tuple(CandidateBranch(target_id=sid,status="excluded" if sid in vetoes else "ready",
                generated_candidate_ids=tuple(c.candidate_id for c in retained if c.scaffold_candidate_id==sid),
                reason="人工家族反证已登记" if sid in vetoes else "已有可用方案，程序继承，不再次请求模型") for sid in scaffolds)
            result=state.modification_assessment.model_copy(update=dict(attempt_id=state.current_attempt_id,status="partial",errors=(),
                candidates=retained+tuple(veto_candidates),branches=branches,family_checks=family_checks))
            return NodeOutput(result,rules+(family_ev,))
        payload=scope_modification_payload(payload,state,scope)
        # Select paths and the bounded relation table only after vetoes and completed branches exit.
        relations=state.scaffold_assessment.fragment_relationships
        scoped_formulas=tuple(dict.fromkeys(c["formula_candidate_id"] for c in payload["scaffolds"]))
        payload["fragment_relationships"] = self._relationship_view(relations,card,scoped_formulas) if relations else None
        annotations = (modification_compositions(state.scaffold_assessment, card, payload)
                       if self.client.settings.s4_program_composition else {})
        count_review = (prepare_count_review(state.scaffold_assessment, card, payload, self.client.records)
                        if self.client.settings.s4_program_composition else {})
        payload=project_stage_input(payload)
        choice,schema_issues=self._candidate_choice(state,Stage.MODIFICATION,payload,ModificationChoice,ModificationProposal)
        ignored=[row for row in schema_issues if closed_submission(row,scope)]
        schema_issues=[row for row in schema_issues if not closed_submission(row,scope)]
        allowed_rules={e.evidence_id for e in known if e.kind=="rule"}
        issues=[];reference_repair_candidates=[];reference_rejected=[];proposal_issues=list(schema_issues)
        def reject_proposal(c,message):
            proposal_issues.append(dict(candidate_id=c.candidate_id,scaffold_candidate_id=c.scaffold_candidate_id,
                reason=message,proposal=c.model_dump(mode="json")))
            reference_rejected.append(RejectedCandidate(candidate_id=c.candidate_id,reason="提案待修复，非化学否决："+message))
        formulas={f.candidate_id:f for f in state.facts_result.fact_card.formula_candidates}
        candidates,added=list(veto_candidates),list(rules)+[family_ev]
        seen_proposals=set()
        generated_counts = {}
        def proposals():
            yield from choice.candidates
            # Keep every model failure on the existing repair path. Additional
            # plans go through exactly the same reference, plan and peak checks.
            if (not self.client.settings.s4_program_composition or not state.scaffold_assessment.program_composition_evidence
                    or issues or proposal_issues or choice.formula_proposals or choice.requested_rule_topics):
                return
            prior = state.modification_assessment.candidates if state.modification_assessment else ()
            for data, origin in count_supplements(state.scaffold_assessment, payload, candidates, prior, seen_proposals):
                generated_counts[data["candidate_id"]] = origin
                yield ModificationProposal(**data)

        for c in proposals():
            if c.scaffold_candidate_id in scope["completed_scaffold_ids"]:
                ignored.append(dict(candidate_id=c.candidate_id,scaffold_candidate_id=c.scaffold_candidate_id,
                                    reason="已通过分支重交，由程序继承，不再次计算"));continue
            if c.candidate_id in scope["retained_candidate_ids"]:
                reject_proposal(c,"未完成分支不能复用已保留候选ID");continue
            if c.candidate_id in seen_proposals:
                reject_proposal(c,"修饰候选ID重复，须使用唯一ID");continue
            seen_proposals.add(c.candidate_id)
            invalid=reference_issues(c.model_dump(mode="json"),payload["allowed_evidence_ids"],allowed_rules)
            if invalid:
                issues.extend(dict(candidate_id=c.candidate_id,scaffold_candidate_id=c.scaffold_candidate_id,**i) for i in invalid)
                reference_repair_candidates.append(c.model_dump(mode="json"))
                reference_rejected.append(RejectedCandidate(candidate_id=c.candidate_id,
                    reason="提案引用待修复，非化学否决："+"；".join(i["field_path"]+"="+i["reference_id"] for i in invalid)))
                continue
            sc=scaffolds.get(c.scaffold_candidate_id)
            if sc is None:
                reject_proposal(c,"修饰引用了不存在的母核候选");continue
            if sc.candidate_id in vetoes:
                reject_proposal(c,"修饰引用了已由人工反证否决的母核家族");continue
            if c.analysis and (c.analysis.target_id!=c.candidate_id or c.analysis.target_kind!="modification"):
                reject_proposal(c,"analysis须对应当前修饰候选自身ID与类型");continue
            if c.analysis and any(count_label_conflict(t.text) for t in c.analysis.supports+c.analysis.cautions):
                reject_proposal(c,"修饰分析中甲氧基中文数量与英文名称矛盾；按程序组合修正，例如六甲氧基不是heptamethoxy");continue
            # Chemical unit deltas belong to the fixed catalog. Retain the raw
            # model reply in model_calls, but never multiply model-written total
            # changes by count a second time.
            normalized=[]
            for m in c.modifications:
                name=MOD_ALIASES.get(m.name,m.name)
                if name in MODIFICATIONS:
                    normalized.append(Modification.model_validate({**m.model_dump(),"name":name,
                        "element_deltas":[dict(element=e,count=n) for e,n in MODIFICATIONS[name][0].items()]}))
                else:normalized.append(m)
            if tuple(normalized)!=c.modifications:
                self.client.records[-1].setdefault("program_normalized_modification_units",[]).append(c.candidate_id)
                self.client.persist()
                c=c.model_copy(update={"modifications":tuple(normalized)})
            if c.composition_option_id:
                option=next((o for o in sc.composition_options if o.option_id==c.composition_option_id),None)
                if option is None:
                    reject_proposal(c,"composition_option_id不属于所选母核；复制提供的comp-方案ID");continue
                if c.core_formula and c.core_formula!=option.core_formula:
                    reject_proposal(c,"core_formula与composition_option_id冲突；只选择方案ID，不重写组成");continue
                if c.modifications and [(m.name,m.count,m.element_deltas) for m in c.modifications] != [(m.name,m.count,m.element_deltas) for m in option.modifications]:
                    reject_proposal(c,"modifications与所选程序方案冲突；只选择方案ID，位置另填position_hypotheses");continue
                positions={p.modification_name:p for p in c.position_hypotheses}
                if len(positions)!=len(c.position_hypotheses) or not set(positions)<={m.name for m in option.modifications}:
                    reject_proposal(c,"位置假设引用了重复或方案中不存在的修饰");continue
                mods=tuple(Modification(**dict(m.model_dump(),position_candidates=positions[m.name].position_candidates,
                    evidence_refs=positions[m.name].evidence_refs)) if m.name in positions else m for m in option.modifications)
                c=ModificationProposal(**dict(c.model_dump(exclude={"core_formula","modifications"}),core_formula=option.core_formula,modifications=mods))
            elif c.core_formula is None and sc.composition_options:
                reject_proposal(c,"登记路径选择composition_option_id；模板外路径须使用已核对的core_formula并显式填写modifications");continue
            checked_generic=any(t.check_id==sc.candidate_id+":generic_core_definition" and t.status=="pass" for t in sc.evaluation_checks)
            generic=not sc.composition_options
            if checked_generic and c.core_formula!=sc.core_formula:
                reject_proposal(c,"模板外修饰不能改变S3已核对的母核分子式");continue
            generic_smiles=c.core_smiles or sc.core_smiles
            target=formulas[sc.formula_candidate_id].formula
            plan,ev=self.runner.call("modification_plan_check",core_formula=c.core_formula,
                modifications=[m.model_dump(mode="json") for m in c.modifications],target_formula=target,
                allowed_core_formulas=sorted({o.core_formula for o in sc.composition_options}),
                allowed_compositions=[o.model_dump(mode="json") for o in sc.composition_options],
                validated_core_smiles=generic_smiles,core_subtype=sc.subtype,family_id=sc.family_id,
                inherited_core_formula=sc.core_formula,inherited_core_smiles=sc.core_smiles)
            if checked_generic and plan["generic_core_definition"].get("core_smiles",sc.core_smiles)!=sc.core_smiles:
                reject_proposal(c,"不能在修饰阶段替换已核对的母核拓扑；沿用S3定义");continue
            # A program alternative inherits only checked, same-parent model
            # composition assignments. It has no model mechanism or site claim.
            assignments={} if c.candidate_id in generated_counts else {a.peak_id:a for a in sc.peak_assignments}
            if state.attempt_history and state.attempt_history[-1].stage_id==Stage.MODIFICATION and state.attempt_history[-1].result:
                prior=next((m for m in state.attempt_history[-1].result.candidates if m.candidate_id==c.candidate_id
                    and m.scaffold_candidate_id==c.scaffold_candidate_id and m.core_formula==c.core_formula
                    and [(t.name,t.count,t.element_deltas) for t in m.modifications]==[(t.name,t.count,t.element_deltas) for t in c.modifications]),None)
                if prior:assignments.update({a.peak_id:a for a in prior.peak_assignments})
            assignments.update({a.peak_id:a for a in c.peak_assignments})
            audit,audit_ev=self._audit(state,c.candidate_id,sc.formula_candidate_id,tuple(assignments.values()),relations.paths if relations else (),rules,
                relations.formula_loss_candidates if relations else (),strict=False,core_subtype=sc.subtype)
            audit=inherit_compositions(audit, annotations.get(sc.candidate_id))
            assignments={row.peak_id:row.assignment for row in audit.rows if row.assignment}
            identity=plan["modification_checks"]
            identity_status="fail" if any(t["status"]=="fail" for t in identity) else "unknown" if any(t["status"]=="unknown" for t in identity) else "pass"
            definition=plan["generic_core_definition"]
            core_status="pass" if plan["core_supported"] else "unknown" if generic and definition["status"]!="fail" else "fail"
            checks=(self._check(c.candidate_id,"core_definition",core_status,
                        f"core={c.core_formula}; registered cores={sorted({o.core_formula for o in sc.composition_options})}; generic={plan['generic_core_definition']['status']}",ev,"proposal"),
                    self._check(c.candidate_id,"balance","unknown" if plan["matches"] is None else "pass" if plan["matches"] else "fail",
                        f"computed={plan['computed_formula']}; target={target}",ev,"proposal"),
                    self._check(c.candidate_id,"modification_identity",identity_status,json.dumps(identity,ensure_ascii=False),ev,"proposal"),
                    self._check(c.candidate_id,"registered_composition","pass" if plan["registered_plan"] else "unknown",
                        "核对是否属于已登记的有限组分组合；未列入不默认通过，也不作为家族反证",ev),
                    self._check(c.candidate_id,"parent_core_binding",plan["parent_core_binding"]["status"],
                        plan["parent_core_binding"]["reason"],ev,"proposal"),
                    self._check(c.candidate_id,"strong_peak_audit","unknown" if audit.unexplained_strong_peak_ids else "pass",
                        "未解释强峰："+(",".join(audit.unexplained_strong_peak_ids) or "无；组成关系与规则假设分层记录，机制及位置未确证"),audit_ev))
            if generic:
                checks+=(self._check(c.candidate_id,"generic_core_definition",definition["status"],definition["reason"],ev,"proposal"),)
            positions=tuple(self._check(c.candidate_id,f"position-{i}","unknown",
                f"{m.name}：位置候选={list(m.position_candidates)}；环侧归属是线索，尚无独立位点验证器，不能写成确证",audit_ev)
                for i,m in enumerate(c.modifications))
            candidates.append(ModificationCandidate(**c.model_dump(exclude={"peak_assignments","position_hypotheses","core_smiles"}),
                core_smiles=definition.get("core_smiles") if generic else sc.core_smiles,
                peak_assignments=tuple(assignments.values()),
                peak_audit=audit,stereo_status="ambiguous",consistency_checks=checks,position_checks=positions))
            added.extend((ev,audit_ev))
        unresolved=choice.unresolved
        # Preserve successful candidates when a retry only repairs another
        # proposal, or when an unvalidated revision reuses the same ID.
        if state.modification_assessment:
            for prior in state.modification_assessment.candidates:
                if prior.scaffold_candidate_id in vetoes:continue
                revised=next((c for c in candidates if c.candidate_id==prior.candidate_id),None)
                if revised is None:
                    candidates.append(prior)
                    if usable_modification(prior) and any(r.candidate_id==prior.candidate_id for r in reference_rejected):
                        unresolved+=(UnresolvedQuestion(question=prior.candidate_id+"修订未通过，保留此前已核对版本",missing_evidence=("valid_revision",)),)
                elif usable_modification(prior) and not usable_modification(revised):
                    candidates=[prior if c.candidate_id==prior.candidate_id else c for c in candidates]
                    unresolved+=(UnresolvedQuestion(question=f"{prior.candidate_id}本轮修订未通过，保留此前已核对版本；修订和工具检查见日志",
                        missing_evidence=("valid_revision",)),)
        if count_review:
            order_count_candidates(candidates, state.scaffold_assessment, payload)
        if scope["retained_candidate_ids"]:
            # A repair only compares unfinished parents. Its submission order
            # cannot promote that subset ahead of previously usable plans.
            candidates.sort(key=lambda c: c.candidate_id not in scope["retained_candidate_ids"])
        receipt = count_review_record(state, scope, self.client.records, count_review, generated_counts)
        if receipt:
            self.client.records[-1]["modification_count_review"] = receipt
            self.client.persist()
        if generated_counts:
            unresolved += (UnresolvedQuestion(question="程序按本母核已审核的模型组成归属补充候选："+
                "、".join(generated_counts)+"。不新增模型归属，等元素拆分、机理和位点仍待核验",
                missing_evidence=("independent_substituent_evidence",)),)
        if len(candidates)>5:
            prior_ids={c.candidate_id for c in state.modification_assessment.candidates} if state.modification_assessment else set()
            ordered=sorted(candidates,key=lambda c:(not usable_modification(c),c.candidate_id not in prior_ids))
            omitted=ordered[5:];candidates=ordered[:5]
            unresolved+=(UnresolvedQuestion(question="S4候选预算省略："+",".join(c.candidate_id for c in omitted)+"；非化学否决",
                missing_evidence=("modification_candidate_budget",)),)
        if issues:
            self.client.records[-1]["reference_issues"]=issues
            self.client.records[-1]["reference_repair_candidates"]=reference_repair_candidates
            self.client.persist()
            retained={c.candidate_id for c in candidates if usable_modification(c)}
            revised_invalid=[r for r in reference_rejected if r.candidate_id in retained]
            reference_rejected=[r for r in reference_rejected if r.candidate_id not in retained]
            unresolved+=tuple(UnresolvedQuestion(question=r.candidate_id+"的新提案引用待修复；保留此前已核对版本，非化学否决",
                missing_evidence=("valid_reference_revision",)) for r in revised_invalid)
        if proposal_issues:
            self.client.records[-1]["candidate_issues"]=proposal_issues;self.client.persist()
        if ignored:
            self.client.records[-1]["ignored_completed_modification_submissions"]=ignored;self.client.persist()
        passed=any(usable_modification(c) for c in candidates)
        ready_parents={c.scaffold_candidate_id for c in candidates if usable_modification(c)}
        blocking_issues=[i for i in issues if i.get("scaffold_candidate_id") not in ready_parents]
        blocking_proposals=[i for i in proposal_issues if i.get("scaffold_candidate_id") not in ready_parents]
        proposal_errors=not passed and any(t.status=="fail" and t.failure_scope=="proposal" for c in candidates for t in c.consistency_checks)
        annotation_errors=not passed and any(c.peak_audit and c.peak_audit.annotation_errors for c in candidates)
        missing_definition=any(t.check_id.endswith(":generic_core_definition") and t.status=="unknown"
                                             for c in candidates if c.scaffold_candidate_id not in ready_parents for t in c.consistency_checks)
        incomplete=any(c.peak_audit and (c.peak_audit.unexplained_strong_peak_ids or c.peak_audit.annotation_errors)
            for c in candidates if c.scaffold_candidate_id not in ready_parents)
        number=state.cycle_attempts(Stage.MODIFICATION)
        can_retry=number<1+state.policy.max_retries_per_stage
        context_requested=bool(set(choice.requested_rule_topics)-set(payload["context_manifest"].get("requested_topics",())))
        branches=[]
        catalog_gaps = {}
        for sc in scaffolds.values():
            plans=[c for c in candidates if c.scaffold_candidate_id==sc.candidate_id]
            ready=[c for c in plans if usable_modification(c)]
            status="excluded" if sc.candidate_id in vetoes else "ready" if ready else "pending" if plans else "not_proposed"
            if (status == "pending" and passed and can_retry and not context_requested
                    and not (choice.formula_proposals or blocking_issues or blocking_proposals)):
                gap = unrepairable_catalog_gap(sc, formulas[sc.formula_candidate_id].formula, plans)
                if gap:
                    reason = "已核对母核固定，登记修饰不能提供所需元素 " + ",".join(gap) + "。未登记假设保留待核验，不能组装"
                    catalog_gaps[sc.candidate_id] = reason
                    unresolved += (UnresolvedQuestion(question=sc.candidate_id + "：" + reason,
                        missing_evidence=("registered_modification_identity",)),)
            branches.append(CandidateBranch(target_id=sc.candidate_id,status=status if can_retry or status in ("ready","excluded") else "budget_exhausted",
                generated_candidate_ids=tuple(c.candidate_id for c in ready),
                missing_peak_ids=tuple(dict.fromkeys(p for c in plans if c.peak_audit for p in c.peak_audit.unexplained_strong_peak_ids)),
                reason=catalog_gaps.get(sc.candidate_id) or ("人工家族反证已登记" if status=="excluded" else
                    "可生成待验证结构；未解释强峰保留为风险" if ready and any(c.peak_audit and c.peak_audit.unexplained_strong_peak_ids for c in ready) else
                    "已有可用修饰方案" if ready else
                    "尚无候选，需补母核定义/组成选项" if status=="not_proposed" else
                    "本分支有候选但未通过检查；具体缺口见repair_task")))
        pending=any(b.status not in ("ready","excluded") and b.target_id not in catalog_gaps for b in branches)
        if not can_retry:
            pending_ids=[c.candidate_id for c in candidates if not usable_modification(c) and c.scaffold_candidate_id not in vetoes]
            if pending_ids:unresolved+=(UnresolvedQuestion(question="S4补分析预算耗尽，未通过方案："+",".join(pending_ids)+"；非化学否决",missing_evidence=("branch_repair_budget",)),)
        repair=modification_repair_needed(passed=passed,incomplete=incomplete,context_requested=context_requested,
            missing_definition=missing_definition,reference_errors=bool(blocking_issues),can_retry=can_retry,
            branch_errors=pending or bool(blocking_proposals))
        # Fallback only when S4 exhausted, no usable modification and the model
        # submitted no formula proposal. Same single review budget and same
        # seed admission; the S4 result is still recorded as incomplete.
        program_proposals=()
        from ..spectrum.formula_review import modification_formula_supplement_needed
        if modification_formula_supplement_needed(usable_modification=passed,can_retry=can_retry,
                review_count=state.formula_review_count,max_reviews=state.policy.max_formula_reviews,
                rules_present=bool(payload["rules"]),model_proposals=choice.formula_proposals):
            program_proposals,program_ev=self._formula_supplement_precheck(state,payload,card,strong_ids)
            added.append(program_ev)
        if context_requested and passed:
            unresolved+=(UnresolvedQuestion(question="已有方案通过；补充规则请求不阻断结构组装，尚未分析的规则与其他候选仍待补证",
                missing_evidence=choice.requested_rule_topics),)
        for c in candidates:
            if usable_modification(c) and c.peak_audit and c.peak_audit.unexplained_strong_peak_ids:
                unresolved+=(UnresolvedQuestion(question=c.candidate_id+"允许生成待验证结构，仍有未解释强峰："+
                    ",".join(c.peak_audit.unexplained_strong_peak_ids)+"；不表示全部峰或机制已验证",
                    missing_evidence=("complete_peak_explanation",)),)
        if blocking_issues:
            errors=(WorkflowError(error_type="ReferenceValidationError",message=json.dumps(blocking_issues,ensure_ascii=False),retryable=can_retry),)
        elif blocking_proposals and repair:
            errors=(WorkflowError(error_type="ModificationProposalError",message=json.dumps(blocking_proposals,ensure_ascii=False),retryable=True),)
        elif proposal_errors:
            errors=(WorkflowError(error_type="ModificationProposalError",message="母核/修饰提案不满足登记条件或元素平衡；按具体工具输出修正，不排除家族",retryable=True),)
        elif annotation_errors:
            errors=(WorkflowError(error_type="PeakAnnotationError",message="峰归属的引用、通道或规则适用性未通过审计；逐项修复annotation_errors，不据此声称元素平衡失败或排除家族",retryable=can_retry),)
        elif repair:
            gap_details=branch_gap_details(branches,candidates)
            errors=(WorkflowError(error_type="CoreDefinitionIncomplete" if missing_definition else "ModificationBranchIncomplete" if pending else "PeakAnalysisIncomplete",
                message="；".join(gap_details) or "按repair_task补齐当前未通过项；缺口不构成化学否决",retryable=True),)
        else:errors=()
        return NodeOutput(ModificationAssessment(attempt_id=state.current_attempt_id,status="failed" if proposal_errors or annotation_errors or repair else "partial",
            count_preferences=count_preferences(receipt),
            candidates=tuple(candidates),family_checks=family_checks,unresolved=unresolved,errors=errors,rejected=tuple(reference_rejected),
            formula_proposals=tuple(choice.formula_proposals)+tuple(program_proposals),
            experience_retrieval=self._experience(payload),requested_rule_topics=choice.requested_rule_topics,branches=tuple(branches)),tuple(added))

    def _validate_assembly_candidate(self, candidate_id, modification_id, smiles, core_args, target,
                                     source, construction_refs=(), stereo=(), analysis=None):
        result, ev = self.runner.call("validate_structure", smiles=smiles, target_formula=target, **core_args)
        features = (StructuralFeatures(**result["structure_features"], evidence_refs=(ev.evidence_id,))
                    if result.get("structure_features") else None)
        checks = (
            self._check(candidate_id, "core_substructure", result.get("core_match", "fail"),
                        f"RDKit核对已选{core_args['core_subtype']}的母核拓扑；位点和裂解机制仍待核验", ev, "structure"),
            self._check(candidate_id, "molecule_scope", result.get("molecule_scope", "fail"),
                        result.get("molecule_scope_reason", "结构未能解析，无法核对单一中性分子范围"), ev, "structure"),
        )
        if features and features.consistency_status in ("pass", "fail"):
            checks += (self._check(candidate_id, "modification_features", features.consistency_status,
                                   "；".join(features.reasons), ev, "structure"),)
        if result.get("stereo_removed"):
            stereo += ("未独立确定立体构型，已移除模型立体标注",)
        candidate = StructureCandidate(candidate_id=candidate_id, modification_candidate_id=modification_id,
            smiles=result["smiles"], generation_source=source, computed_formula=result["computed_formula"],
            smiles_validity="pass" if result["smiles_valid"] else "fail",
            formula_match=("pass" if result["formula_match"] else "fail") if result["computed_formula"] else "not_run",
            stereo_ambiguity=stereo, evidence_refs=construction_refs + (ev.evidence_id,),
            checks=checks, structure_features=features, analysis=analysis)
        return candidate, ev

    def assembly(self,state):
        if importlib.util.find_spec("rdkit") is None:
            return StructureCandidates(attempt_id=state.current_attempt_id,status="failed",errors=(WorkflowError(
                error_type="CapabilityUnavailable",message="RDKit未安装，不能验证结构合法性"),))
        scope=branch_scope(state)
        target_ids=set(scope["target_ids"])
        closed_ids=set(scope["completed_ids"])
        if (not target_ids or not scope["remaining_candidate_slots"]) and state.structure_candidates:
            saved=tuple(c for c in state.structure_candidates.candidates if c.candidate_id in scope["retained_candidate_ids"])
            return StructureCandidates(attempt_id=state.current_attempt_id,status="partial",candidates=saved,
                unresolved=state.structure_candidates.unresolved,
                branches=tuple(CandidateBranch(target_id=m.candidate_id,target_kind="modification",
                    status="ready" if m.candidate_id in closed_ids else "budget_exhausted",
                    generated_candidate_ids=tuple(c.candidate_id for c in saved if c.modification_candidate_id==m.candidate_id),
                    reason="继承已通过候选，无需重复生成" if m.candidate_id in closed_ids else "总结构候选容量已满，未继续生成；非化学排除")
                    for m in state.modification_assessment.candidates if usable_modification(m)))
        if not target_ids:
            return StructureCandidates(attempt_id=state.current_attempt_id,status="failed",errors=(WorkflowError(
                error_type="NoAssemblyTargets",message="没有可进入结构组装的修饰分支，未请求模型"),))
        mods = {c.candidate_id: c for c in state.modification_assessment.candidates if usable_modification(c)}
        scaffolds = {c.candidate_id: c for c in state.scaffold_assessment.candidates}
        formulas = {f.candidate_id: f.formula for f in state.facts_result.fact_card.formula_candidates}
        payload,rules=self._payload(state,Stage.ASSEMBLY)
        construction_evidence=[]
        plans, inputs, targets = {}, {}, {}
        for mid in scope["target_ids"]:
            mod = mods[mid]
            sc = scaffolds[mod.scaffold_candidate_id]
            inputs[mid] = dict(core_subtype=sc.subtype,
                core_smiles=mod.core_smiles or sc.core_smiles, core_formula=mod.core_formula or sc.core_formula,
                modifications=[m.model_dump(mode="json") for m in mod.modifications])
            targets[mid] = formulas[sc.formula_candidate_id]
            plan, ev = self.runner.call("structure_assembly_plan", **inputs[mid])
            construction_evidence.append(ev)
            plans[mid] = dict(**plan, modification_candidate_id=mid, evidence_refs=[ev.evidence_id])
        payload=scoped_payload(payload,state,scope,list(plans.values()))
        for target in payload["modifications"]:
            audit = mods[target["candidate_id"]].peak_audit
            if audit and (peaks := [r.peak_id for r in audit.rows if r.program_composition_assignment]):
                target["program_composition"] = dict(peak_ids=peaks,
                    scope="仅有程序独立核验的组成信息，不计入模型归属覆盖率，不支持位点或母核判定。")
        payload["allowed_evidence_ids"] += [e.evidence_id for e in construction_evidence]
        choice,schema_issues=self._candidate_choice(state,Stage.ASSEMBLY,payload,StructureChoice,StructureProposal)
        candidates = [c for c in state.structure_candidates.candidates
                      if c.candidate_id in scope["retained_candidate_ids"]] if state.structure_candidates else []
        added = list(rules) + construction_evidence
        rejected=[];issues=[r for r in schema_issues if r.get("modification_candidate_id") not in scope["completed_ids"]];seen_ids=set()
        ignored=[dict(r,reason="已完成分支的重交不进入本次修复") for r in schema_issues if r.get("modification_candidate_id") in scope["completed_ids"]]
        failed={(r["modification_candidate_id"],r["identity"]):r
                for r in failed_structure_history(state,self.runner.records,payload["allowed_evidence_ids"])}
        submitted=set()
        tool_refs = {ev.evidence_id for ev in state.evidence_registry if ev.kind == "tool"}
        allowed_rules={e.evidence_id for e in state.facts_result.fact_card.evidence+state.evidence_registry+rules if e.kind=="rule"}
        def reject(c,reason,**details):
            issues.append(dict(candidate_id=c.candidate_id,modification_candidate_id=c.modification_candidate_id,
                smiles=c.smiles,reason=reason,**details))
            rejected.append(RejectedCandidate(candidate_id=c.candidate_id,reason="结构提案待修复，非母核否决："+reason))
        for c in choice.candidates:
            if c.modification_candidate_id in closed_ids:
                ignored.append(dict(candidate_id=c.candidate_id,modification_candidate_id=c.modification_candidate_id,
                    reason="已完成分支由程序继承，本次重交忽略"));continue
            if c.candidate_id in scope["retained_candidate_ids"]:
                reject(c,"候选ID已被保留结构使用；未完成分支须使用独立ID");continue
            if c.candidate_id in seen_ids:
                reject(c,"候选ID重复；使用唯一ID");continue
            seen_ids.add(c.candidate_id)
            if c.modification_candidate_id not in mods:
                reject(c,"结构引用了不存在的修饰候选；仅可选："+",".join(mods));continue
            if c.modification_candidate_id not in target_ids:
                reject(c,"不属于本次未完成修饰分支；仅可选："+",".join(scope["target_ids"]));continue
            invalid=reference_issues(c.model_dump(mode="json"),payload["allowed_evidence_ids"],allowed_rules)
            if invalid:
                reject(c,json.dumps(invalid,ensure_ascii=False));continue
            if c.analysis and (c.analysis.target_id!=c.candidate_id or c.analysis.target_kind!="structure"):
                reject(c,"analysis须对应当前结构候选自身ID与类型");continue
            mid = c.modification_candidate_id
            construction_refs=()
            if c.site_edits:
                if c.smiles or not c.assembly_plan_id:
                    reject(c,"位点编辑须提供assembly_plan_id且不同时填写完整smiles");continue
                built, construction_ev=self.runner.call("assemble_structure", **inputs[mid], plan_id=c.assembly_plan_id,
                    site_edits=[e.model_dump(mode="json") for e in c.site_edits])
                added.append(construction_ev)
                if built["status"]!="assembled":
                    reject(c,built["reason"],evidence_refs=(construction_ev.evidence_id,));continue
                c=c.model_copy(update={"smiles":built["smiles"]})
                construction_refs=(*plans[mid]["evidence_refs"], construction_ev.evidence_id)
            elif not c.smiles or c.assembly_plan_id:
                reject(c,"须选择位点编辑或单独填写完整SMILES");continue
            raw_key=(c.modification_candidate_id,"raw:"+c.smiles.strip())
            identity=raw_key[1] if raw_key in failed else structure_identity(c.smiles)
            proposal_key=(c.modification_candidate_id,identity)
            if proposal_key in failed:
                prior=failed[proposal_key]
                reject(c,"同一修饰方案下该结构已失败；改候选ID或SMILES写法不能作为修复。按assembly_repair_task修复具体错误；此前证据："+",".join(prior["evidence_refs"]),
                    issue_type="repeated_failed_structure",previous_candidate_id=prior["candidate_id"],evidence_refs=prior["evidence_refs"])
                continue
            if proposal_key in submitted:continue  # One check per structure/parent in this response.
            submitted.add(proposal_key)
            source = "model-site-selection+RDKit-assembly" if construction_refs else "schema-constrained-model+RDKit"
            candidate, ev = self._validate_assembly_candidate(c.candidate_id, mid, c.smiles, inputs[mid], targets[mid],
                source, construction_refs, c.stereo_ambiguity, c.analysis)
            candidates.append(candidate.model_copy(update={"assembly_role": "model"}))
            added.append(ev)
        unresolved = choice.unresolved
        number = state.cycle_attempts(Stage.ASSEMBLY)
        attempts_exhausted = number >= 1 + state.policy.max_retries_per_stage
        program_source = PROGRAM_SOURCE
        attempted = {c.modification_candidate_id for c in choice.candidates}
        attempted.update(r["modification_candidate_id"] for r in schema_issues
                         if isinstance(r.get("modification_candidate_id"), str))
        branch_valid = {mid: [] for mid in mods}
        for candidate in candidates:
            if usable_structure(candidate):
                branch_valid[candidate.modification_candidate_id].append(candidate)
        verified_sites = {mid: verified_site_edits(mods[mid], plan, tool_refs) for mid, plan in plans.items()}
        count_review = next((r.get("modification_count_review", {}).get("branches", {})
                             for r in reversed(self.client.records) if r.get("stage") == "S4"
                             and r.get("attempt_id") == state.modification_assessment.attempt_id
                             and r.get("status") == "returned"), {})
        ring_audit, kg_sampling, site_reviews, sampling = {}, {}, {}, {}
        kg = None
        accepted_graphs = {structure_identity(c.smiles).removeprefix("mol:")
                           for branch in branch_valid.values() for c in branch}

        def add_program_variant(mid, role):
            nonlocal kg
            plan = plans[mid]
            fixed, site_refs = verified_sites[mid]
            existing = [c.smiles for c in branch_valid[mid]]
            existing.extend(row["smiles"] for (parent, _), row in failed.items()
                            if parent == mid and row["identity"].startswith("mol:"))
            sid = mods[mid].scaffold_candidate_id
            parent = scaffolds[sid]
            if kg is None:
                kg = sampling_index(state.scaffold_assessment, state.facts_result.fact_card,
                                    {scaffolds[mods[m].scaffold_candidate_id].formula_candidate_id for m in plans})
            if mid not in sampling:
                strong = {r.peak_id for r in mods[mid].peak_audit.rows
                          if r.is_strong and r.status != "precursor"} if mods[mid].peak_audit else set()
                sampling[mid] = plan_sampling(kg.get(parent.formula_candidate_id), parent, plan,
                    state.facts_result.fact_card.spectrum, strong, count_review.get(sid, {}).get("ring_trials", ()))
            signals, trials, hints, audit = sampling[mid]
            if audit:
                site_reviews[mid] = audit
            preview = {}
            options = program_site_options(plan, inputs[mid]["core_smiles"], existing_smiles=existing,
                                           fixed_edits=fixed, ring_trials=trials, kg_signals=signals, site_hints=hints,
                                           excluded_graphs=accepted_graphs if branch_valid[mid] else (),
                                           target_formula=targets[mid], kg_audit=preview)
            for edits in options:
                built, build_ev = self.runner.call("assemble_structure", **inputs[mid], plan_id=plan["plan_id"],
                                                   site_edits=edits, program_selected=True)
                added.append(build_ev)
                if built["status"] != "assembled":
                    continue
                key = mid, structure_identity(built["smiles"])
                if key in submitted or key in failed:
                    continue
                # A primary is required on each branch. A spare slot should
                # cover a new graph, even across equivalent parent branches.
                if branch_valid[mid] and key[1].removeprefix("mol:") in accepted_graphs:
                    continue
                submitted.add(key)
                cid = mid + "-program"
                while cid in seen_ids or cid in scope["retained_candidate_ids"]:
                    cid += "-p"
                seen_ids.add(cid)
                refs = (*plan["evidence_refs"], build_ev.evidence_id, *site_refs)
                matches = matched_ring_trials(plan, edits, trials)
                if matches:
                    ring_audit[cid] = dict(scaffold_candidate_id=sid, modification_candidate_id=mid,
                                           compatible_channels=matches, use="sampling_only")
                method = "按条件性A环计数及拓扑多样性取样，环侧来源待核验" if matches else "按拓扑多样性选取"
                if preview and edits == options[0]:
                    kg_sampling[cid] = dict(preview, formula_candidate_id=parent.formula_candidate_id,
                                            modification_candidate_id=mid)
                    method += "，参考KG条件位点" if preview.get("site_hints") else "，优先覆盖尚未解释的KG核验强峰"
                candidate, ev = self._validate_assembly_candidate(cid, mid, built["smiles"], inputs[mid], targets[mid],
                    program_source, refs, (f"程序在有限芳香碳位点组装；异构体{method}，未独立验证完整定位和立体构型",))
                added.append(ev)
                candidates.append(candidate.model_copy(update={"assembly_role": role}))
                if usable_structure(candidate):
                    accepted_graphs.add(key[1].removeprefix("mol:"))
                    branch_valid[mid].append(candidate)
                    return 1
            return 0

        for mid in plans:
            if program_fallback_needed(branch_valid[mid], mid not in attempted or attempts_exhausted):
                add_program_variant(mid, "coverage")

        provisional, _ = retain_structures(candidates, scope)
        unfilled = sum(not branch for branch in branch_valid.values())
        extra_slots = MAX_STRUCTURE_CANDIDATES - unfilled - sum(usable_structure(c) for c in provisional)
        # Preserve spare capacity for unfinished branches and for model proposals.
        # Only add one diverse alternative per single structured site proposal
        # or program representative, and never reopen a completed branch on retry.
        for mid in plans:
            if extra_slots <= 0:
                break
            branch = branch_valid[mid]
            if len(branch) == 1 and (branch[0].generation_source in (program_source, "model-site-selection+RDKit-assembly")
                                    or verified_sites[mid][0]):
                extra_slots -= add_program_variant(mid, "exploratory")

        if ring_audit or kg_sampling or site_reviews:
            if site_reviews:
                self.client.records[-1]["assembly_kg_site_review"] = site_reviews
            if ring_audit:
                self.client.records[-1]["assembly_ring_trials"] = ring_audit
            if kg_sampling:
                self.client.records[-1]["assembly_kg_sampling"] = kg_sampling
            self.client.persist()
        candidates, omitted = retain_structures(candidates, scope)
        if omitted:
            unresolved += (UnresolvedQuestion(question="结构候选预算省略："+",".join(c.candidate_id for c in omitted)+"；非化学否决",
                                              missing_evidence=("structure_candidate_budget",)),)
        if any(c.generation_source == program_source and usable_structure(c) for c in candidates):
            unresolved += (UnresolvedQuestion(question="程序位点候选只覆盖有限芳香取代路线；保留异构体和未验证位点，完整结构仍待谱图或标准品区分",
                                              missing_evidence=("position_evidence", "chemical_validation")),)
        can_retry = not attempts_exhausted and sum(usable_structure(c) for c in candidates) < MAX_STRUCTURE_CANDIDATES
        branches=[]
        for mod in mods.values():
            model_valid=[c.candidate_id for c in candidates if c.modification_candidate_id==mod.candidate_id
                         and usable_structure(c) and c.generation_source!=program_source]
            program_valid=[c.candidate_id for c in candidates if c.modification_candidate_id==mod.candidate_id
                           and usable_structure(c) and c.generation_source==program_source]
            plan = plans.get(mod.candidate_id, {})
            status,reason=structure_branch_state(model_valid,program_valid,can_retry,plan.get("program_assembly_available"))
            branches.append(CandidateBranch(target_id=mod.candidate_id,target_kind="modification",status=status,
                generated_candidate_ids=tuple(model_valid+program_valid),reason=reason,
                evidence_refs=tuple(plan.get("evidence_refs", ()))))
        pending_ids=[b.target_id for b in branches if b.status!="ready"]
        repair=can_retry and bool(pending_ids)
        if ignored:
            self.client.records[-1]["ignored_completed_branch_submissions"]=ignored;self.client.persist()
        if issues:
            self.client.records[-1]["candidate_issues"]=issues;self.client.persist()
        invalid_ids=[c.candidate_id for c in candidates if not usable_structure(c)]
        errors=(WorkflowError(error_type="StructureProposalRepair",message="仅补齐未完成分支："+",".join(pending_ids)+"；保留已通过版本。未通过结构："+
            ",".join(invalid_ids)+"；提案问题："+json.dumps(issues,ensure_ascii=False),retryable=True),) if repair else ()
        retained={c.candidate_id for c in candidates}
        return NodeOutput(StructureCandidates(attempt_id=state.current_attempt_id,status="failed" if repair else "partial",candidates=tuple(candidates),
            unresolved=unresolved,rejected=tuple(r for r in rejected if r.candidate_id not in retained),errors=errors,branches=tuple(branches),
            experience_retrieval=self._experience(payload)),tuple(added))

    def _checked_synthesis(self,synthesis,payload,*,score_inputs=None):
        synthesis,repairs=normalize_program_references(synthesis,payload)
        if repairs:
            self.client.records[-1]["program_reference_repairs"]=repairs
            self.client.persist()
        try:
            validation_payload = payload if score_inputs is None else {**payload, "candidate_score_inputs": score_inputs}
            validate_synthesis(synthesis, validation_payload)
            if score_inputs:
                comparison = payload.get("structure_comparison", {})
                top_ids = comparison.get("evidence_top_candidate_ids", comparison.get("top_candidate_ids", ()))
                check_position_conclusions(synthesis, top_candidate_ids=top_ids)
        except ValueError as exc:
            raise RetryableNodeError(str(exc)) from exc
        return synthesis

    def report(self,state):
        structures=state.structure_candidates.candidates if state.structure_candidates else ()
        selected=tuple(c.candidate_id for c in structures if usable_structure(c))
        checks=tuple(CheckResult(check_id=c.candidate_id+":predicted-spectrum",target_id=c.candidate_id,status="unavailable",
                    reason="预测谱验证服务未接入；不能视为结构确证") for c in structures)
        selected=selected if not state.termination_reason else ()
        decision="candidate_set" if selected else "abstain"
        baseline=dict(attempt_id=state.current_attempt_id,status="partial",checks=checks,
            decision=decision,selected_structure_ids=selected,
            partial_findings=("峰归属和丢失路径仍属假设；结构合法且公式一致不等于结构确证；置信度未校准",),
            exit_reason=state.termination_reason or "候选完成已登记程序检查，其他验证见缺失项")
        score_inputs = score_candidates(state, selected_ids=selected, assessments=()) if selected else []
        comparison = structure_comparison(score_inputs)
        if len(comparison["evidence_top_candidate_ids"]) > 1:
            baseline["partial_findings"] += ("多个结构的现有证据分并列最高；保留全部候选，位点和具体异构体仍待验证。",)
        card=state.facts_result.fact_card if state.facts_result else None
        if card is None or not any(r.get("status")=="returned" for r in self.client.records):
            return ValidationReport(**baseline,synthesis_status="unavailable")
        if decision == "abstain":
            input_ev=Evidence(evidence_id="input-"+state.input_hash[:16],kind="input",reference="input_hash:"+state.input_hash,
                description="用户声明的单谱输入及未确认条件")
            payload=abstention_packet(state,input_ev)
            synthesis=self.client.request(Stage.REPORT,ABSTENTION_SUMMARY,payload,ReportSynthesis)
            synthesis=self._checked_synthesis(synthesis,payload)
            return NodeOutput(ValidationReport(**baseline,synthesis=synthesis,synthesis_status="completed"),(input_ev,))
        used_mods={c.modification_candidate_id for c in structures if c.candidate_id in selected}
        mods=[c for c in state.modification_assessment.candidates if not selected or c.candidate_id in used_mods] if state.modification_assessment else []
        used_scaffolds={c.scaffold_candidate_id for c in mods}
        terms=[c.subtype for c in state.scaffold_assessment.candidates if c.subtype and (not used_scaffolds or c.candidate_id in used_scaffolds)] if state.scaffold_assessment else []
        terms += [m.name for c in mods for m in c.modifications]
        caps=[]
        if card.spectrum.instrument:
            if "dart" in card.spectrum.instrument.lower():caps.append("dart_instrument")
            if "maldi" in card.spectrum.instrument.lower():caps.append("maldi_instrument")
        retrieved=self.rules.retrieve(Stage.REPORT,terms,card.spectrum.declared_adduct,caps)
        previous_rules=inherited_rule_excerpts(self.client.records,state.evidence_registry,terms=terms,adduct=card.spectrum.declared_adduct,capabilities=caps)
        current_ids={e.evidence_id for e,_ in retrieved}
        inherited=[(e,text) for e,text in previous_rules if e.evidence_id not in current_ids]
        self.rules.last_selection["inherited_rule_budget"]=4
        self.rules.last_selection["inherited_rules"]=[dict(evidence_id=e.evidence_id,source=e.reference,characters=len(text)) for e,text in inherited]
        retrieved += inherited
        for e,_ in retrieved:self._context_evidence[e.evidence_id]=(e,state.current_attempt_id)
        known={e.evidence_id for e in card.evidence+state.evidence_registry}
        added=tuple(e for e,_ in retrieved if e.evidence_id not in known)
        input_ev=Evidence(evidence_id="input-"+state.input_hash[:16],kind="input",reference="input_hash:"+state.input_hash,
            description="用户声明的单谱输入及未确认条件")
        payload=report_packet(state,decision,selected,checks,retrieved,self.rules.last_selection,input_ev,
                              score_inputs=score_inputs)
        payload["structure_comparison"] = comparison
        payload["reference_namespaces"]=dict(evidence_refs="只引用allowed_evidence_ids中的call-/rule-/input-编号",
            program_fact_assertions=[f["fact_id"] for f in payload["program_facts"]],
            instruction="program_fact:编号只能用于program_fact_assertions的fact_id，不能填到evidence_refs")
        if state.attempt_history and state.attempt_history[-1].stage_id==Stage.REPORT:
            payload["previous_attempt"]=[e.model_dump(mode="json") for e in state.attempt_history[-1].errors]
        synthesis=self.client.request(Stage.REPORT,STAGE_INSTRUCTIONS[Stage.REPORT],payload,ReportSynthesis)
        synthesis=self._checked_synthesis(synthesis,payload,score_inputs=score_inputs)
        return NodeOutput(ValidationReport(**baseline,synthesis=synthesis,synthesis_status="completed",
            rule_refs=tuple(r["evidence_id"] for r in payload["rules"])),added+(input_ev,))

    def mapping(self):
        return dict(zip(Stage,(self.facts,self.formula,self.retrieval,self.scaffold,self.modification,self.assembly,self.report)))
