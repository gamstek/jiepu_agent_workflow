"""Limit S5 repair requests to unfinished modification branches."""
from .routing import usable_modification, usable_structure


def branch_scope(state):
    mods = [m for m in state.modification_assessment.candidates if usable_modification(m)]
    eligible = {m.candidate_id for m in mods}
    saved = [c for c in state.structure_candidates.candidates
             if c.modification_candidate_id in eligible and usable_structure(c)] if state.structure_candidates else []
    completed = {c.modification_candidate_id for c in saved}
    return dict(target_ids=[m.candidate_id for m in mods if m.candidate_id not in completed],
                completed_ids=sorted(completed), retained_candidate_ids=[c.candidate_id for c in saved],
                remaining_candidate_slots=max(0,8-len(saved)))


def scoped_payload(payload, state, scope, plans):
    targets = set(scope["target_ids"])
    payload["modifications"] = [m for m in payload.get("modifications",()) if m["candidate_id"] in targets]
    scaffold_ids = {m["scaffold_candidate_id"] for m in payload["modifications"]}
    payload["scaffolds"] = [s for s in payload.get("scaffolds",()) if s["candidate_id"] in scaffold_ids]
    payload["structure_assembly_plans"] = plans
    # Completed structures remain in State; showing their full SMILES again
    # encourages copying instead of constructing the missing branch.
    saved = state.structure_candidates.candidates if state.structure_candidates else ()
    payload["accepted_structures"] = [dict(candidate_id=c.candidate_id,
        modification_candidate_id=c.modification_candidate_id,computed_formula=c.computed_formula,
        status="retained_do_not_resubmit") for c in saved if c.candidate_id in scope["retained_candidate_ids"]]
    payload["assembly_task_scope"] = dict(scope,
        task="只为target_ids生成结构；已完成分支由程序继承，不重交、不改写其SMILES。",
        route_policy="计划available使用site_edits；计划unavailable改用完整SMILES，不同时填写两种路线。工具未支持编辑不等于该化学候选不成立。")
    feedback = payload.get("previous_attempt")
    if feedback:
        feedback["structures"] = [c for c in feedback.get("structures",()) if c["modification_candidate_id"] in targets]
        repair_smiles = {c["smiles"] for c in feedback["structures"]}
        feedback["program_outputs"] = [r for r in feedback.get("program_outputs",()) if r.get("arguments",{}).get("smiles") in repair_smiles]
        for key in ("branches", "candidate_issues"):
            feedback[key] = [r for r in feedback.get(key,()) if r.get("target_id",r.get("modification_candidate_id")) in targets]
    payload["structure_branches"] = [b for b in payload.get("structure_branches",()) if b["target_id"] in targets]
    existing = {t["modification_candidate_id"]:t for t in payload.get("assembly_repair_task",{}).get("targets",())}
    mods = {m.candidate_id:m for m in state.modification_assessment.candidates}
    scaffolds = {s.candidate_id:s for s in state.scaffold_assessment.candidates}
    formulas = {f.candidate_id:f.formula for f in state.facts_result.fact_card.formula_candidates}
    tasks = []
    for mid in scope["target_ids"]:
        mod = mods[mid]; scaffold = scaffolds[mod.scaffold_candidate_id]
        plan = next(p for p in plans if p["modification_candidate_id"]==mid)
        task = dict(existing.get(mid,{}),modification_candidate_id=mid,
            target_formula=formulas[scaffold.formula_candidate_id],core_formula=mod.core_formula or scaffold.core_formula,
            core_smiles=mod.core_smiles or scaffold.core_smiles,
            modifications=[m.model_dump(mode="json") for m in mod.modifications],
            plan_status=plan["status"],plan_reason=plan.get("reason",""),evidence_refs=plan["evidence_refs"],
            required_generation_mode="site_edits_or_full_smiles" if plan["status"]=="available" else "full_smiles")
        task["repair_reason"] = "修复所列失败结构" if task.get("failed_structures") else "本分支尚无通过检查的结构，须独立生成；其他分支的成功结构不能替代"
        tasks.append(task)
    payload["assembly_repair_task"] = dict(task="仅生成/修复未完成分支，已完成候选继续保留",targets=tasks,
        additional_model_calls=0,retry_budget_changed=False)
    return payload
