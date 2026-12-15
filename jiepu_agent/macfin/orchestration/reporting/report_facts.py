"""Check report claims about program execution, not chemical truth."""
import re

STAGE_DEFINITIONS={"S1":"事实整理","S2":"分子式与加合物","R":"谱库检索",
    "S3":"母核分析","S4":"取代基与位置／碎片解释分析","S5":"结构组装与RDKit校验","S6":"校验报告"}


def stage_execution(state):
    rows=[]
    for stage in state.stages:
        current=any(a.stage_id==stage.stage_id and a.formula_review_round==state.formula_review_count for a in state.attempt_history)
        current=current or (state.current_stage==stage.stage_id and stage.status in ("running","interrupted"))
        superseded=bool(state.formula_review_count and stage.attempts and not current and stage.status=="not_run")
        rows.append(dict(stage=stage.stage_id.value,status=stage.status,attempts=stage.attempts,
            ever_executed=stage.attempts>0,executed_current_round=current,superseded_by_formula_review=superseded,
            explanation="历史已经执行，回溯清空结果后本轮尚未重走" if superseded else
                        "本轮已经执行过尝试，当前状态见status" if current else
                        "历史已执行，本轮未重新执行" if stage.attempts else "尚无执行记录"))
    return rows


def program_facts(state):
    facts=[]
    for stage in state.stages:
        facts.append(dict(fact_id=f"stage:{stage.stage_id.value}:executed",value=str(stage.attempts>0).lower(),
            description=f"{stage.stage_id.value}是否实际执行过节点尝试"))
    for row in stage_execution(state):
        facts.append(dict(fact_id=f"stage:{row['stage']}:executed_current_round",value=str(row["executed_current_round"]).lower(),
            description="本次分子式复核周期是否执行；不能用当前not_run否认历史执行记录"))
    if state.facts_result and state.facts_result.fact_card:
        facts.append(dict(fact_id="formula:fact_card:count",value=str(len(state.facts_result.fact_card.formula_candidates)),
            description="事实卡中保留的全部分子式数，包括未选中的候选"))
    facts.append(dict(fact_id="formula:active:count",value=str(len(state.formula_assessment.active_formula_ids) if state.formula_assessment else 0),
        description="当前S2选择的活动分子式数；为空不表示原始事实卡为空"))
    review=state.formula_assessment.review_records if state.formula_assessment else ()
    facts.append(dict(fact_id="formula:review_pool:deferred_count",value=str(sum(r.status=="budget_deferred" for r in review)),
        description="因预算尚未执行核算的复核项数；包括已预核算但未做正式纳入核算的项，不是化学排除"))
    mods=state.modification_assessment.candidates if state.modification_assessment else ()
    scaffolds=state.scaffold_assessment.candidates if state.scaffold_assessment else ()
    for sc in scaffolds:
        facts.append(dict(fact_id=f"scaffold:{sc.candidate_id}:has_modification_output",
            value=str(any(m.scaffold_candidate_id==sc.candidate_id for m in mods)).lower(),
            description=f"{sc.subtype or sc.family_id}是否有S4修饰提案（不代表校验通过）"))
    for mod in mods:
        for check in mod.consistency_checks:
            if check.check_id==mod.candidate_id+":balance":
                facts.append(dict(fact_id=f"modification:{mod.candidate_id}:balance",value=check.status.value,
                    description="当前修饰提案的元素平衡检查；与峰解释审计分开"))
        counts={}
        for m in mod.modifications:counts[m.name]=counts.get(m.name,0)+m.count
        for name,count in counts.items():
            facts.append(dict(fact_id=f"modification:{mod.candidate_id}:{name}:count",value=str(count),
                description=f"{mod.candidate_id}中{name}的程序记录数量"))
    return facts


def count_label_conflict(text):
    chinese={"一":1,"二":2,"三":3,"四":4,"五":5,"六":6,"七":7,"八":8,"九":9,"十":10}
    english={"di":2,"tri":3,"tetra":4,"penta":5,"hexa":6,"hepta":7,"octa":8,"nona":9,"deca":10}
    for clause in re.split(r"[。；;\n]",text):
        for match in re.finditer(r"([一二三四五六七八九十]|\d+)\s*(?:个)?甲氧基.{0,16}?(?:对应|也称|即|等同|=)\s*(di|tri|tetra|penta|hexa|hepta|octa|nona|deca)methoxy",clause,re.I):
            prefix=clause[:match.start()]
            if re.search(r"(?:不能|不是|并非|不应)[^，,]{0,12}$",prefix):continue
            left=chinese.get(match[1],int(match[1]) if match[1].isdigit() else None)
            if left!=english[match[2].lower()]:return True
    return False


def validate_report_facts(synthesis,payload):
    facts={f["fact_id"]:f["value"] for f in payload.get("program_facts",())}
    for claim in synthesis.program_fact_assertions:
        if claim.fact_id not in facts or claim.value!=facts[claim.fact_id]:
            raise ValueError(f"综合分析程序事实不符：{claim.fact_id}={claim.value}；实际={facts.get(claim.fact_id,'不存在')}")
    texts=[synthesis.headline,*synthesis.next_evidence_needed]
    texts += [v.text for sec in synthesis.sections for v in sec.statements]
    texts += [v.text for a in synthesis.candidate_assessments for v in a.supports+a.cautions]
    texts += [a.uncertainty for a in synthesis.candidate_assessments]
    alias={}
    for sc in payload.get("scaffolds",()):
        aliases=[sc["candidate_id"]]
        if sc.get("subtype"):aliases.append(sc["subtype"])
        for name in aliases:alias[name]=sc["candidate_id"]
    for text in texts:
        if count_label_conflict(text):raise ValueError("甲氧基中文数量与英文名称互相矛盾；按实际修饰数量表述")
        for clause in re.split(r"[。；;\n]",text):
            if re.search(r"不能(?:说|声称|认为)|不得(?:说|声称)|不应(?:说|声称)",clause):continue
            if re.search(r"\bS4\s*[（(：:]?\s*(?:阶段\s*)?(?:为|是|即)?\s*(?:结构)?组装",clause,re.I):
                raise ValueError("阶段名称不符：S4为取代基与位置/碎片解释分析，S5才是结构组装与RDKit校验")
            if not re.search(r"历史|此前|曾经|上一轮|先前|可能|如果|若",clause):
                balance_values=[v for k,v in facts.items() if k.startswith("modification:") and k.endswith(":balance")]
                negated_balance=bool(re.search(r"(?:并非|不是|不代表|不意味着).{0,8}元素平衡",clause))
                if balance_values and all(v=="pass" for v in balance_values) and not negated_balance and re.search(r"元素平衡(?:检查)?(?:失败|未通过|不通过)",clause):
                    raise ValueError("当前修饰提案元素平衡均通过，不能把峰归属或引用错误写成元素平衡失败")
                if balance_values and re.search(r"(?:未生成|没有生成|未产出)(?:任何)?修饰(?:提案|方案|候选)",clause):
                    raise ValueError("当前存在S4修饰提案；可说明未通过审计，不能声称未生成")
            for stage in ("S1","S2","R","S3","S4","S5","S6"):
                if facts.get(f"stage:{stage}:executed")=="true" and re.search(rf"\b{stage}\s*(?:阶段)?(?:尚)?(?:未执行|未运行|没有执行|没有运行)",clause):
                    if re.search(r"本轮|当前轮|回溯后|复核后|重新",clause) and facts.get(f"stage:{stage}:executed_current_round")=="false":
                        continue
                    raise ValueError(f"{stage}已有节点尝试，不能声称未执行；可说明未通过或未交付")
            for row in payload.get("stage_summaries",()):
                if row.get("superseded_by_formula_review") and not re.search(r"本轮|回溯后|复核后|重新",clause) and re.search(
                        rf"\b{row['stage']}\s*(?:阶段)?未成功运行",clause):
                    raise ValueError("阶段有历史执行记录，当前结果因回溯清空；不能笼统表述为未成功运行")
            if facts.get("formula:fact_card:count","0")!="0" and not re.search(r"活动|本轮选择|本轮保留|复核后保留",clause) and re.search(
                    r"分子式候选列表为空|没有任何分子式候选|无任何分子式候选",clause):
                raise ValueError("事实卡仍保留原始分子式；只能说当前活动候选为空，不能说整个候选列表为空")
            if facts.get("formula:review_pool:deferred_count","0")!="0" and not re.search(r"不能|不得|并非|不是|预算内",clause) and re.search(
                    r"(?:所有|全部)(?:复核|分子式|候选池中)?候选.{0,8}(?:均已核算|全部核算|均被排除|都被排除)",clause):
                raise ValueError("复核仍有预算未核算项，不能声称全部候选已核算或被排除")
            for name,sid in alias.items():
                if facts.get(f"scaffold:{sid}:has_modification_output")!="true":continue
                if re.search(r"(?<![A-Za-z0-9_-])"+re.escape(name)+r"(?![A-Za-z0-9_-])[^。；;]{0,24}(?:未进入|没有进入|未参与)\s*S4",clause,re.I):
                    raise ValueError(f"{name}已有S4修饰提案，不能声称未进入S4")
