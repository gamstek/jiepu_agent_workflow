"""Locate invalid references; suggest existing IDs without silently rewriting."""


def reference_issues(value,allowed_ids,rule_ids=()):
    known=set(allowed_ids);rules=set(rule_ids);issues=[]
    def walk(obj,path):
        if isinstance(obj,dict):
            for key,item in obj.items():
                target=path+"."+key
                if key in ("evidence_refs","rule_refs"):
                    permitted=rules if key=="rule_refs" else known
                    for i,ref in enumerate(item):
                        if ref in permitted:continue
                        suffix=ref.split("-",1)[1] if "-" in ref else ""
                        matches=[x for x in permitted if suffix and x.endswith("-"+suffix)]
                        reason="编号未在本轮可引用列表登记"
                        if ref.startswith("program_fact:"):
                            reason="执行状态ID应填program_fact_assertions，不能当工具或规则证据引用"
                        issues.append(dict(field_path=f"{target}[{i}]",reference_id=ref,reason=reason,
                            suggested_id=matches[0] if len(matches)==1 else None))
                else:walk(item,target)
        elif isinstance(obj,list):
            for i,item in enumerate(obj):walk(item,f"{path}[{i}]")
    walk(value,"$")
    return issues
