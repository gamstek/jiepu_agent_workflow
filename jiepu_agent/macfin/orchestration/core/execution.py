"""One validated stage attempt; scheduling and persistence belong to LangGraph."""
import json
from datetime import datetime, timezone

from pydantic import ValidationError

from .audit_log import AuditError
from .node_types import NodeOutput, RetryableNodeError, WorkflowInterrupted
from .routing import RESULT_FIELDS, route_after, usable_structure,usable_modification
from .schemas import (
    Contract, Evidence, FactsResult, FormulaAssessment, ModificationAssessment,
    ScaffoldAssessment, Stage, StructureCandidates, ValidationReport, WorkflowError, CheckResult, RetrievalResult, FormulaReviewTrigger,
)
from .state import AttemptRecord, StageRuntime, WorkflowEvent

RESULT_MODELS = {Stage.FACTS: FactsResult, Stage.FORMULA: FormulaAssessment,
                 Stage.RETRIEVAL: RetrievalResult,
                 Stage.SCAFFOLD: ScaffoldAssessment, Stage.MODIFICATION: ModificationAssessment,
                 Stage.ASSEMBLY: StructureCandidates, Stage.REPORT: ValidationReport}


def now():
    return datetime.now(timezone.utc)


def runtime(state, stage, status, attempts=None):
    return tuple(StageRuntime(stage_id=r.stage_id,
        status=status if r.stage_id == stage else r.status,
        attempts=(r.attempts if attempts is None else attempts) if r.stage_id == stage else r.attempts)
        for r in state.stages)


class StageExecutor:
    def __init__(self, nodes, *, on_state=None, cancelled=None,evidence_provider=None):
        self.nodes = {Stage(stage): node for stage, node in nodes.items()}
        self.on_state = on_state
        self.cancelled = cancelled or (lambda: False)
        self.evidence_provider=evidence_provider

    @staticmethod
    def fresh_evidence(state,evidence):
        known={e.evidence_id:e for e in state.evidence_registry}
        if state.facts_result:known.update({e.evidence_id:e for e in state.facts_result.fact_card.evidence})
        fresh=[]
        for e in evidence:
            if e.evidence_id in known:
                if e!=known[e.evidence_id]:raise ValueError("证据编号冲突："+e.evidence_id)
            else:fresh.append(e);known[e.evidence_id]=e
        return tuple(fresh)

    def publish_trusted_evidence(self,state,*,include_current):
        if self.evidence_provider is None:return state,()
        fresh=self.fresh_evidence(state,self.evidence_provider(state,include_current=include_current))
        return (state.validated_update(evidence_registry=state.evidence_registry+fresh) if fresh else state),fresh

    def check_cancelled(self):
        if self.cancelled():
            raise WorkflowInterrupted("用户中止 workflow")

    def event(self, state, kind, reason, *, state_updates=None, **fields):
        updates = state_updates or {}
        event = WorkflowEvent(sequence=len(state.events)+1, timestamp=now(), kind=kind,
            stage_id=updates.get("current_stage", state.current_stage),
            attempt_id=updates.get("current_attempt_id", state.current_attempt_id), reason=reason, **fields)
        state = state.validated_update(**updates, events=state.events+(event,))
        if self.on_state:
            self.on_state(state)
        return state

    def attempt(self, state):
        """Exactly one attempt; no internal retry/scheduling loop."""
        self.check_cancelled()
        stage = state.current_stage
        number = next(r.attempts for r in state.stages if r.stage_id == stage)+1
        if state.cycle_attempts(stage) >= 1+state.policy.max_retries_per_stage:
            return state, False, False
        attempt_id = f"{state.run_id}:{stage.value}:{number}"
        state = self.event(state, "stage_started", f"attempt {number}", state_updates={
            "run_status": "running", "current_attempt_id": attempt_id,
            "stages": runtime(state, stage, "running", number),
        })
        # On resume, publish prior attempts only. Adding post-model results from
        # this same interrupted attempt would change its replay request hash.
        state,_=self.publish_trusted_evidence(state,include_current=False)
        started = now()
        inputs = tuple(getattr(state, f).attempt_id for f in RESULT_FIELDS.values() if getattr(state, f) is not None)
        result, added, errors = None, (), ()
        raw_output_json, retryable, outcome = None, False, "failed"
        node_returned=False
        try:
            node = self.nodes.get(stage)
            if node is None:
                raise RuntimeError(f"node unavailable: {stage.value}")
            output = node(state)
            node_returned=True
            self.check_cancelled()
        except (WorkflowInterrupted, AuditError):
            raise
        except RetryableNodeError as exc:
            retryable = True
            errors = (WorkflowError(error_type=type(exc).__name__, message=str(exc) or type(exc).__name__, retryable=True),)
        except Exception as exc:
            errors = (WorkflowError(error_type=type(exc).__name__, message=str(exc) or type(exc).__name__),)
        # Tool execution and rule reads are independent facts. A malformed
        # model proposal must not roll back these trusted program-side records.
        state,trusted_added=self.publish_trusted_evidence(state,include_current=True)
        if node_returned:
            try:
                envelope = output if isinstance(output, NodeOutput) else NodeOutput(output)
                raw = envelope.result.model_dump() if isinstance(envelope.result, Contract) else envelope.result
                raw_output_json = json.dumps(dict(result=raw, evidence=[e.model_dump() if isinstance(e,Evidence) else e
                    for e in envelope.evidence]), ensure_ascii=False, default=str)
                result = RESULT_MODELS[stage].model_validate(raw)
                if result.attempt_id != attempt_id:
                    raise ValueError("node output has wrong attempt_id")
                added = self.fresh_evidence(state,tuple(Evidence.model_validate(e.model_dump() if isinstance(e,Evidence) else e) for e in envelope.evidence))
                if stage == Stage.REPORT and state.termination_reason and result.decision != "abstain":
                    raise ValueError("early exit report must abstain and preserve partial findings")
                changes = {RESULT_FIELDS[stage]: result, "evidence_registry": state.evidence_registry+added}
                review_state = state
                if envelope.reviewed_formula_proposals is not None:
                    if stage != Stage.FORMULA or state.formula_review_trigger is None or state.formula_review_count != 1:
                        raise ValueError("fixed formula proposals require a triggered S2 review")
                    review_state = state.validated_update(formula_review_request=envelope.reviewed_formula_proposals)
                if envelope.supplemental_facts is not None:
                    if stage != Stage.FORMULA: raise ValueError("only S2 may append reviewed formula calculations")
                    owned = {e.evidence_id for e in envelope.supplemental_facts.fact_card.evidence}
                    changes["evidence_registry"] = tuple(e for e in changes["evidence_registry"] if e.evidence_id not in owned)
                    tentative = review_state.attach_formula_supplement(envelope.supplemental_facts, **changes)
                else:
                    tentative = review_state.validated_update(**changes)
                outcome, errors = result.status, result.errors
                if outcome == "failed":
                    retryable = bool(errors) and all(e.retryable for e in errors)
                    if stage in (Stage.MODIFICATION,Stage.ASSEMBLY) and any(
                            (usable_modification if stage==Stage.MODIFICATION else usable_structure)(c) for c in result.candidates):
                        snapshot=type(result).model_validate({**result.model_dump(),"status":"partial","errors":(),
                            "candidates":result.candidates})
                        state=state.validated_update(**{RESULT_FIELDS[stage]:snapshot},evidence_registry=state.evidence_registry+added)
                        trusted_added+=added
                        added=()
                elif stage == Stage.ASSEMBLY and not any(usable_structure(c) for c in result.candidates):
                    outcome, retryable = "invalid_output", True
                    errors = (WorkflowError(error_type="AssemblyValidationError", message="no valid SMILES/formula/core-matched structure", retryable=True),)
                else:
                    state = tentative
            except (ValidationError,ValueError,TypeError) as exc:
                outcome, retryable = "invalid_output", True
                errors = (WorkflowError(error_type="OutputValidationError",message=str(exc),retryable=True),)
                result, added = None, ()
        success = outcome in ("completed","partial")
        record = AttemptRecord(stage_id=stage,attempt_id=attempt_id,attempt_number=number,formula_review_round=state.formula_review_count,
            started_at=started,finished_at=now(),input_attempt_ids=inputs,outcome=outcome,
            result=result,added_evidence=trusted_added+added,errors=errors,
            raw_output_json=raw_output_json if outcome == "invalid_output" else None)
        if not success and added:
            known = {e.evidence_id for e in state.evidence_registry}
            if state.facts_result and state.facts_result.fact_card:
                known |= {e.evidence_id for e in state.facts_result.fact_card.evidence}
            state = state.validated_update(evidence_registry=state.evidence_registry+tuple(e for e in added if e.evidence_id not in known))
        state = self.event(state, "stage_finished", outcome, state_updates={
            "attempt_history": state.attempt_history + (record,),
            "stages": runtime(state, stage, outcome if success else "failed"),
        })
        return state, success, retryable

    def fallback(self,state,reason):
        findings=[]
        if state.formula_assessment:
            findings.append("retained formula IDs: "+", ".join(state.formula_assessment.active_formula_ids))
        if state.scaffold_assessment:
            findings.append("scaffold IDs: "+", ".join(c.candidate_id for c in state.scaffold_assessment.candidates))
        selected=tuple(c.candidate_id for c in state.structure_candidates.candidates if usable_structure(c)) if state.structure_candidates and not state.termination_reason else ()
        result=ValidationReport(attempt_id=f"{state.run_id}:S6:fallback",status="partial",
            decision="candidate_set" if selected else "abstain",selected_structure_ids=selected,synthesis_status="unavailable",
            checks=tuple(CheckResult(check_id=cid+":predicted-spectrum",target_id=cid,status="unavailable",
                reason="预测谱验证服务未接入；综合分析失败不改变此前结构检查结果") for cid in selected),
            exit_reason="综合分析不可用；保留程序已核验的候选和状态。"+reason,partial_findings=tuple(findings),errors=state.attempt_history[-1].errors if state.attempt_history else ())
        state=state.validated_update(validation_report=result,stages=runtime(state,Stage.REPORT,"partial"))
        return self.event(state,"report_fallback",reason)

    def transition(self,state,success,retryable):
        """Return checked state + destination; conditional graph edges execute it."""
        from ..spectrum.formula_review import review_proposals, program_review_trigger
        latest = state.attempt_history[-1].result if state.attempt_history else None
        proposals = review_proposals(state, latest)
        trigger = program_review_trigger(state, latest)
        if proposals or trigger:
            if trigger is None:
                trigger=FormulaReviewTrigger(source_stage=state.current_stage,source_attempt_id=state.current_attempt_id,
                    reason_codes=("evidenced_upstream_formula_proposals",),
                    active_formula_ids=state.formula_assessment.active_formula_ids,
                    evidence_refs=tuple(sorted({ref for p in proposals for ref in p.evidence_refs})))
            affected = (Stage.FORMULA, Stage.RETRIEVAL, Stage.SCAFFOLD, Stage.MODIFICATION, Stage.ASSEMBLY, Stage.REPORT)
            superseded = tuple(getattr(state, RESULT_FIELDS[s]).attempt_id for s in affected if getattr(state, RESULT_FIELDS[s]) is not None)
            reason = "程序触发分子式复核："+"、".join(trigger.reason_codes) if trigger else "模型提交有依据的额外分子式，进入复核"
            state = self.event(state, "backtrack", reason+"；保留原始质量与质量冲突，不否决母核家族",
                               superseded_attempt_ids=superseded)
            state = state.validated_update(**{RESULT_FIELDS[s]: None for s in affected},
                stages=tuple(StageRuntime(stage_id=r.stage_id, status="not_run" if r.stage_id in affected else r.status, attempts=r.attempts) for r in state.stages),
                formula_review_count=state.formula_review_count+1, formula_review_request=proposals,
                formula_review_attempt_offsets=state.stages,
                formula_review_trigger=trigger,
                excluded_family_ids=(), allowed_backtrack_family_ids=(),
                current_stage=Stage.FORMULA, current_attempt_id=None, termination_reason=None)
            return state, Stage.FORMULA.value
        if not success:
            attempts=state.cycle_attempts(state.current_stage)
            reportable = bool(not state.termination_reason and state.structure_candidates and
                              any(usable_structure(c) for c in state.structure_candidates.candidates))
            allow_retry = state.current_stage != Stage.REPORT or reportable
            if retryable and allow_retry and attempts < 1+state.policy.max_retries_per_stage:
                errors=state.attempt_history[-1].errors
                return self.event(state,"retry",errors[0].message if errors else "retryable failure"),state.current_stage.value
            saved=getattr(state,RESULT_FIELDS[state.current_stage])
            if (state.current_stage in (Stage.MODIFICATION,Stage.ASSEMBLY) and saved and saved.status!="failed"
                    and any((usable_modification if state.current_stage==Stage.MODIFICATION else usable_structure)(c) for c in saved.candidates)):
                state=state.validated_update(stages=runtime(state,state.current_stage,"partial"))
                state=self.event(state,"route",state.current_stage.value+"补充尝试失败；恢复此前已通过检查的候选，不将重试错误当化学否决")
                return self.transition(state,True,False)
            reason=f"{state.current_stage.value}: node failed or attempt budget exhausted"
            if state.current_stage==Stage.REPORT:
                state=self.fallback(state,state.termination_reason or reason)
                return self.finish(state),"__end__"
            state = self.event(state, "route", reason, state_updates={
                "termination_reason": reason, "current_stage": Stage.REPORT, "current_attempt_id": None,
            })
            return state, Stage.REPORT.value
        decision=route_after(state)
        if decision.next_stage is None:
            return self.finish(state),"__end__"
        if decision.backtrack:
            affected=(Stage.SCAFFOLD,Stage.MODIFICATION,Stage.ASSEMBLY,Stage.REPORT)
            superseded=tuple(getattr(state,RESULT_FIELDS[s]).attempt_id for s in affected if getattr(state,RESULT_FIELDS[s]) is not None)
            state=self.event(state,"backtrack",decision.reason,superseded_attempt_ids=superseded)
            state=state.validated_update(**{RESULT_FIELDS[s]:None for s in affected},
                stages=tuple(StageRuntime(stage_id=r.stage_id,status="not_run" if r.stage_id in affected else r.status,attempts=r.attempts) for r in state.stages),
                backtrack_count=state.backtrack_count+1,
                excluded_family_ids=tuple(sorted(set(state.excluded_family_ids)|set(decision.excluded_families))),
                allowed_backtrack_family_ids=decision.alternative_families,current_stage=Stage.SCAFFOLD,current_attempt_id=None)
            return state,Stage.SCAFFOLD.value
        if decision.retain_ids:
            field=RESULT_FIELDS[state.current_stage]
            result=getattr(state,field)
            result=type(result).model_validate({**result.model_dump(),
                "candidates":tuple(c for c in result.candidates if c.candidate_id in decision.retain_ids),
                **({"peak_audits":tuple(a for a in result.peak_audits if a.target_id in decision.retain_ids)} if isinstance(result,ScaffoldAssessment) else {})})
            state=state.validated_update(**{field:result})
        state=self.event(state,"route",decision.reason,retained_candidate_ids=decision.retain_ids)
        state=state.validated_update(current_stage=decision.next_stage,current_attempt_id=None,
                                    termination_reason=decision.reason if decision.early_exit else None)
        return state,decision.next_stage.value

    def finish(self,state):
        return self.event(state, "finished", "workflow finished",
                          state_updates={"run_status": "finished", "current_attempt_id": None})
