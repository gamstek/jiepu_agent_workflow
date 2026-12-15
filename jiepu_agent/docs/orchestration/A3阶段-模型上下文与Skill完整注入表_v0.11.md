# 阶段—模型上下文、Tool 与 Skill 完整表（v0.11）

本表按当前代码列出全部范围，不只列示例。分清三层：程序可调用的工具、模型收到的结果、可检索的规则包。**所有模型请求的 tools 列表均未注册；模型不能直接自由调用以下工具或Skill。** 工具由节点执行，Skill正文由规则检索器提供。

“可检索”不等于“本次已注入”，有阶段、关键词、极性、实验前提和预算限制。代码中存在、原版曾提供、当前实际可用是不同状态。

## 1. 每阶段模型输入与前后置检查

|阶段|职责|模型输出Schema|模型实际收到的主要内容|模型输出后的程序检查|
|---|---|---|---|---|
|S1|事实整理|`无模型请求`|不向模型注入；固定计算结果进入事实卡|无|
|S2|分子式与加合物|`FormulaChoice`|候选质量/ppm/DBE、理论同位素、实测同位素缺失状态、碎片支持摘要、formula_program_checks、可选经验召回|模型选出候选后，由程序核对ID、程序资格及去向记录|
|R|本地谱库检索|`无模型请求`|不向模型注入；谱库状态、匹配及来源进入后续分析|无|
|S3|母核分析|`ScaffoldChoice`|活动公式、已计算峰及子式、互补候选、直接丢失、formula_loss_candidates、scaffold_screen、fragment_relationships、按公式比较摘要、谱库与可选经验|模型提出母核后，程序执行evaluate_scaffold和peak_assignment_audit；结果交S4及S6|
|S4|修饰与位置|`ModificationChoice`|S3母核及检查、组分方案、峰归属与错误、未解释强峰、修饰目录、子式/丢失/路径/互补候选、family_review_check、谱库与可选经验；重试附repair_task和上一轮实际检查|模型提出修饰后，程序执行modification_plan_check和peak_assignment_audit；结果决定补分析、S5或部分报告|
|S5|结构组装|`StructureChoice`|经过前置门控的母核定义/SMILES、修饰与位置候选、活动公式和已归属峰引用、谱库与可选经验；重试附SMILES实际计算式、元素差及验证结果|每个模型候选分别执行validate_structure；S5首次请求并不包含本轮尚未执行的校验结果，也没有重新注入完整原始峰表|
|S6|综合分析与报告|`ReportSynthesis`|各阶段结构化结果、程序裁决、program_facts、候选比较目标、关键峰与路径、覆盖与缺失项、失败尝试、谱库、去重的经验卡与来源、当前及继承规则|程序核对schema、候选/证据引用、程序事实和特定矛盾；不能替代完整化学或自然语言验证|

公共上下文还包括阶段协议、复用的原版分析提示词、允许证据ID、缺失条件和本阶段规则manifest。后置检查结果不能冒充首次请求之前已经提供的输入；它们进入下游或同节点重试。

## 2. 每阶段全部可获得范围

### S1 事实整理

程序阶段允许工具（全部）：`enumerate_formulas`、`calc_ppm`、`calc_isotope_pattern`、`fragment_formulas`、`loss_batch`、`find_complementary_ions`。

规则包候选范围（全部，仍需满足第4节条件）：无模型规则注入。

### S2 分子式与加合物

程序阶段允许工具（全部）：`formula_program_checks`、`retrieve_experience`。

规则包候选范围（全部，仍需满足第4节条件）：`flavonoid-hram-diagnostics`、`msms-decode`。

### R 本地谱库检索

程序阶段允许工具（全部）：`search_spectral_library`。

规则包候选范围（全部，仍需满足第4节条件）：无模型规则注入。

### S3 母核分析

程序阶段允许工具（全部）：`scaffold_screen`、`formula_loss_candidates`、`fragment_relationships`、`evaluate_scaffold`、`peak_assignment_audit`、`retrieve_experience`。

规则包候选范围（全部，仍需满足第4节条件）：`flavonoid-anthocyanin-ccs`、`flavonoid-c-glycoside-fragmentation`、`flavonoid-comprehensive-annotation`、`flavonoid-cring-cleavage`、`flavonoid-dart-msms`、`flavonoid-glycoside-msms`、`flavonoid-glycoside-msn`、`flavonoid-hram-diagnostics`、`flavonoid-molecular-networking`、`flavonoid-ms3-annotation`、`flavonoid-msms`、`flavonoid-pmf-msms`、`flavonoid-proanthocyanidin-gallate-esi`、`flavonoid-proanthocyanidin-msms`、`glucuronide-saponin-msn`、`isoflavone-msms`、`licorice-ddtk-profiling`、`msms-decode`、`polyphenol-class-scoring-ms2`、`prenyl-saponin-msms`。

### S4 修饰与位置

程序阶段允许工具（全部）：`family_review_check`、`modification_plan_check`、`peak_assignment_audit`、`retrieve_experience`。

规则包候选范围（全部，仍需满足第4节条件）：`flavone-methoxy-regioisomers`、`flavonoid-anthocyanin-ccs`、`flavonoid-c-glycoside-fragmentation`、`flavonoid-comprehensive-annotation`、`flavonoid-cring-cleavage`、`flavonoid-dart-msms`、`flavonoid-glycoside-isomers`、`flavonoid-glycoside-msms`、`flavonoid-glycoside-msn`、`flavonoid-hram-diagnostics`、`flavonoid-ms3-annotation`、`flavonoid-msms`、`flavonoid-pmf-msms`、`flavonoid-proanthocyanidin-gallate-esi`、`flavonoid-proanthocyanidin-msms`、`flavonoid-qsrr-rt`、`glucuronide-saponin-msn`、`isoflavone-msms`、`licorice-ddtk-profiling`、`msms-decode`、`prenyl-saponin-msms`。

### S5 结构组装

程序阶段允许工具（全部）：`validate_structure`、`retrieve_experience`。

规则包候选范围（全部，仍需满足第4节条件）：`flavone-methoxy-regioisomers`、`flavonoid-glycoside-isomers`、`flavonoid-glycoside-msms`、`flavonoid-pmf-msms`、`flavonoid-qsrr-rt`、`msms-decode`。

### S6 综合分析与报告

程序阶段允许工具（全部）：无新增化学工具调用。

规则包候选范围（全部，仍需满足第4节条件）：`flavone-methoxy-regioisomers`、`flavonoid-anthocyanin-ccs`、`flavonoid-c-glycoside-fragmentation`、`flavonoid-comprehensive-annotation`、`flavonoid-cring-cleavage`、`flavonoid-dart-msms`、`flavonoid-glycoside-isomers`、`flavonoid-glycoside-msms`、`flavonoid-glycoside-msn`、`flavonoid-hram-diagnostics`、`flavonoid-molecular-networking`、`flavonoid-ms3-annotation`、`flavonoid-msms`、`flavonoid-pmf-msms`、`flavonoid-proanthocyanidin-gallate-esi`、`flavonoid-proanthocyanidin-msms`、`flavonoid-qsrr-rt`、`glucuronide-saponin-msn`、`isoflavone-msms`、`licorice-ddtk-profiling`、`msms-decode`、`polyphenol-class-scoring-ms2`、`prenyl-saponin-msms`。

## 3. 当前全部19个注册工具

|工具|阶段权限|用途|条件/状态|结果何时提供|
|---|---|---|---|---|
|`calc_exact_mass`|无独立阶段|精确质量/DBE兼容接口|当前无阶段直接调用|已注册兼容；S1复用枚举计算值|
|`calc_isotope_pattern`|S1|理论同位素|逐个保留公式；不是实测拟合|前置计算；结果供S2|
|`calc_ppm`|S1|候选前体质量偏差|逐个保留公式|前置计算；结果供S2|
|`composition_check`|无独立阶段|元素加和|modification_plan_check内部调用|已注册内部算术，无独立阶段调用|
|`enumerate_formulas`|S1|分子式枚举|S1有受支持的声明前体/加合物|前置计算；结果供S2|
|`evaluate_scaffold`|S3|母核适用性/通用定义检查|模型已提出母核；通用SMILES检查依赖RDKit|S3模型输出后；结果供后续阶段|
|`family_review_check`|S4|人工家族反证检查|未配置有效审阅时不自动否决家族|S4模型请求前执行|
|`find_complementary_ions`|S1|互补离子搜索|当前仅声明[M+H]+|前置计算；其他离子类型记未支持|
|`formula_loss_candidates`|S3|组成差量候选|当前支持[M+H]+/[M-H]-|S3模型请求前执行|
|`formula_program_checks`|S2|公式资格与适用性|S2有事实卡公式|S2模型请求前执行|
|`fragment_formulas`|S1|碎片子式枚举|有选定峰和母式；有计算覆盖与候选预算|前置计算；S2看摘要，S3/S4看选定记录|
|`fragment_relationships`|S3|连续丢失、分支与汇合|现有质量差/组成记录；有路径预算|S3模型请求前执行|
|`loss_batch`|S1|中性丢失批量匹配|有可计算峰；内部使用原match_neutral_loss|前置计算；供S3/S4|
|`modification_plan_check`|S4|母核、修饰身份及元素平衡|已提出修饰方案；有限登记与通用定义区分|S4模型输出后；失败供重试/S6|
|`peak_assignment_audit`|S3、S4|归属引用、数值、极性和强峰覆盖|模型已有归属提案|S3/S4模型输出后；S4重试收到具体缺口|
|`retrieve_experience`|S2、S3、S4、S5|原版经验只读召回|memory_read开启；目录/索引/模型状态分别记录|S2–S5请求前；语义不足回退关键词，结果是待复核经验|
|`scaffold_screen`|S3|有限母核/修饰组合及通道参考|未覆盖明确记out_of_scope|S3模型请求前执行|
|`search_spectral_library`|R|真实本地谱库匹配|R读取已配置MSP/MGF/规范JSON/MoNA JSON；缺源不等于无匹配|R固定执行；后续模型接收结果|
|`validate_structure`|S5|RDKit结构合法性、分子式、母核及分子范围|S5已有SMILES；RDKit可用|S5模型输出后逐候选执行|

17个工具参与阶段直接调用；`peak_assignment_audit`和`retrieve_experience`跨阶段复用，不能按阶段出现次数重复统计。另2个是兼容/内部算术入口。

## 4. 全部23个Skill包与可用条件

|Skill|内容|允许阶段|极性|触发关键词/基础入口|附加前提及当前状态|
|---|---|---|---|---|---|
|`flavone-methoxy-regioisomers`|甲氧基位置异构体|S4 S5 S6|负离子|methoxy、甲氧|满足阶段/触发/极性后可检索；具体文件仍经适用性筛选|
|`flavonoid-anthocyanin-ccs`|花青素CCS|S3 S4 S6|正离子|anthocyan|需要CCS实测数据；当前主线无对应输入接口，未激活|
|`flavonoid-c-glycoside-fragmentation`|C-糖苷碎裂|S3 S4 S6|负离子|glycos、hexosyl、糖|满足阶段/触发/极性后可检索；具体文件仍经适用性筛选|
|`flavonoid-comprehensive-annotation`|黄酮综合注释|S3 S4 S6|负离子|flav、glycos|满足阶段/触发/极性后可检索；具体文件仍经适用性筛选|
|`flavonoid-cring-cleavage`|黄酮C环裂解|S3 S4 S6|负离子|flavone、isoflavone|满足阶段/触发/极性后可检索；具体文件仍经适用性筛选|
|`flavonoid-dart-msms`|黄酮DART|S3 S4 S6|正离子|flav、chalcone|输入instrument显式包含DART|
|`flavonoid-glycoside-isomers`|糖苷异构体|S4 S5 S6|负离子|glycos、hexosyl、糖|满足阶段/触发/极性后可检索；具体文件仍经适用性筛选|
|`flavonoid-glycoside-msms`|黄酮糖苷|S3 S4 S5 S6|正/负|glycos、hexosyl、pentosyl、deoxyhexosyl、糖|满足阶段/触发/极性后可检索；具体文件仍经适用性筛选|
|`flavonoid-glycoside-msn`|糖苷MSn|S3 S4 S6|正/负|glycos、hexosyl|需要已归属MSn；当前未接入，未激活|
|`flavonoid-hram-diagnostics`|黄酮高分辨诊断|S2 S3 S4 S6|正/负|flav、glycos、hexosyl|满足阶段/触发/极性后可检索；具体文件仍经适用性筛选|
|`flavonoid-molecular-networking`|分子网络|S3 S6|正/负|network|需要多谱网络；当前为单谱入口，未激活|
|`flavonoid-ms3-annotation`|黄酮MS3|S3 S4 S6|正离子|flav|需要已归属MS3；当前未接入，未激活|
|`flavonoid-msms`|黄酮通用碎裂|S3 S4 S6|正/负|flav、chalcone、hydroxy|满足阶段/触发/极性后可检索；具体文件仍经适用性筛选|
|`flavonoid-pmf-msms`|多甲氧基黄酮|S3 S4 S5 S6|正离子|methoxy、甲氧；S3另有筛表基础入口；甲基丢失证据/主题请求可触发诊断规则|满足阶段/触发/极性后可检索；具体文件仍经适用性筛选|
|`flavonoid-proanthocyanidin-gallate-esi`|原花青素/没食子酸酯ESI规则|S3 S4 S6|负离子|galloyl、gallate、没食子|满足阶段/触发/极性后可检索；具体文件仍经适用性筛选|
|`flavonoid-proanthocyanidin-msms`|原花青素MALDI规则|S3 S4 S6|负离子|proanthocyan|输入instrument显式包含MALDI|
|`flavonoid-qsrr-rt`|保留时间辅助约束|S4 S5 S6|正/负|flav|需要经校准RT参考；当前未接入，未激活|
|`glucuronide-saponin-msn`|葡萄糖醛酸/皂苷MSn|S3 S4 S6|正/负|glucuron、saponin|需要已归属MSn；当前未接入，未激活|
|`isoflavone-msms`|异黄酮|S3 S4 S6|正/负|isoflavone、异黄酮|满足阶段/触发/极性后可检索；具体文件仍经适用性筛选|
|`licorice-ddtk-profiling`|甘草相关谱图规则|S3 S4 S6|正/负|licorice、liquirit、甘草|满足阶段/触发/极性后可检索；具体文件仍经适用性筛选|
|`msms-decode`|通用质谱碎裂与解谱规则|S2 S3 S4 S5 S6|正/负|阶段基础规则|满足阶段/触发/极性后可检索；具体文件仍经适用性筛选|
|`polyphenol-class-scoring-ms2`|多酚类别通道/强度参考|S3 S6|正/负|flav、phenol、coumarin|满足阶段/触发/极性后可检索；具体文件仍经适用性筛选|
|`prenyl-saponin-msms`|异戊烯/皂苷规则|S3 S4 S6|负离子|prenyl、saponin、皂苷、异戊烯|满足阶段/触发/极性后可检索；具体文件仍经适用性筛选|

文件级例外：`flavonoid-proanthocyanidin-gallate-esi/rules/composition-mass-only.md`在S3/S4/S6由galloyl/gallate/没食子主题触发，可提供中性组成算术，不能把整个负离子诊断包跨极性使用。DART/MALDI条件来自输入声明，不代表系统独立确认了仪器。

## 5. 规则请求、注入预算与经验范围

模型在S3/S4可通过`requested_rule_topics`请求：`pmf_fragmentation`、`glycoside_fragmentation`、`galloyl_composition`、`basic_fragmentation`、`scaffold_comparison`、`position_limits`。程序检查允许主题并在后续分析中提供规则，模型不返回任意文件路径或执行代码。

每次新规则最多6文件、每文件4800字符、总正文16000字符，按完整规则段选择，不能装入的段/文件记录省略。S6额外继承最多4份上游实际使用的规则；阶段协议与原版系统分析提示词单独记录，不算作上述6文件。

经验在S2–S5按配置只读召回，S6综合已有召回结果。只读存储范围为EXPERIENCE、FAILURE_CASES、KNOWLEDGE、REFLECTION；IDENTITY、PREFERENCES、CONVERSATION未通过该只读入口自动加载。最多保留4条经验、每条正文预算2400字符，按段省略并保留来源哈希。旧答案/成功标签为待验证历史断言，不写入事实卡当真值。

## 6. 原版全部20个普通工具的迁移对照

以下以原版会话20261115195312614814的实际注册清单为准；23个Skill已在第4节全部列出，不再重复加算。

|原版工具|v0.11处理状态|
|---|---|
|`calc_exact_mass`|兼容注册；S1复用枚举质量/DBE，不独立调用|
|`calc_ppm`|S1固定调用|
|`enumerate_formulas`|S1固定调用|
|`calc_isotope_pattern`|S1固定调用|
|`find_complementary_ions`|S1条件调用，当前仅[M+H]+|
|`match_neutral_loss`|S1的loss_batch内部复用，不作为独立模型工具|
|`evaluate_structure_hypotheses`|原函数仍在；workflow以scaffold_screen/evaluate_scaffold复用部分通道计算，未迁入裸C15/全局REJECT裁决|
|`list_memory`|未注册独立入口；经验只读适配器内部扫描限定类别，不向模型全量列库|
|`read_memory`|retrieve_experience内部复用只读入口|
|`search_memory`|retrieve_experience内部复用只读入口|
|`semantic_search_memory`|retrieve_experience内部条件复用，只读索引；不可用时关键词回退|
|`write_memory`|workflow未启用自动写入|
|`write_experience_card`|workflow未启用自动写入|
|`update_memory`|workflow未启用更新|
|`delete_memory`|workflow未启用删除|
|`dispatch_sub_agents`|由LangGraph节点/条件边替代；没有自由派发入口|
|`dispatch_sub_agent_pipeline`|由LangGraph固定主线替代|
|`dispatch_sub_agent_meeting`|未提供自由会议入口；冲突由阶段分析、有界补分析和S6记录|
|`execute`|workflow未开放任意终端执行|
|`web_fetch`|workflow未开放自由联网；谱库走固定共享接口|

原版主Agent的43个入口=这20个普通工具+23个Skill；子Agent各32个入口，并非新增32种不同工具。FRIGID/ICEBERG、教材图记录检索等文档能力尚未作为完整验证分支接入，不能因为源码或文档存在就算当前可用。

## 7. 单次运行如何核对实际注入

- `model_calls.json`：每阶段request.messages中的实际系统提示词、用户payload、rules、context_manifest及经验输入。
- `tool_calls.json`：实际执行/缓存/错误、参数与结果；允许表不证明本次已经调用。
- `workflow.json`：阶段结果、尝试历史、候选去向、规则请求与经验来源。
- `context_manifest.injected_rules`、`deferred_rules`、`excluded_skills`：实际提供、预算省略和不满足条件的规则；S6另看inherited_rules。

来源代码：`macfin/orchestration/llm/context_policy.py`、`macfin/orchestration/core/real_nodes.py`、`macfin/orchestration/llm/rule_context.py`、`macfin/orchestration/reporting/reporting.py`、`macfin/orchestration/llm/experience.py`。此表只补文档，不改变当前权限、调用路径或预算。
