"""S4 repairs only missing scaffold branches; ready modifications are inherited."""
from ..spectrum.analysis_tools import MODIFICATIONS
from ..spectrum.calculations import formula_counts
from ..spectrum.peak_coverage import peak_coverage
from ..core.routing import usable_modification
from ..llm.shared_context import candidate_feedback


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


def unrepairable_catalog_gap(parent, target_formula, plans):
    """Prove an identity-only gap for a locked core, never a chemical veto.

    A new proposal can still repair missing peaks, references, or a provisional
    core. Only a fully audited proposal with no other repairable check qualifies.
    """
    if (not plans or parent.composition_options or not parent.core_formula or not parent.core_smiles
            or not any(c.target_id == parent.candidate_id and c.check_id == parent.candidate_id + ":generic_core_definition"
                       and c.status == "pass" and c.evidence_refs for c in parent.evaluation_checks)):
        return ()
    expected = dict(core_definition="pass", generic_core_definition="pass", balance="pass",
                    parent_core_binding="pass", strong_peak_audit="pass",
                    modification_identity="unknown", registered_composition="unknown")
    for plan in plans:
        audit = plan.peak_audit
        if (plan.scaffold_candidate_id != parent.candidate_id or plan.core_formula != parent.core_formula
                or plan.core_smiles != parent.core_smiles or not audit or not audit.evidence_refs
                or audit.target_id != plan.candidate_id or audit.annotation_errors):
            return ()
        coverage = peak_coverage(audit)
        if coverage["status"] != "complete" or not coverage["explained_strong_peak_count"]:
            return ()
        checks = {c.check_id: c.status for c in plan.consistency_checks if c.evidence_refs and c.target_id == plan.candidate_id}
        if (len(plan.consistency_checks) != len(expected)
                or checks != {plan.candidate_id + ":" + k: status for k, status in expected.items()}):
            return ()
    core = formula_counts(parent.core_formula)
    supplied = {e for unit, _ in MODIFICATIONS.values() for e, n in unit.items() if n > 0}
    return tuple(sorted(e for e, n in formula_counts(target_formula).items() if n > core.get(e, 0) and e not in supplied))


def scope_modification_payload(payload, state, scope):
    view = dict(payload); targets = set(scope["target_scaffold_ids"])
    view["scaffolds"] = [dict(s) for s in view.get("scaffolds", ()) if s["candidate_id"] in targets]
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
    view["missing_branch_tasks"] = []
    for s in state.scaffold_assessment.candidates:
        if s.candidate_id not in targets:
            continue
        options = getattr(s, "composition_options", ())
        task = dict(scaffold_candidate_id=s.candidate_id, target_formula=formulas[s.formula_candidate_id],
                    subtype=s.subtype, task="比较本分支等元素方案，说明能否区分" if options else "核对自定义母核与修饰")
        if len(options) == 1 and options[0].option_id:
            task.update(only_registered_option=options[0].option_id,
                        task="本母核条件下只有一个登记方案，有峰依据时按此ID提交假设。亚型和位点可留待核验")
        view["missing_branch_tasks"].append(task)
    return view
