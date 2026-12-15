"""Limit S5 repair requests to unfinished modification branches."""
from ..core.routing import usable_modification, usable_structure


MAX_STRUCTURE_CANDIDATES = 8
PROGRAM_SOURCE = "program-registered-substituents"


def assembly_roles(candidates):
    """Replay old S5 states using the original per-branch insertion contract."""
    valid = [c for c in candidates if usable_structure(c)]
    covered = {c.modification_candidate_id for c in valid if c.generation_source != PROGRAM_SOURCE
               or c.assembly_role == "coverage"}
    roles = {}
    for c in valid:
        role = c.assembly_role
        if role is None:
            role = "model" if c.generation_source != PROGRAM_SOURCE else (
                "exploratory" if c.modification_candidate_id in covered else "coverage")
        roles[c.candidate_id] = role
        covered.add(c.modification_candidate_id)
    return roles


def branch_scope(state):
    mods = [m for m in state.modification_assessment.candidates if usable_modification(m)]
    eligible = {m.candidate_id for m in mods}
    saved = [c for c in state.structure_candidates.candidates
             if c.modification_candidate_id in eligible and usable_structure(c)] if state.structure_candidates else []
    completed = {c.modification_candidate_id for c in saved}
    return dict(target_ids=[m.candidate_id for m in mods if m.candidate_id not in completed],
                completed_ids=sorted(completed), retained_candidate_ids=[c.candidate_id for c in saved],
                remaining_candidate_slots=max(0, MAX_STRUCTURE_CANDIDATES - len(saved)))


def retain_structures(candidates, scope):
    """Reserve space for missing branches before retaining extra isomers."""
    valid = [candidate for candidate in candidates if usable_structure(candidate)]
    required = set(scope["retained_candidate_ids"])
    covered = set()
    for candidate in valid:
        parent = candidate.modification_candidate_id
        if parent not in covered:
            required.add(candidate.candidate_id)
            covered.add(parent)
    missing = set(scope["target_ids"]) - covered
    valid_limit = MAX_STRUCTURE_CANDIDATES - len(missing)
    keep = {candidate.candidate_id for candidate in valid if candidate.candidate_id in required}
    for candidate in valid:
        if len(keep) >= valid_limit:
            break
        keep.add(candidate.candidate_id)
    for candidate in candidates:
        if len(keep) >= MAX_STRUCTURE_CANDIDATES:
            break
        if not usable_structure(candidate):
            keep.add(candidate.candidate_id)
    return ([candidate for candidate in candidates if candidate.candidate_id in keep],
            [candidate for candidate in candidates if candidate.candidate_id not in keep])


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
        task="先为每个target_id各给一条，再为有区分依据的位点提出少量异构候选；已完成分支由程序继承。",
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
