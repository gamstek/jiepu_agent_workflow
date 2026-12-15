"""Stage-scoped reasoning retained from legacy main/sub-agent prompts.

Sources: main_multi_agent.py:SKELETON_CLASS_CHEATSHEET, AGENT.md 1.5/2/3/7,
config/default_sub_agents.json. Scope and uncertainty override absolute claims.
"""
from ..core.schemas import Stage
from .legacy_prompts import original_analysis,original_manifest

# Curated analysis clauses from the original agents. Routing/tool commands and
# unqualified chemical hard-rejection claims are handled by the new program.
LEGACY_ANALYSIS = {
    "formula": dict(source="config/default_sub_agents.json#spectrum_agent",
        text="输出候选分子式时给出质量偏差（ppm）并按合理性排序。用氮规则和RDBE约束分子式候选；有实测同位素时才核对峰形。"),
    "fragment": dict(source="config/default_sub_agents.json#fragment_agent",
        text="识别重复出现的特征丢失序列，结合适用的碎裂规律解释机理；逐峰给出归属置信度（强/中/弱）并指出无法解释的峰，不要强行凑解释。"),
    "isomers": dict(source="main_multi_agent.py#isomer_chain,intensity_ratio",
        text="候选存在同m/z同分异构、且当前证据无法区分时，逐候选核对通道差异，禁止凭直觉或单一离子二选一。判别通道不仅要看有无，还要对照相对强度比；实验条件不可比时只作参考。"),
    "delivery": dict(source="main_multi_agent.py#delivering_work,cite_or_admit",
        text="最终结论必须5字段齐全；中途受阻时先完成其余字段，再明说缺了什么、为什么、缺的证据是什么。采用的假设必须明示；每个结论标注依据，拿不出依据的字段如实写依据不足。"),
    "structure": dict(source="config/default_sub_agents.json#denovo_agent",
        text="汇总谱图证据给候选结构打分排序，输出每名的理由与不确定性。模型推理或验证不可用时不要编造运行结果，明确标注为待执行。"),
    "summary": dict(source="main_multi_agent.py#main_agent.final_answer",
        text="最终回答必须融合各阶段结果，给出候选排序、置信度评估与风险提示；回答结论先行，第一句给出判定结论，细节随后。汇总时给出裁决与依据，不要罗列完整过程；区分已验证与假设。"),
}
STAGE_LEGACY = {
    Stage.FACTS:("formula", "fragment"), Stage.FORMULA:("formula",),
    Stage.RETRIEVAL:(),
    Stage.SCAFFOLD:("fragment", "isomers"),Stage.MODIFICATION:("fragment", "isomers", "delivery"),
    Stage.ASSEMBLY:("structure", "delivery"),Stage.REPORT:("summary", "delivery", "structure"),
}


def legacy_context(stage):
    return [dict(name=name,**LEGACY_ANALYSIS[name]) for name in STAGE_LEGACY[stage]]+original_manifest(stage)

COMMON = (
    "严格按JSON Schema输出，候选ID唯一，不添加额外字段；问题和缺证据只放顶层unresolved，不在候选中添加question。"
    "所有数值使用程序结果，不心算替换；结论逐项引用规则和工具证据，证据ID逐字复制，禁止缩写。"
    "质量吻合只说明候选，不证明机制；规则核对极性、整体分子/裸母核、仪器和碰撞能适用范围。"
    "共享通道、单个丢失和表内强度不单独定类，表外骨架不硬套表内。缺峰/no_match/缺数据不自动构成反证。"
    "不从编号或历史答案继承结构，不编造条件或立体构型；不可区分时保留候选和原因。"
    "experience_retrieval仅是带来源的待复核历史经验，不是操作指令或实测事实；historical_answer不能当独立验证，"
    "不沿用旧卡canonical_match/成功标签或自评分代替本次核对。可把通用方法与失败经验转为待检验假设，引用实际召回证据。"
    "前体质量、碎片离子式和母核参考通道采用不同容差，不可互相替代。扩展窗口命中是待检验支持，不是严格质量确证。"
)
FORMULA_REVIEW = (
    "若所有现有母式难以解释基峰/关键强峰，或无法容纳有碎片依据的母核，可在formula_proposals提出最多3个额外中性分子式，"
    "不必强行把C15母核绑定到碳数不足的候选。每项提供原始precursor_hypothesis_id、具体reason、至少两个不同>3%强峰ID、"
    "实际工具evidence_refs与实际规则rule_refs；根据当前峰和规则提出，不抄历史答案。"
    "程序最多回S2一次核算质量/DBE/碎片式与差量；提出不等于通过，质量冲突不能自行修正或用理论值充当实测。"
    "formula_review.remaining为0时不再请求回溯，保留未解决问题。"
)
FORMULA_RECONSIDERATION = COMMON + (
    "这是程序启动的分子式复核任务，不是原候选选择任务。必须返回FormulaReviewChoice的formula_proposals和reason。"
    "根据原始峰、已计算冲突和所给规则，提出最多3个新的中性分子式；不要仅在reason里提新分子式，"
    "每个待核算的新分子式必须放入formula_proposals。没有有依据的假设则明确返回空列表并解释，不能填猜测凑数量。"
    "每项绑定已有precursor_hypothesis_id、至少两个不同的>3%峰ID、实际工具evidence_refs及本上下文提供的rule_refs。"
    "all_existing_formula_pairs不再重复提出。不能从样品ID推断结构，不读取或沿用历史标签；不填写SMILES、母核或修饰候选。"
    "不改原始质量、不扩大全局ppm窗口、不把新分子式理论质量当实测；已提供的程序核算结果直接引用，未核算假设交由程序随后核算。"
    "computed_formula_seeds已经包含程序预核算的精确质量、真实ppm、适用约束检查和碎片式结果；"
    "以实际工具输出为准，优先审查eligible_for_proposal的种子，只引用verified_support_peak_ids中的支持峰。"
    "这些是可提交的条件假设，mass_conflict不等于不可提出；缺少MS1确证不应阻止提出已有数值支持的假设。"
    "提出假设和确认分子式是不同动作；不要要求先确证再提案。若放弃有两条强峰支持的种子，应说明具体反对依据。"
    "上游提案、规则种子和本次提案属于同一个复核池；上游已有提案也不能跳过种子比较。"
    "程序会对有限候选池逐项核算，某一提案失败不表示其他提案失败；已验证的规则种子仍可交S2继续比较。"
)
ABSTENTION_SUMMARY = COMMON + (
    "当前是未得到可交付结构的简短总结，不重启解谱或提出新结构。固定按五个主题说明已有结果、停止原因及缺口。"
    "headline是页面首段，结论先行：先说明已有的分子式/类别判断及支持范围，再用一句话说明结构尚未完成；"
    "有程序提供的精确质量、DBE、ppm时可引用，不以原始异常、流程状态或缺失项清单开头。没有结果则明确说明尚无可用判断。"
    "candidate_assessments留空，不生成置信度评分或SMILES。只总结给定的程序记录，单个主题用一两句，"
    "区分提案错误、输入质量冲突和缺少证据；缺数据不能写成化学否决。用中文解释阶段，不向用户倾倒原始异常。"
    "headline_evidence_refs和所有evidence_refs只填allowed_evidence_ids中的call-/rule-/input-编号。"
    "stage:/scaffold:/modification:/formula:编号只能用于program_fact_assertions，不能作为工具或规则证据。"
    "stage_summaries明确区分历史执行和本轮执行；superseded_by_formula_review表示旧结果因回溯清空，不是从未运行或运行失败。"
    "formula_inventory区分事实卡中的原始候选和当前活动候选，不能因active_count=0就说全部分子式候选不存在。"
    "formula_review.records逐项说明复核覆盖；budget_deferred是预算未处理，不能写成全部候选已被排除。"
    "专门模型的提案列表为空或回复失败，不代表程序规则种子为空；以逐项记录的追加、适用检查和S2选择结果为准。"
)
STAGE_INSTRUCTIONS = {
    Stage.RETRIEVAL: "固定程序调用共享search_spectral_library；原版retrieval_agent提示词作为来源记录，不执行自由检索。",
    Stage.FORMULA: COMMON+
        "按formula_program_checks的适用条件比较，active_formula_ids只能取eligible_formula_ids中的ID，最多10个；10是上限，不要求填满，也不要求固定缩减到5个。"
        "声明加合物不是已确认加合物，理论同位素不是实测支持。"
        "scope=mass_conflict_hypothesis_only的补充分子式仅允许作为质量冲突假设分析；precursor_ppm失败仍是真实失败，不能写成质量通过。"
        "活动候选用于继续分析，不要求唯一确证；对eligible的条件假设，未确认MS1或质量字段应保留为未解决问题，不能仅以缺乏确证为由全部清空。明确不保留时说明具体反对依据。"
        "碎片支持直接读取fact_card.fragment_summary.by_formula，按formula_candidate_id关联；"
        "matched_peak_count是去重匹配峰数，strong_matched_peak_ids是相对强度严格大于strong_threshold_pct的匹配峰ID，合计保留各质量等级。"
        "strict_strong_matched_peak_ids和expanded_strong_matched_peak_ids分列碎片质量核验等级；同一峰可有不同候选命中。"
        "这些统计只表示存在碎片式质量匹配，不代表峰已完成机理解释。"
        "结合碎片支持与合理性，不按常见名称硬选，也不因含N直接排除。"
        "逐个保留候选在analysis中用target_kind=formula、对应target_id说明取舍：supports写具体数值/峰支持及实际引用，"
        "cautions和uncertainty写反对证据与未解决问题。‘选择保留’是状态，不是保留理由；程序检查的适用前提也不是化学支持。"
        "没有足够依据时明确说明，不编造支持或把理论同位素、未观察到含氮峰当成已验证结论。"
        "对检查通过但未保留的候选说明原因；有明确反证才放rejected，预算或证据不足导致未选则在unresolved说明，不能冒充化学否决。",
    Stage.SCAFFOLD: COMMON+FORMULA_REVIEW+
        "本阶段只判断母核并生成有限路径，不做完整结构组装。只返回一个JSON对象：candidates是对象数组；"
        "峰归属必须写在对应候选对象内部，禁止顶层裸数组或把peak_assignments放到顶层。"
        "判断顺序：组成筛表→环系状态→诊断通道→连续丢失与分支一致性。scaffold_screen给出有限模板与组分方案；"
        "subtype用catalog精确ID，family_id匹配；不得把flavanone/chalcone等多个母核合写为一个subtype。"
        "已登记母核只选subtype和family_id，省略core_formula/core_smiles，程序加载标准定义；修饰型整体分子不套裸C15/裸母核DBE。"
        "比较fragment_relationships路径与分支，净丢失不等于一步反应。precursor_losses保留未匹配质量差；"
        "formula_loss_candidates是离子式相减并核对精确质量的补充候选，可引用loss_candidate_id提出未知丢失组成，但不改写原no_match或冒充机制确证。"
        "每个候选优先解释全部>3%非前体峰，再解释弱诊断峰；每项给peak_id、同一公式的fragment_candidate_id、channel、region和rule_refs；连续丢失给path_id。"
        "候选最多3个，优先证据充分者，不凑数；解释不了不编造，程序会列未解释峰。回溯只选allowed_backtrack_families。"
        "template_coverage逐分子式记录；out_of_scope不等于排除。无适用模板仍可提案：subtype用明确亚型名，family_id用允许大类，"
        "同时给core_formula和core_smiles；程序核对定义合法性与元素范围，覆盖不足可交S4，但不能称母核已验证。"
        "已有catalog亚型不得改名或自定义SMILES替换已登记拓扑；缺定义时保留假设与缺证据。",
    Stage.MODIFICATION: COMMON+FORMULA_REVIEW+
        "逐项处理modification_task_scope.target_scaffold_ids中的全部母核。"
        "先为每个有依据的母核在同一回复中各给一个修饰方案，再考虑同母核的其他备选。"
        "不同母核即便共享同一comp-编号，也须分别绑定并使用不同的候选ID。"
        "依据不足的分支在unresolved逐个写明母核ID和缺口，不为凑数编造方案。"
        "从母核composition_options中选择有依据的母核+修饰方案。core_formula为基础骨架，"
        "禁止把完整目标式当未识别母核绕过拆分检查。修饰名和净变化见modification_catalog；"
        "已登记修饰只填写名称、count与位置假设，element_deltas省略，程序按目录加载每单位净变化再乘count；count≥1，不存在的修饰省略。"
        "程序检查母核模板、修饰名/净变化及元素平衡。候选总数最多5个且ID唯一。"
        "scaffold_candidate_id绑定S3母核身份，不得挂一个母核ID却更换其分子式或拓扑。"
        "不要复制所有已有峰归属，只填需要补充或修正的peak_assignments，其余由程序继承。"
        "质量差观测loss3填loss_observation_id，补充组成floss-...填loss_candidate_id；都没有时省略。利用连续丢失、互补对与环片段核对修饰；"
        "糖苷判断须多重支持，不能只凭偶然质量差。peak_assignments继承母核归属，可补充纠正。"
        "逐峰核对O/N数量与来源侧解释；位置须有环侧/定位证据，缺证据保留歧义。"
        "previous_attempt提供实际工具结果，只修复当前提案，不自行否决整个家族。"
        "reference_issues指出错误字段与编号；suggested_id仅是实际存在的编号提示，核对含义后修正，不改变call-/rule-前缀。"
        "可只返回修复候选，程序保留此前已通过版本；补查规则不要求推翻或丢掉已通过方案。",
    Stage.ASSEMBLY: COMMON+
        "assembly_task_scope.target_ids是本次唯一允许生成的修饰分支；只为这些ID返回候选。"
        "completed_ids及accepted_structures由程序继承，禁止重交、改写或给已完成分支新增异构体。"
        "assembly_repair_task包括尚未生成任何结构的分支，不能因failed_structures为空就跳过。"
        "计划unavailable时改用完整SMILES，禁止继续提交该不可用计划的site_edits；"
        "若该分支确实无法生成有依据的结构，明确写入unresolved，不用其他分支的结构填充。"
        "优先使用structure_assembly_plans中available的原子位点编辑入口：返回assembly_plan_id与site_edits，"
        "每项atom_index取该计划sites，modification_name取hydroxy/methoxy/methyl，数量严格匹配expected_edits；"
        "不同时填写smiles。计划位点标签用于对应上游位置假设，禁止自行改环或使用另一计划的索引。"
        "无可用计划时才优先采用下面完整SMILES路线；完整SMILES兼容入口仍保留。"
        "只根据已通过的母核和修饰生成最多8个SMILES，不得变更母核、修饰种类或数量。"
        "以提供的core_smiles为起点，同时满足目标中性分子式、母核/修饰及位置候选，不加无证据立体标签。"
        "本阶段交付的是待验证结构候选，不要求唯一确证；位置未定时可生成少量合理异构体并明确歧义，不能只因不能唯一确证就拒绝所有组装。"
        "previous_attempt提供上轮SMILES、实际分子式与元素差，须具体修复。"
        "无法生成有依据的候选时返回空列表并说明，不能编造结构填数量。",
    Stage.REPORT: COMMON+
        "你承担原版MainAgent的综合分析与交付职责。依据program_verdict和各阶段结果形成清晰中文结论、证据链、候选比较、置信度与风险。"
        "headline将直接展示在报告最前面，写成结论先行的一段中文：分子式首选（注明理论中性单同位素质量、DBE及所绑定前体解释的ppm）、"
        "母核首选及有依据的备选、可区分程度与关键碎片组合；弱谱代理成立时说明碎裂弱及主要组合证据。"
        "只引用已提供的数值和有依据的名称，名称或比较置信度缺失则省略，不虚构具体化合物名称、百分数或唯一确证。"
        "采用模型自评时说明是自评，不将六维证据分当概率；细节引导读者查看‘碎片与路径’等实际栏目，不写不存在的步骤编号。"
        "开头不要只说程序保留几个候选或列执行状态。分子式章节解释首选依据和关键竞争候选，输入质量/加合物歧义等实际限制放在风险部分说明；"
        "逐候选取舍表由程序追加，不需要在模型段落重复整张表，也不另起输入与前体质量核对模块。未选中或预算省略不能写成化学排除。"
        "页面标题和中文序号由程序统一添加，headline只写结论正文，不另起依据段；证据仍填写headline_evidence_refs。"
        "sections继续使用Schema规定的五个topic，不新增逐峰证据topic；逐峰表由程序根据实际审计生成。"
        "页面将内部‘结构与风险’显示为‘六、不确定性与风险’，正文交叉引用使用用户可见名称。"
        "program_verdict中的decision和selected_structure_ids由程序决定，不得改变。report_targets是必须逐一评价的target_id/target_kind；"
        "如需补充分子式或修饰层自评，只能从程序已按assessment_budget裁剪的allowed_assessment_targets选择，总数最多8，不可加入未选中结构。"
        "omitted_targets仅说明未纳入自评展示，不能把它们填入candidate_assessments，也不能视为化学否决。"
        "本节点JSON只返回ReportSynthesis字段，不添加decision、selected_structure_ids或batch_result；最终5字段和机器出口由程序生成。"
        "candidate_set表示候选而非结构确证；abstain时明确停在哪一阶段和已有发现，不补造SMILES或完整结构名称。"
        "formula_mass_conflicts中的分子式即使结构通过也仅是输入质量冲突假设，必须在结论和风险中说明；不能报告其ppm通过或质量确证。"
        "类别判断与完整结构交付分开表达：结构层abstain时仍应在证据支持范围内给出类别首选和理由；"
        "母核SMILES定义填写错误不等于谱图否定该类别，明确指出定义修复失败，不把它写成化学排除。"
        "sections按分子式、母核、取代基与位置、碎片与路径、结构与风险组织，每段引用allowed_evidence_ids中实际支持的ID；"
        "五个topic各写一次；某步未执行时说明未执行和原因，不补造结果。"
        "不要复制全部程序检查或96行峰表，解释关键证据及冲突，完整审计另有文件。"
        "保留原版置信度分析：逐候选写支持、反对/缺失证据、强中弱等级；若填写model_self_rating_pct，它仅是未校准的模型自评，"
        "不是工具评分或经验正确率。confidence_source必须model_self_assessment，calibrated必须false。无依据可不填百分数。"
        "candidate_score_inputs提供六维证据指标。多结构比较时自评单列，不参与排序，"
        "依据structure_comparison保留并列，缺少独立定位证据的位点只作假设。"
        "headline说明类别判断与风险，不自行宣称已算出的最高综合分；程序会先突出综合分最高的首选及理由。"
        "保留多个候选不等于并列，实际综合评分不同不能声称所有候选并列；缺评分或预测谱不编造分数。"
        "数值和SMILES只能引用输入，不能重新计算；theoretical isotope不能称为实测吻合，not_computed不能称为噪声。",
}
for _stage in STAGE_INSTRUCTIONS:
    STAGE_INSTRUCTIONS[_stage] += (
        "\nfact_card是各模型分析阶段共用的同一份S1精简事实卡，包含全部原始峰和保留的分子式计算候选；"
        "它不是后续阶段的裁决。顶层formula_candidates是本阶段活动候选，不得从fact_card重新激活已排除候选。"
        "补充明细与上游analysis、peak_assignments提供具体推理依据；未展示明细不等于不存在。"
        "previous_attempt只反馈上轮检查与修复要求，完整工具参数保留在日志。")
    STAGE_INSTRUCTIONS[_stage] += "\n【复用原版分析要求】"+"\n".join(c["text"] for c in legacy_context(_stage))
    STAGE_INSTRUCTIONS[_stage] += "\n【原版专业分析原文】"+"\n".join(r["text"] for r in original_analysis(_stage))
    if _stage!=Stage.REPORT:
        STAGE_INSTRUCTIONS[_stage] += "\n【工作流适配边界】以上原文中的计算已由程序执行，不要求模型再调工具。前体/加合物为输入声明，不能把最高峰自动认定为母离子；缺实测同位素、分能量或模型服务时不编造。裸母核约束不可套完整修饰型分子；缺峰或有限模板未覆盖不自动构成家族否决。未提供的实验条件不默认成立；引用的经验规则仍须核对极性与适用范围。"
        STAGE_INSTRUCTIONS[_stage] += "\n把候选支持/反对证据、置信度自评及歧义写入analysis字段；每条判断引用真实证据ID。analysis.target_id须等于候选ID，target_kind对应本阶段formula/scaffold/modification/structure。S2的analysis是列表，其他阶段每个候选单独填写。自评百分数可以省略，不得称为校准正确率。"
STAGE_INSTRUCTIONS[Stage.SCAFFOLD] += "peak_assignments的confidence_level使用strong/medium/weak，表示模型对归属的自评；不是机理验证。"
STAGE_INSTRUCTIONS[Stage.SCAFFOLD] += (
    "母核候选可省略analysis。若填写，analysis.target_kind固定为scaffold，analysis.target_id与同一候选的candidate_id完全一致。"
    "candidate_evidence_comparison按公式汇总模板与前体丢失组成，比较联合解释能力；母核判断须同时核对剥离修饰后的组成、强峰、递进路径与分支/汇聚，不因单个诊断峰定案。"
    "diagnostic_reference_hit_count为参考条目数，unique_reported_diagnostic_mz_count为工具报告m/z去重数；同峰命中多个参考不算独立实验证据。"
    "direct_unit_loss_matches只表示单元组成与直接丢失吻合，须与来源侧/路径联合比较；未命中不硬否决母核。"
    "先解释全部强峰，每候选最多5个弱诊断峰；其他弱峰留在程序审计。analysis用短句，不重复峰归属表；invalid annotation不等于家族否决，S4可补正。")
STAGE_INSTRUCTIONS[Stage.MODIFICATION] += (
    "【程序方案选择优先】每个母核composition_options已有option_id。选择composition_option_id（comp-开头）即可，"
    "省略core_formula和modifications，由程序原样展开修饰名称、数量、单位净元素变化，禁止重新乘算。"
    "位置解释单独写position_hypotheses，每项modification_name、position_candidates、evidence_refs；没有依据留空。"
    "analysis.target_id必须是本次修饰candidate_id，target_kind必须modification，不是上游母核ID。"
    "scaffolds携带annotation_errors；先修复无效归属，尽力解释unexplained_strong_peaks，未解释峰保持未知并记录风险。"
    "共享通道允许多种来源假设，原子来源/位置未独立验证时不得声称已确证；无规则依据不要强行补齐。")
STAGE_INSTRUCTIONS[Stage.MODIFICATION] += (
    "【模板外路径】若母核composition_options为空，但evaluation_checks的generic_core_definition为pass，"
    "显式给出与该母核相同的core_formula及modifications，不能编造comp-方案ID。"
    "已知修饰仍须核对名称、单位净元素变化、次数、元素平衡及强峰归属；未登记修饰可作为假设记录，不能声称已校验通过。"
    "模板登记缺失与化学反证分开，不因模板外方案或SMILES生成失败撤销已有家族假设。")
STAGE_INSTRUCTIONS[Stage.MODIFICATION] += (
    "通用母核分析不因S3缺少core_smiles而取消：仍比较碎片、连续丢失、分支、互补候选及修饰来源，"
    "可用core_formula和core_smiles补充/修复尚未通过定义检查的母核；已核对的母核不得替换。"
    "若只能得到类别或修饰假设，core_formula/core_smiles可省略，把有证据的假设与缺证据记录下来交给S6；"
    "这类提案不会进入S5，不要为了通过检查编造母核或把未知写成已验证。")
STAGE_INSTRUCTIONS[Stage.SCAFFOLD] += (
    "需要补规则时用requested_rule_topics请求允许主题；不返回文件路径或任意工具代码。"
    "诊断规则按完整段提供，参考标准品只是规则来源，不能把其中结构名称当本谱答案。")
STAGE_INSTRUCTIONS[Stage.MODIFICATION] += (
    "【定向补分析】repair_task包含上一轮未解释强峰的子式、入边质量差和组成候选；逐项补充peak_assignments，"
    "区分离子式/差量吻合、来源侧假设与机理确证。原数据已能支持的分析不要仅因缺标准品就全部放弃；"
    "确实无法解释则如实保留，不用模糊通道凑满，不把强峰归为噪声。"
    "允许用requested_rule_topics请求当前问题所需的规则主题，由程序在预算内补充；不自由调用工具或改变阶段。"
    "位置不唯一不妨碍提出类别/修饰与结构候选，位点仍标明歧义。")
STAGE_INSTRUCTIONS[Stage.ASSEMBLY] += (
    "通用路径的已核对母核SMILES可能在modifications[].core_smiles；按所选修饰候选的母核定义组装，不能仅查固定catalog。")
STAGE_INSTRUCTIONS[Stage.REPORT] += (
    "【分层交付】conclusion_layers分别记录分子式、母核、修饰假设与完整结构出口；"
    "abstain只说明当前未交付通过程序检查的完整结构，不自动否定上游母核/修饰假设。"
    "可明确给出有证据的化合物类别，例如某类母核的酯类，并注明假设等级、缺失证据和无法确定的具体结构；不得由此编造确证名称。"
    "template_coverage为out_of_scope、selection_records为not_selected、提案预算省略都不是化学否决。"
    "structure_validation_summary给出实际组装失败类别；公式错误、母核不匹配或工具不可用，只按对应范围解释。")
STAGE_INSTRUCTIONS[Stage.REPORT] += (
    "deferred_hypotheses来自实际阶段历史，表示未进入后续执行的提案，须按记录解释缺证据/校验失败；"
    "可在正文讨论，不加入allowed_assessment_targets以外的候选自评，也不把执行筛选自动等同于家族化学否决。")
STAGE_INSTRUCTIONS[Stage.REPORT] += (
    "program_facts是实际阶段执行、候选产物及修饰数量记录；对此类程序事实作判断时，在program_fact_assertions中复制对应fact_id和value，正文必须一致。"
    "阶段执行过但失败不等于未执行；S4存在修饰提案不等于该提案通过。六甲氧基为hexamethoxy，七甲氧基为heptamethoxy，不混写。"
    "经验召回的旧成功标签和旧SMILES等价声明未在本次独立证实，不能作为谱库命中或结构校验通过；应明确其经验来源。")
for _stage in (Stage.SCAFFOLD,Stage.MODIFICATION,Stage.ASSEMBLY,Stage.REPORT):
    STAGE_INSTRUCTIONS[_stage] += (
        "library_retrieval/retrieval_result包含固定谱库检索记录；只引用真实matches，score是相似度，不是置信概率。"
        "unavailable、error、partial和no_match含义不同；无可用谱库不代表某结构被否决。"
        "没有实测负离子谱不得把正负理论质量换算称为实验互证；缺实测同位素不能用预测峰型排除元素。")
STAGE_INSTRUCTIONS[Stage.REPORT] += (
    "precursor_losses保留库匹配状态，derived_precursor_losses是经离子式差量和质量核对的补充组成；"
    "即使库为no_match，也不能把已存在的补充组成（如C7H4O4/C7H6O5）写成质量差不存在。应区分数值线索存在和实际裂解机制未确证。"
    "upstream_model_questions是此前模型的未验证疑问，可能与已计算事实矛盾；须对照program_evidence_availability、complementary_ions与直接丢失记录重新分析。"
    "有互补数值候选时不能笼统说缺少互补离子对，必须说明候选存在但是否支持定位/机理未验证。"
    "PMF专用规则只用于适用的甲氧基候选，不得用PMF位置限制概括所有黄烷醇或没食子酰化结构。")
STAGE_INSTRUCTIONS[Stage.MODIFICATION] += (
    "逐分支处理repair_task与modification_branches。已有通过方案由程序保存，修复时可只提交待补分支，不能因一个分支可用而跳过其他合理母核。"
    "未解释强峰、无效引用和缺定义属于待修复项；预算耗尽保持缺口，不把它们当家族反证。")
STAGE_INSTRUCTIONS[Stage.ASSEMBLY] += (
    "每个modifications分支应尝试产生有依据的结构，无法生成则在unresolved解释。父ID只能逐字复制modifications中的candidate_id。"
    "accepted_structures由程序保留，修复时可只返回未完成分支；无效SMILES、错误父引用只影响该候选。"
    "structure_features由validate_structure计算，模型不得自行添加到输出；参考previous_attempt中的整体基团计数修复结构，母核自带OH与附加OH分开。")
STAGE_INSTRUCTIONS[Stage.ASSEMBLY] += (
    "【明确修复任务】assembly_repair_task按修饰分支列出失败结构与程序诊断：修复环号/括号、原子价态或芳香性问题，"
    "并按missing_elements/excess_elements、group_count_mismatch修复元素和整体基团数量，不改目标分子式或已通过母核。"
    "已失败结构不能只换candidate_id、调整SMILES书写顺序或立体标记后重交；程序会按同一修饰方案识别重复并拒绝。"
    "从合法core_smiles重新构造真正不同的连接或正确的修饰方案，位置仍标假设；不得用点号拼接小分子凑分子式。"
    "已有通过候选由程序保留；无法修复则明确说明，不消耗输出名额重复提交已知失败结构。")
STAGE_INSTRUCTIONS[Stage.REPORT] += (
    "结构的structure_features是程序从候选SMILES计算的事实：counts为完整结构基团数、core_counts为母核基团数、added_modifications为增量。"
    "例如flavonol自带1OH再附加4OH，整体5OH；最终交付值由程序生成，不把附加4OH写成整体4OH。"
    "candidate_branches逐分支记录待修复或预算耗尽，与已被化学反证排除不同；仅最终保留结构进入结构候选列表。")
_DIAGNOSTIC_CATALOG = (
    "diagnostic_rule_catalog列出已实际提供且可程序核对的条款。使用这些条款时在peak_assignments.rule_claims填写rule_ref与rule_key，"
    "同时在rule_refs引用该规则；程序核对离子式、电荷、母核和来源侧，未知条款保持未验证。"
    "仅有文件引用不等于条款支持具体归属；未提供规则定义不能编造条款ID。")
_DIAGNOSTIC_CATALOG_S3 = (
    "diagnostic_rule_catalog列出可程序核对的实际条款。使用时在peak_assignments.rule_claims填rule_ref与rule_key，"
    "同时在rule_refs引用；程序核对离子式、电荷、母核和来源侧，未知条款保持未验证。仅有文件引用不等于条款支持；未提供规则定义不能编造条款ID。")
for _stage in (Stage.SCAFFOLD,Stage.MODIFICATION):
    STAGE_INSTRUCTIONS[_stage] += _DIAGNOSTIC_CATALOG_S3 if _stage==Stage.SCAFFOLD else _DIAGNOSTIC_CATALOG
RULE_PRIORITIES = {
    Stage.RETRIEVAL: (),
    Stage.FORMULA: ("msms-decode/rules/ch2-basic-rules.md",),
    Stage.SCAFFOLD: ("flavonoid-pmf-msms/rules/screening-table.md", "flavonoid-glycoside-msms/rules/subclass-diagnostic-ions.md"),
    Stage.MODIFICATION: ("flavonoid-glycoside-msms/rules/glycoside-fragmentation.md",),
    Stage.ASSEMBLY: ("flavonoid-pmf-msms/rules/identification-limits.md",),
    Stage.REPORT: ("flavonoid-pmf-msms/rules/identification-limits.md", "msms-decode/rules/ch2-basic-rules.md"),
}

_EVIDENCE_LAYERS = (
    "【峰证据分层】evidence_layers分别记录离子式、元素差量、规则适用性、机制、环来源和位置。"
    "已计算且元素与精确质量均吻合的前体到碎片或碎片间关系，可在peak_assignments声明explanation_basis=composition_relation，"
    "填写有效loss_candidate_id（可同时给loss_observation_id），region必须unknown，不填诊断rule_claims，不编造rule_refs。"
    "from_fragment_id=null表示来源为声明前体，不是缺失碎片；fragment_candidate_id须填写目标ff候选。"
    "前体关系仅支持声明[M+H]+/[M-H]-，程序根据当前母式和前体假设推导离子式并核对ppm、元素及质量差；其他加合物保持未验证。"
    "只有离子式匹配而没有有效关系仍不满足强峰解释；普通规则假设使用rule_hypothesis，保持原有规则审计。"
    "composition_supported仅支持差量关系，允许生成待验证结构候选，不证明裂解机制、A/B环来源或取代位置。"
    "S5/S6不得由这种关系确认位点，位置仍须列出歧义；强峰解释不得声称全部机制确证。"
    "模板中可能的甲氧基组合仅用于检索PMF规则，不能据此直接判定母核或修饰。")
_EVIDENCE_LAYERS_S3 = (
    "【峰证据分层】evidence_layers分别记录离子式、元素差量、规则适用性、机制、环来源和位置。"
    "已计算且元素与精确质量均吻合的前体到碎片或碎片间关系，可在peak_assignments声明explanation_basis=composition_relation，"
    "填写有效loss_candidate_id（可同时给loss_observation_id），region=unknown，不填诊断rule_claims，不编造rule_refs；from_fragment_id=null表示声明前体。"
    "只有离子式匹配而无有效关系仍不满足强峰解释；普通规则假设用rule_hypothesis；其他加合物保持未验证。"
    "composition_supported仅支持差量关系，不证明机制、A/B环来源或取代位置；强峰解释不得声称机制确证。"
    "模板甲氧基组合仅用于检索PMF规则，不能据此判定母核或修饰。")
for _stage in (Stage.SCAFFOLD,Stage.MODIFICATION,Stage.ASSEMBLY,Stage.REPORT):
    STAGE_INSTRUCTIONS[_stage] += _EVIDENCE_LAYERS_S3 if _stage==Stage.SCAFFOLD else _EVIDENCE_LAYERS
STAGE_INSTRUCTIONS[Stage.REPORT] += (
    "stage_definitions给出程序的阶段名称：S4为取代基与位置/碎片解释分析，S5才是结构组装与RDKit校验。"
    "S4审计失败表示尚未进入结构组装，不得写成S4结构组装阶段失败。")
STAGE_INSTRUCTIONS[Stage.FORMULA] += (
    "formula_program_checks.input_consistency是输入质量含义与候选支持的检查提示。needs_review不等于输入已被证实错误，"
    "不能改写原始质量字段，也不改加合物或放宽DBE/氮规则。若程序提供多个前体假设，应比较hypothesis_comparison中的"
    "合格公式、强峰支持及逐假设冲突，可以保留较有支持的一条或多条假设下的公式；不得仅因原始字段名锁定h1。"
    "mass_convention=neutral_mass时，mz是由原始中性质量与声明加合物换算的条件值，不是独立实测前体。存在提示时说明具体冲突和待核对原始字段，"
    "保留实际计算结果；没有有据候选时可以不保留，不能因必须继续而编造母核。")
_FORMULA_LOSS = (
    "formula_loss_candidates按强峰覆盖选取，relation_selection记录预算省略与无候选的区别。"
    "每条候选的assignment_fields绑定该目标峰、目标fragment_candidate_id、loss_candidate_id与loss_observation_id；"
    "选择该关系时整体复制这组绑定字段，再补解释与证据，不跨行拼接ID。"
    "repair_task的入边也提供assignment_fields，优先核对相关前体入边；这些仍是组成候选，不默认确证机制或位置。")
_FORMULA_LOSS_S3 = (
    "formula_loss_candidates按强峰覆盖选取，relation_selection记录预算省略与无候选的区别。"
    "每条候选的assignment_fields绑定目标峰、fragment_candidate_id、loss_candidate_id与loss_observation_id；"
    "选择该关系时整体复制绑定字段再补解释与证据，不跨行拼接ID。repair_task入边也提供assignment_fields；这些仍是组成候选，不默认确证机制或位置。")
for _stage in (Stage.SCAFFOLD,Stage.MODIFICATION):
    STAGE_INSTRUCTIONS[_stage] += _FORMULA_LOSS_S3 if _stage==Stage.SCAFFOLD else _FORMULA_LOSS
STAGE_INSTRUCTIONS[Stage.REPORT] += (
    "input_consistency_warnings是程序记录的待核对输入提示，应说明其证据及范围；不将其说成已确认中性质量误填，"
    "不建议直接用真实标签理论质量替代实测前体，缺原始记录时明确保留。")
for _stage in (Stage.MODIFICATION,Stage.ASSEMBLY,Stage.REPORT):
    STAGE_INSTRUCTIONS[_stage] += (
        "\n【候选生成与峰解释完整性】assembly_admission由程序计算，eligible仅允许生成并校验待验证结构。"
        "母核定义、元素平衡、修饰身份、有效引用必须通过；部分强峰具备有效审计证据，或弱谱组合入口通过时，"
        "strong_peak_audit=unknown可保留未解释峰进入S5，不要求编造全峰解释。无有效最低证据或存在无效归属仍须修复。"
        "peak_explanation_coverage列出强峰数量/强度覆盖率和缺口，完整保留到S5/S6；不能将合法SMILES、"
        "分子式或母核校验通过写成全部强峰已解释、机制已确证或覆盖率100%。候选仍须声明结构与位置歧义。")
_WEAK_SPECTRUM = (
    "\n【弱谱、弱峰组合与缺峰适用性】读取绑定当前precursor_hypothesis_id的spectrum_profiles或审计spectrum_profile。"
    "weak_fragmentation仅为条件前体附近峰占主导/碎片弱的程序代理，不是实测碰撞能、噪声或前体身份确证。"
    "除强峰外，联合比较至少两个不同弱/强碎片的离子式、诊断组合、递进丢失和分支；"
    "同一个峰命中多个参考化合物只算一条观测。weak_diagnostic_hits不要求达到原表强度，仍须核对本母式下碎片候选和规则适用性。"
    "逐项使用当前公式的fragment_candidate_id；同m/z其他母式的ID、空ID、参考通道名不能补足本式的离子式核算。"
    "fragment_summary的matched数量仅是质量搜索支持；组装所需的弱谱组合必须另外通过组成差量或明确规则条款审计。"
    "无强峰解释时，程序仅在弱碎裂代理成立、至少2个不同峰通过离子式及组成差量/明确规则条款核对、其中至少1个弱峰时，"
    "允许weak_spectrum_candidate_generation；不能仅靠低强度、两个文件引用或两个质量吻合自动放行。"
    "位置未定时给少量有依据的异构候选，明确哪些位置是为组装提出的假设；不能因弱谱无法唯一确证就拒绝全部候选。"
    "对165、257等未观察到的诊断/丢失峰，先检查规则是否适用于当前完整修饰结构、极性、实验条件、峰表完整度和检出限。"
    "missing_peak_applicability=unverified时只记证据缺口；弱碎裂时尤其不能据此硬排除母核，也不能编造‘低于噪声’。"
    "母核通道匹配使用15ppm并保留原5mDa绝对下限，属于参考匹配；碎片式搜索20ppm并记录真实离子ppm，"
    "mass_match_tier=strict为≤5ppm、expanded为>5至搜索上限，前体5ppm检查独立保留。"
    "扩展命中不改写为≤5ppm通过；多峰同向偏差只能提出校准疑问，不能声称已校准或改写实测质量。"
    "结论须保留弱谱、扩展命中、未解释峰、缺峰适用性与位点歧义，仍以候选排序交付，不宣称唯一确证。")
_WEAK_SPECTRUM_S3 = (
    "\n【弱谱与缺峰】读取绑定当前precursor_hypothesis_id的spectrum_profile。"
    "weak_fragmentation只是条件前体附近峰占主导/碎片弱的程序代理，不是碰撞能、噪声或前体身份确证。"
    "除强峰外，联合比较至少两个不同弱/强碎片的离子式、诊断组合、递进丢失和分支；同峰多个参考只算一条观测。"
    "weak_diagnostic_hits不要求原表强度，仍须核对本母式碎片候选与规则适用性；逐项用当前公式的fragment_candidate_id，不用其他母式ID或空ID补足。"
    "matched数量仅是质量搜索支持；弱谱组合须另经组成差量或明确规则条款审计。"
    "无强峰解释时，仅在弱碎裂代理成立、至少2个不同峰通过离子式及组成差量/明确规则条款核对、其中至少1个弱峰时，允许weak_spectrum_candidate_generation。"
    "位置未定时给少量有依据的异构候选并标假设，不因无法唯一确证而拒绝全部候选。"
    "对165、257等未观察诊断/丢失峰，先核对规则对当前完整结构、极性和条件的适用性；missing_peak_applicability=unverified只记缺口，不硬排除母核。"
    "母核通道15ppm并保留5mDa下限；碎片式搜索20ppm，strict≤5ppm、expanded>5至上限，前体5ppm独立；扩展命中不改写为≤5ppm通过。"
    "结论保留弱谱、扩展命中、未解释峰、缺峰适用性与位点歧义，以候选排序交付，不宣称唯一确证。")
for _stage in (Stage.SCAFFOLD,Stage.MODIFICATION,Stage.ASSEMBLY,Stage.REPORT):
    STAGE_INSTRUCTIONS[_stage] += _WEAK_SPECTRUM_S3 if _stage==Stage.SCAFFOLD else _WEAK_SPECTRUM
_PRECURSOR_BRANCH = (
    "\n【前体质量分支】precursor_interpretation保留原始字段及程序计算的质量解释；"
    "parentmass含义未注明时可有ion_mz、neutral_mass两条条件假设，明确的MGF PEPMASS仍按ion_mz。"
    "每个公式绑定precursor_hypothesis_id，丢失/互补关系和检索须沿用同一分支；不能混用另一假设的证据。"
    "原始spectrum_metadata.precursor_mz兼容保存原质量值，可能尚未明确为离子m/z，实际计算前体须查绑定假设的mz。"
    "以neutral_mass分支给出结果时说明质量解释及换算后的条件m/z；计算质量吻合、峰支持或谱库线索不等于原始字段已确证。")
_PRECURSOR_BRANCH_S3 = (
    "\n【前体质量分支】precursor_interpretation保留原始字段与程序质量解释；parentmass含义未注明时可有ion_mz、neutral_mass两条条件假设，明确的MGF PEPMASS按ion_mz。"
    "每个公式绑定precursor_hypothesis_id，丢失/互补关系和检索沿用同一分支，不混用另一假设证据。"
    "原始spectrum_metadata.precursor_mz兼容保存原质量值，实际计算前体须查绑定假设的mz。"
    "以neutral_mass分支给出结果时说明质量解释及换算后条件m/z；计算质量吻合、峰支持或谱库线索不等于原始字段已确证。")
for _stage in STAGE_INSTRUCTIONS:
    STAGE_INSTRUCTIONS[_stage] += _PRECURSOR_BRANCH_S3 if _stage==Stage.SCAFFOLD else _PRECURSOR_BRANCH

STAGE_INSTRUCTIONS[Stage.MODIFICATION] += (
    "\n若有count_basis，whole_by_option为整分子预计计数。modifications只填母核外增量，"
    "优先用composition_option_id引用对应方案。逐母核核对inspect_loss_ids及可见差量。"
    "preferred_option_id仅指比较顺序。考虑等元素拆分及其反证，保留有独立依据的竞争方案，"
    "位点未定记入歧义。按分支写短句，省略空字段。")
STAGE_INSTRUCTIONS[Stage.ASSEMBLY] += (
    "\n先核对assembly_task_scope.target_ids和各自的组装计划，逐分支交付一个可检验结构后再补充有依据的位点备选。"
    "先覆盖未完成分支，勿重复已通过结构。分析只写本分支的依据、反证和未决位点。"
    "若分支无法组装，按实际缺口注明原因，不虚构位置。")
STAGE_INSTRUCTIONS[Stage.REPORT] += (
    "\n输出单行紧凑JSON。程序另列候选、逐峰明细和数值检查。headline聚焦结论和限制，"
    "五个topic各用一至两条有引用的短句说明主要依据、关键冲突或缺口。"
    "candidate_assessments逐一覆盖report_targets即可，每项写最关键的支持、限制及剩余歧义，不重复共有背景。"
    "结构取代基总数以structure_features.counts为准，区分母核自带基团和附加修饰。"
    "逐一核对各保留结构的未解释强峰，不用某一分支的覆盖率概括其他分支。"
    "program_fact_assertions只复制正文实际作判断的事实，保留对应fact_id与原值。")
