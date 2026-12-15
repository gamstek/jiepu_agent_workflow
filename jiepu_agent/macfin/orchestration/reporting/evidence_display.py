"""Deterministic report labels and result summaries; never asks an LLM to cite.

IDs remain stable and raw logs remain authoritative. Summaries describe tool
results, not the chemical truth of a hypothesis that happens to cite a tool.
"""
from collections import Counter
from html import escape
from pathlib import PurePosixPath

from ..llm import is_stage_protocol


TOOL_LABELS = {
    "enumerate_formulas": ("分子式枚举", "只说明符合搜索条件；不证明唯一分子式或具体结构。"),
    "calc_exact_mass": ("精确质量与DBE计算", "按给定组成计算，不证明该组成实际存在。"),
    "calc_ppm": ("前体质量偏差核对", "质量吻合只支持候选，依赖声明加合物。"),
    "calc_isotope_pattern": ("理论同位素预测", "理论预测不等于实测同位素吻合。"),
    "fragment_formulas": ("碎片分子式计算", "离子式质量匹配不等于来源侧或裂解机制确证。"),
    "loss_batch": ("中性丢失批量匹配", "库未匹配不等于质量差不存在。"),
    "find_complementary_ions": ("互补离子数值搜索", "使用记录中的质量约定与容差，不独立证明互补裂解。"),
    "formula_program_checks": ("分子式程序检查", "仅在记录的元素/闭壳层等假设范围内适用。"),
    "formula_review_seeds": ("分子式复核种子核算", "从已加载中性分子式表预核算质量及碎片支持；质量冲突不豁免，不证明结构或机理。"),
    "scaffold_screen": ("母核与修饰组合筛选", "有限模板和组成线索，不证明连接位置或排除表外骨架。"),
    "formula_loss_candidates": ("丢失组成补充计算", "元素差量成立不证明实际一步反应。"),
    "basic_peak_relationships": ("S1基础峰关系图", "保留全部条件关系，不判定实际裂解顺序；路径在S3按活动分子式选取。"),
    "fragment_relationships": ("连续丢失与分支计算", "数值路径假设，不等于实测反应顺序。"),
    "evaluate_scaffold": ("母核候选程序评判", "模板/通道检查不等于母核结构确证。"),
    "peak_assignment_audit": ("逐峰归属审计", "通过表示数值与引用可追溯，机理和位点仍需验证。"),
    "family_review_check": ("人工家族反证核查", "无适用人工反证时不自动通过或否决家族。"),
    "modification_plan_check": ("修饰方案一致性检查", "元素平衡不独立证明修饰连接拓扑。"),
    "composition_check": ("元素平衡核对", "元素加和成立不等于化学结构成立。"),
    "validate_structure": ("SMILES与分子式校验", "合法性/分子式/母核拓扑检查不证明位点、机制或具体异构体。"),
    "search_spectral_library": ("本地谱库匹配", "相似度不是正确率；只覆盖所列来源与检索条件。"),
    "retrieve_experience": ("历史经验只读召回", "旧卡片是待复核线索，不是本谱实测证据或结构确证；不写卡、不重建索引。"),
}


def clean(value, limit=400):
    return escape(str(value).replace("\n", " ").replace("\r", " ").replace("|", "／").replace("`", "'"), quote=False)[:limit]


def status_label(value):
    return {True:"通过",False:"不通过",None:"未记录","pass":"通过","fail":"不通过",
            "unknown":"未知","not_run":"未执行","unavailable":"不可用","matched":"有匹配候选",
            "no_match":"已检索未命中","partial":"范围不完整","error":"错误"}.get(value,str(value))


def counts(rows, key="status"):
    result=Counter(r.get(key,"未记录") for r in rows)
    return "、".join(f"{status_label(k)}{v}项" for k,v in sorted(result.items())) or "无记录"


def summarize(record):
    name=record["tool"];a=record.get("arguments") or {};o=record.get("output") or {}
    if record.get("status")!="success":return "调用未成功："+str(record.get("error_type","错误"))
    if not isinstance(o,dict):return "结果见原始工具日志"
    match name:
        case "enumerate_formulas":return f"返回{o.get('count',len(o.get('candidates',[])))}个候选分子式"
        case "formula_review_seeds":return f"核算{o.get('evaluated_count',0)}个条件种子；展示{len(o.get('candidates',[]))}个，其中{sum(bool(r.get('eligible_for_proposal')) for r in o.get('candidates',[]))}个具备提案所需的组成和强峰支持；真实质量冲突仍保留"
        case "calc_exact_mass":return f"{o.get('formula',a.get('formula',''))}；精确质量={o.get('exact_mass','未记录')}；DBE={o.get('dbe','未记录')}"
        case "calc_ppm":return f"{o.get('formula',a.get('formula',''))} {o.get('adduct',a.get('adduct',''))}；理论m/z={o.get('theoretical_mz','未记录')}；ppm={o.get('ppm','未记录')}"
        case "calc_isotope_pattern":return f"{o.get('formula',a.get('formula',''))}；返回{len(o.get('peaks',[]))}个理论同位素条目，未核对实测包络"
        case "fragment_formulas":return f"计算{len(a.get('peaks',[]))}峰、{len(a.get('parents',[]))}个母式；返回{len(o.get('rows',[]))}条碎片式候选"
        case "loss_batch":return f"核对{len(o.get('rows',[]))}个质量差；库匹配{sum(bool(r.get('matches')) for r in o.get('rows',[]))}项；容差={o.get('tolerance_mda','未记录')} mDa"
        case "find_complementary_ions":return f"互补候选{len(o.get('complementary_ions',[]))}对；直接裂解数值候选{len(o.get('direct_cleavage',[]))}对"
        case "formula_program_checks":return f"检查{len(o.get('candidates',[]))}个公式，其中{sum(bool(r.get('eligible')) for r in o.get('candidates',[]))}个具备保留资格"
        case "search_spectral_library":return f"{status_label(o.get('status'))}；检查{len(o.get('sources',[]))}个来源，匹配候选{len(o.get('matches',[]))}条"
        case "retrieve_experience":return f"{o.get('status','未记录')}；只读召回{len(o.get('hits',[]))}条经验；快照{o.get('snapshot_sha256','未记录')[:12]}；历史断言未在本次独立验证"
        case "scaffold_screen":return f"返回{len(o.get('rows',[]))}个母式/母核模板组合；{sum(r.get('status')=='out_of_scope' for r in o.get('template_coverage',[]))}个公式未被固定模板覆盖，非化学否决"
        case "formula_loss_candidates":return f"返回{len(o.get('rows',[]))}条经质量核对的丢失组成候选"
        case "basic_peak_relationships":return f"状态{o.get('status','unknown')}；保存{len(o.get('edges',[]))}条基础连接关系，未执行路径搜索"
        case "fragment_relationships":return f"路径{len(o.get('paths',[]))}条，分支节点{len(o.get('branch_peak_ids',[]))}个，汇聚节点{len(o.get('convergence_peak_ids',[]))}个"
        case "evaluate_scaffold":return f"候选{a.get('candidate',{}).get('candidate_id','未记录')}；适用性={o.get('applicability','未记录')}；程序评价={o.get('tool_verdict','未记录')}"
        case "peak_assignment_audit":return f"母式{a.get('formula_candidate_id','未记录')}；{len(o.get('rows',[]))}峰；未解释强峰{len(o.get('unexplained_strong_peak_ids',[]))}个；无效归属{len(o.get('invalid_assignments',[]))}条"
        case "family_review_check":return "家族反证检查："+counts(o.get('rows',[]))
        case "modification_plan_check" | "composition_check":return f"元素平衡={status_label(o.get('matches'))}；计算式={o.get('computed_formula','未记录')}；目标式={o.get('target_formula','未记录')}"
        case "validate_structure":
            result=f"SMILES合法性={status_label(o.get('smiles_valid'))}；公式一致={status_label(o.get('formula_match'))}；实际公式={o.get('computed_formula') or '未得到'}；母核拓扑={status_label(o.get('core_match'))}"
            if features:=o.get("structure_features"):
                result+="；整体游离OH="+str(features["counts"]["hydroxy"])+"；基团方案核对="+status_label(features["consistency_status"])
            return result
        case _:return "结果见原始工具日志"


def parameters(record):
    a=record.get("arguments") or {};name=record["tool"]
    if name=="enumerate_formulas":return f"中性质量={a.get('neutral_mass','未记录')}；元素={a.get('elements','未记录')}；容差={a.get('ppm_tol','未记录')} ppm；DBE={a.get('min_dbe','未记录')}～{a.get('max_dbe','未记录')}；max_atoms={a.get('max_atoms','未记录')}"
    if name=="fragment_formulas":return f"峰数={len(a.get('peaks',[]))}；母式数={len(a.get('parents',[]))}；电荷={a.get('charge','未记录')}；容差={a.get('ppm_tol','未记录')} ppm"
    if name=="search_spectral_library":return f"前体m/z={a.get('precursor_mz','未记录')}；加合物={a.get('adduct','未记录')}；峰数={len(a.get('peaks',[]))}；源清单与哈希见原始日志"
    if name=="validate_structure":return f"目标式={a.get('target_formula','未记录')}；母核={a.get('core_subtype','未记录')}；SMILES见原始日志"
    allowed=("formula","adduct","measured_mz","precursor_mz","formula_candidate_id","target_formula","core_formula","strong_threshold_pct")
    return "；".join(f"{k}={a[k]}" for k in allowed if k in a) or "完整参数见原始日志"


def build_evidence_index(state, tool_calls=()):
    """Safe with historic snapshots lacking tool logs; never invent their output."""
    if state is None:return []
    card=state.facts_result.fact_card if state.facts_result else None
    evidence=(card.evidence if card else ())+state.evidence_registry
    rows={e.evidence_id:dict(evidence_id=e.evidence_id,kind=e.kind,stage=None,tool_name=None,
        label="证据来源",summary="原始调用日志未提供；不能补造工具结果。",parameters="",scope="请核对实际来源与适用条件。",
        source_reference=e.reference,status="source_only",cache_hit=False,source_call_id=None) for e in evidence}
    for e in evidence:
        row=rows[e.evidence_id]
        if e.kind=="tool":
            row.update(tool_name=e.description,label=TOOL_LABELS.get(e.description,(e.description,""))[0])
        elif e.kind=="rule":
            path=PurePosixPath(e.reference)
            label=("阶段判谱协议 "+e.reference.split('#')[-1] if is_stage_protocol(e.reference) else
                "组成质量算术规则" if path.name=="composition-mass-only.md" else "规则 "+path.stem)
            row.update(label=label,summary=e.description or "引用规则片段；适用条件见原文件。",
                scope="经验规则与程序纪律；不等于本次实测证据。",status="registered")
        elif e.kind=="input":
            row.update(label="用户输入声明",summary=e.description or "本次输入声明，未独立确认。",
                scope="前体、加合物与实验条件须区分用户声明和实测确认。",status="declared")
    for record in tool_calls:
        name=record.get("tool");eid=record.get("call_id")
        if not name or not eid:continue
        label,scope=TOOL_LABELS.get(name,(name,"适用范围见原始工具日志。"))
        rows[eid]=dict(evidence_id=eid,kind="tool",stage=record.get("stage"),tool_name=name,label=label,
            summary=summarize(record),parameters=parameters(record),scope=scope,
            source_reference=f"tool_calls.json#{eid}",status=record.get("status","unknown"),
            cache_hit=bool(record.get("cache_hit")),source_call_id=record.get("source_call_id"))
    return list(rows.values())


class EvidencePresenter:
    def __init__(self,state,tool_calls=()):
        self.index={row["evidence_id"]:row for row in build_evidence_index(state,tool_calls)}
        self.used=set()

    def refs(self, refs):
        result=[]
        for eid in dict.fromkeys(refs):
            self.used.add(eid);row=self.index.get(eid)
            result.append(f"{clean(row['label'],80)}〔{clean(eid,100)}〕" if row else f"未解析来源〔{clean(eid,100)}〕")
        return "；".join(result) or "未引用"

    def appendix(self,all_entries=False):
        ids=list(self.index) if all_entries else [eid for eid in self.index if eid in self.used]
        if not ids:return []
        lines=["", "### 证据索引", "下表由程序从实际工具记录生成。编号只用于追溯；同一调用或缓存复用不代表多份独立证据。",
            "|编号|阶段／类型|名称与工具|输入范围／结果摘要|适用边界与原始位置|", "|---|---|---|---|---|"]
        for eid in ids:
            row=self.index[eid]
            name=row['label']+(" · "+row['tool_name'] if row.get('tool_name') else "")
            origin=row['source_reference']
            if row['cache_hit']:origin+=f"；缓存复用自{row['source_call_id']}"
            summary=(row['parameters']+"；" if row['parameters'] else "")+row['summary']
            kind=row['stage'] or {"rule":"规则","input":"输入声明","tool":"阶段未记录"}.get(row['kind'],row['kind'])
            lines.append("|"+"|".join(clean(v,900) for v in (eid,kind,name,summary,row['scope']+" 原始位置："+origin))+"|")
        return lines
