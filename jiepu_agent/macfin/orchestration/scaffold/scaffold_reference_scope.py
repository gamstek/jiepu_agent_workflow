"""Candidate-local S3 reference repairs; accepted siblings remain program-owned."""
from copy import deepcopy


def reference_identity(proposal):
    """Citation repair can revise analysis but cannot replace chemical assignments."""
    def strip(value):
        if isinstance(value,dict):
            return {k:strip(v) for k,v in value.items() if k not in ("evidence_refs","rule_refs")}
        if isinstance(value,(list,tuple)):return [strip(v) for v in value]
        return value
    return strip({k:v for k,v in proposal.items() if k!="analysis"})


def reference_scope(payload, previous, records, retained):
    """Use exact failed proposals and field paths, without copying closed analyses."""
    record=next((r for r in reversed(records) if previous and r.get("attempt_id")==previous.attempt_id
                 and "reference_repair_candidates" in r),{})
    closed={c.candidate_id for c in retained}
    pending={c["candidate_id"]:deepcopy(c) for c in record.get("reference_repair_candidates",())
        if c["candidate_id"] not in closed}
    issues=[deepcopy(i) for i in record.get("reference_issues",()) if i.get("candidate_id") in pending]
    if not pending:return payload,{},closed
    view=dict(payload)
    view["scaffold_reference_repair_task"]=dict(target_candidate_ids=list(pending),
        retained_candidate_ids=sorted(closed),invalid_candidates=list(pending.values()),reference_issues=issues,
        task="仅修复target_candidate_ids的引用及相关analysis说明；逐条按field_path核对真实证据，不猜造或机械替换ID。"
             "如果保留analysis，target_kind必须为scaffold，target_id必须等于同一项的candidate_id。"
             "母核身份、母分子式、组成和峰式/通道不变；无证据的分析说明可撤回并记录缺口。"
             "其他已通过候选由程序继承，禁止重交；需要新化学组合时应保留为待复核问题，不能冒充引用修复。")
    view["retained_scaffolds"]=[dict(candidate_id=c.candidate_id,formula_candidate_id=c.formula_candidate_id,
        subtype=c.subtype,evidence_refs=list(c.evidence_refs)) for c in retained]
    if view.get("previous_attempt"):
        feedback=dict(view["previous_attempt"])
        feedback["previous_candidates"]=[c for c in feedback.get("previous_candidates",()) if c["candidate_id"] not in closed]
        feedback["repair_candidate_ids"]=list(pending)
        closed_refs={ref for c in retained for check in c.evaluation_checks for ref in check.evidence_refs}
        feedback["program_outputs"]=[row for row in feedback.get("program_outputs",()) if row["call_id"] not in closed_refs]
        view["previous_attempt"]=feedback
    return view,pending,closed
