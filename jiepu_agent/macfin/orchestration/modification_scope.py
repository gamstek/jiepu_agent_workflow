"""S4 repairs only missing scaffold branches; ready modifications are inherited."""
from .routing import usable_modification
from .shared_context import candidate_feedback


def modification_scope(state, vetoes=()):
    parents = [s.candidate_id for s in state.scaffold_assessment.candidates]
    saved = [m for m in state.modification_assessment.candidates if m.scaffold_candidate_id in parents
             and m.scaffold_candidate_id not in vetoes and usable_modification(m)] if state.modification_assessment else []
    closed = {m.scaffold_candidate_id for m in saved}
    return dict(target_scaffold_ids=[sid for sid in parents if sid not in closed and sid not in vetoes],
                completed_scaffold_ids=sorted(closed), retained_candidate_ids=[m.candidate_id for m in saved])


def closed_submission(row, scope):
    return (row.get("scaffold_candidate_id") in scope["completed_scaffold_ids"] or
            row.get("scaffold_candidate_id") is None and row.get("candidate_id") in scope["retained_candidate_ids"])


def scope_modification_payload(payload, state, scope):
    view = dict(payload); targets = set(scope["target_scaffold_ids"])
    view["scaffolds"] = [s for s in view.get("scaffolds", ()) if s["candidate_id"] in targets]
    view["modifications"] = [m for m in view.get("modifications", ()) if m["scaffold_candidate_id"] in targets]
    view["unexplained_strong_peaks"] = {key: value for key, value in view.get("unexplained_strong_peaks", {}).items() if key in targets}
    view["modification_branches"] = [b for b in view.get("modification_branches", ()) if b["target_id"] in targets]
    saved = [m for m in state.modification_assessment.candidates if m.candidate_id in scope["retained_candidate_ids"]] if state.modification_assessment else []
    view["retained_modifications"] = [dict(candidate_id=m.candidate_id, scaffold_candidate_id=m.scaffold_candidate_id,
        modifications=[dict(name=x.name,count=x.count) for x in m.modifications],evidence_refs=list(m.evidence_refs)) for m in saved]
    view["modification_task_scope"] = dict(scope, task="仅补查target_scaffold_ids；已通过分支由程序继承，不重交、不重写，不借用其峰式/证据替代目标分支")
    if view.get("previous_attempt"):
        feedback = dict(view["previous_attempt"])
        feedback["previous_candidates"] = [candidate_feedback(m) for m in (state.attempt_history[-1].result.candidates
            if state.attempt_history and state.attempt_history[-1].stage_id.value == "S4" and state.attempt_history[-1].result else ())
            if m.scaffold_candidate_id in targets]
        closed_calls = {ref for m in saved for check in m.consistency_checks for ref in check.evidence_refs}
        closed_calls.update(ref for m in saved if m.peak_audit for ref in m.peak_audit.evidence_refs)
        feedback["program_outputs"] = [row for row in feedback.get("program_outputs", ()) if row.get("call_id") not in closed_calls]
        for key in ("candidate_issues", "reference_issues", "reference_repair_candidates"):
            feedback[key] = [row for row in feedback.get(key, ()) if not closed_submission(row, scope)]
        view["previous_attempt"] = feedback
    if view.get("repair_task"):
        task = dict(view["repair_task"])
        task["targets"] = [row for row in task.get("targets", ()) if row["scaffold_candidate_id"] in targets]
        task["branches"] = [row for row in task.get("branches", ()) if row["target_id"] in targets]
        view["repair_task"] = task
    formulas = {f.candidate_id:f.formula for f in state.facts_result.fact_card.formula_candidates}
    view["missing_branch_tasks"] = [dict(scaffold_candidate_id=s.candidate_id,
        target_formula=formulas[s.formula_candidate_id],subtype=s.subtype,
        task="本母核尚无可用修饰方案；使用本分支composition_options或经核对的自定义组成，不能重交其他已完成分支")
        for s in state.scaffold_assessment.candidates if s.candidate_id in targets]
    return view
