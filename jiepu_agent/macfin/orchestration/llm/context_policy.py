"""Explicit stage tool permissions and bounded, condition-aware skill context."""
from ..core.schemas import Stage


STAGE_TOOLS = {
    Stage.FACTS: ("enumerate_formulas", "calc_ppm", "calc_isotope_pattern", "fragment_formulas", "loss_batch", "find_complementary_ions",
                  "formula_loss_candidates", "basic_peak_relationships"),
    Stage.FORMULA: ("formula_program_checks","retrieve_experience","calc_exact_mass","calc_ppm",
                    "fragment_formulas","calc_isotope_pattern","formula_loss_candidates","basic_peak_relationships","formula_review_seeds"),
    Stage.RETRIEVAL: ("search_spectral_library",),
    Stage.SCAFFOLD: ("scaffold_screen", "fragment_relationships", "evaluate_scaffold", "peak_assignment_audit","retrieve_experience","formula_review_seeds"),
    Stage.MODIFICATION: ("family_review_check", "modification_plan_check", "peak_assignment_audit",
                         "retrieve_experience", "formula_review_seeds"),
    Stage.ASSEMBLY: ("validate_structure","retrieve_experience","structure_assembly_plan","assemble_structure"),
    Stage.REPORT: (),
}
TOOL_NOTES = {
    "calc_exact_mass": "S1复用枚举质量/DBE；S2仅在有记录的额外分子式回溯中执行补充核算",
    "composition_check": "modification_plan_check内部调用的元素算术；不作为独立阶段调用",
}

# Lists are routing scope, not chemical applicability proofs. Prerequisites not
# yet represented in SpectrumInput remain disabled rather than inferred.
SKILL_POLICY = {
    "msms-decode": dict(stages="S2 S3 S4 S5 S6", terms=(), polarity="both"),
    "flavonoid-pmf-msms": dict(stages="S3 S4 S5 S6", terms=("methoxy", "甲氧"), polarity="+"),
    "flavonoid-msms": dict(stages="S3 S4 S6", terms=("flav", "chalcone", "hydroxy"), polarity="both"),
    "flavonoid-glycoside-msms": dict(stages="S3 S4 S5 S6", terms=("glycos", "hexosyl", "pentosyl", "deoxyhexosyl", "糖"), polarity="both"),
    "polyphenol-class-scoring-ms2": dict(stages="S3 S6", terms=("flav", "phenol", "coumarin"), polarity="both"),
    "flavonoid-hram-diagnostics": dict(stages="S2 S3 S4 S6", terms=("flav", "glycos", "hexosyl"), polarity="both"),
    "flavone-methoxy-regioisomers": dict(stages="S4 S5 S6", terms=("methoxy", "甲氧"), polarity="-"),
    "flavonoid-c-glycoside-fragmentation": dict(stages="S3 S4 S6", terms=("glycos", "hexosyl", "糖"), polarity="-"),
    "flavonoid-comprehensive-annotation": dict(stages="S3 S4 S6", terms=("flav", "glycos"), polarity="-"),
    "flavonoid-cring-cleavage": dict(stages="S3 S4 S6", terms=("flavone", "isoflavone"), polarity="-"),
    "flavonoid-glycoside-isomers": dict(stages="S4 S5 S6", terms=("glycos", "hexosyl", "糖"), polarity="-"),
    "flavonoid-proanthocyanidin-gallate-esi": dict(stages="S3 S4 S6", terms=("galloyl", "gallate", "没食子"), polarity="-"),
    "prenyl-saponin-msms": dict(stages="S3 S4 S6", terms=("prenyl", "saponin", "皂苷", "异戊烯"), polarity="-"),
    "isoflavone-msms": dict(stages="S3 S4 S6", terms=("isoflavone", "异黄酮"), polarity="both"),
    "licorice-ddtk-profiling": dict(stages="S3 S4 S6", terms=("licorice", "liquirit", "甘草"), polarity="both"),
    "flavonoid-dart-msms": dict(stages="S3 S4 S6", terms=("flav", "chalcone"), polarity="+", requires="dart_instrument"),
    "flavonoid-anthocyanin-ccs": dict(stages="S3 S4 S6", terms=("anthocyan",), polarity="+", requires="ccs_measurements"),
    "flavonoid-qsrr-rt": dict(stages="S4 S5 S6", terms=("flav",), polarity="both", requires="calibrated_rt_reference"),
    "flavonoid-molecular-networking": dict(stages="S3 S6", terms=("network",), polarity="both", requires="multi_spectrum_network"),
    "flavonoid-ms3-annotation": dict(stages="S3 S4 S6", terms=("flav",), polarity="+", requires="assigned_ms3"),
    "flavonoid-glycoside-msn": dict(stages="S3 S4 S6", terms=("glycos", "hexosyl"), polarity="both", requires="assigned_msn"),
    "glucuronide-saponin-msn": dict(stages="S3 S4 S6", terms=("glucuron", "saponin"), polarity="both", requires="assigned_msn"),
    "flavonoid-proanthocyanidin-msms": dict(stages="S3 S4 S6", terms=("proanthocyan",), polarity="-", requires="maldi_instrument"),
}


def skill_eligibility(name, stage, terms, adduct, capabilities=()):
    policy=SKILL_POLICY.get(name)
    if not policy:return True,"未登记包仅按文件级规则过滤（测试/扩展入口）"
    if stage.value not in policy["stages"].split():return False,"不属于本阶段"
    if policy["polarity"]!="both" and not adduct.endswith(policy["polarity"]):return False,"skill包极性不兼容"
    if policy.get("requires") and policy["requires"] not in capabilities:return False,"缺少已确认能力："+policy["requires"]
    text=" ".join(terms).lower()
    # Baseline stage files remain available even before a class is selected.
    baseline=name=="msms-decode" or name=="flavonoid-pmf-msms" and stage==Stage.SCAFFOLD
    if not baseline and not any(t.lower() in text for t in policy["terms"]):return False,"当前候选/修饰未触发该skill"
    return True,"阶段基础规则" if baseline else "候选或修饰触发；具体规则条件仍须核对"


def rule_eligibility(path, stage, terms, adduct, capabilities=()):
    path=path.removeprefix("skills/")
    if path=="flavonoid-proanthocyanidin-gallate-esi/rules/composition-mass-only.md":
        triggered=any(t in " ".join(terms).lower() for t in ("galloyl","gallate","没食子"))
        return (stage in (Stage.SCAFFOLD,Stage.MODIFICATION,Stage.REPORT) and triggered,
                "中性组成算术片段；不引入另一极性的诊断/缺峰规则")
    return skill_eligibility(path.split('/')[0],stage,terms,adduct,capabilities)


def tool_inventory(names):
    return [dict(tool=name,stages=[s.value for s,allowed in STAGE_TOOLS.items() if name in allowed],
                 note=TOOL_NOTES.get(name,"节点固定调用；模型没有自由tool权限")) for name in sorted(names)]


def workflow_catalog():
    from ..spectrum.calculations import TOOLS
    from .protocol import RULE_PRIORITIES,legacy_context
    return dict(version="0.38",tool_injection="程序按阶段固定调用；LLM请求不注册tools",
        shared_fact_card="S1原始输入与计算不修改；S2回溯仅追加来源明确的分子式与计算，S2-S6读取当前一致视图",
        formula_review=dict(sources=["S3","S4"],destination="S2",max_reviews=1,max_proposals=3,
            pool_sources=["upstream_proposal","rule_seed","model_review"],formal_admission_budget=3,
            coverage="已有上游提案也执行种子预核算及统一比较；独立处理各项，超预算标记budget_deferred而非排除；逐项review_records写入报告和JSON",
            trigger="程序确认基峰及至少另一个强峰在所有活动式下已计算但不匹配；或所有适用修饰单位正确但组成不平衡且无登记可行方案",
            model_task="S2固定FormulaReviewChoice，提案字段必填；一次请求，已返回内容在后续选择重试中复用",
            precheck="固定formula_review_seeds从已加载规则的中性分子式表提取种子，提供实际质量/DBE/ppm/碎片结果；最多核算8个，展示6个，每假设最多12个强峰。未覆盖种子不是化学排除",
            rules="只继承此前S3/S4实际加载的至多4个规则片段，总计至多12000字符；不注入历史答案",
            scope="两个不同强峰及工具/规则引用；追加计算后重新选择，质量失败仍保留，不自动修改实测值"),
        failure_summary=dict(stage="S6",max_model_calls=1,scope="无可交付结构时短上下文总结，失败立即程序兜底；区分历史/本轮执行与候选库存/活动选择；已知状态编号可重分类，不伪造证据。有效结构时保留正常重试"),
        structure_assembly=dict(stage="S5",scope="芳香C-H位点的hydroxy/methoxy/methyl；其他修饰保留完整SMILES路线"),
        tools=tool_inventory(TOOLS),stages=[dict(stage=s.value,model_enabled=s not in (Stage.FACTS,Stage.RETRIEVAL),
            tools=list(STAGE_TOOLS[s]),rule_priorities=list(RULE_PRIORITIES.get(s,())),
            reused_prompts=legacy_context(s)) for s in Stage],
        skills=[dict(name=name,**policy) for name,policy in sorted(SKILL_POLICY.items())],
        inactive_legacy_tools=[dict(name="evaluate_structure_hypotheses",reason="通道证据由scaffold_screen/evaluate_scaffold复用；原裸C15/全局REJECT和规则confidence没有作为最终概率迁入"),
            dict(name="match_neutral_loss",reason="由loss_batch内部批量调用"),
            dict(name="annotate_peaks",reason="旧副本工具；当前主代码使用fragment_formulas"),
            dict(name="Memory写入/update/delete",reason="未启用自动写回；只读召回复用原semantic_search_memory/search_memory/read_memory接口"),
            dict(name="web_fetch/execute/FRIGID/ICEBERG",reason="当前workflow未启用；谱库使用固定共享接口，模型无自由调用入口")])


if __name__=="__main__":
    import json
    print(json.dumps(workflow_catalog(),ensure_ascii=False,indent=2))
