# 解谱主线 · LangGraph 版（v0.38）

2026-12-15　[总技术方案](../分析报告/技术方案/解谱工作流总技术方案20261215.md) · [评测汇总报告](../分析报告/评测报告/解谱工作流评测汇总报告20261215.md) · [旧入口与 Skill 迁移清单](../分析报告/技术方案/Legacy代码与Skill迁移更新报告20261215.md)

从 MS/MS 谱图推断分子式、母核、取代基及候选结构。采用 **固定阶段编排＋程序工具核算＋阶段内模型分析**，复用原版解谱提示词、Skill 与工具接口。

```text
S1 事实整理 → S2 分子式与加合物 → R 谱库检索
→ S3 母核 → S4 取代基与位置 → S5 组装与校验 → S6 校验报告
```

LangGraph 管理节点、条件跳转、检查点与暂停恢复；项目代码管理事实卡、工具调用、候选检查及重试/回溯条件。模型在 S2–S6 分析，S1 与 R 为程序节点。

## 目录结构

```text
jiepu_agent/
├── main_workflow_web.py         # 新版 Web 入口
├── requirements-workflow.txt    # 新版运行依赖
├── config/                     # 模型与评分配置
├── macfin/
│   ├── orchestration/
│   │   ├── core/               # 工作流、契约、状态、恢复、CLI 与 Studio 入口
│   │   ├── llm/                # 模型调用、阶段协议、上下文与回复修复
│   │   ├── spectrum/           # 谱图解析、S1 计算、碎片路径与 S2 分子式复核
│   │   ├── scaffold/           # S3 母核证据、候选与预算
│   │   ├── kg/                 # 图谱检索、规则登记和执行
│   │   ├── assembly/           # S4 计数与 S5 结构组装
│   │   ├── scoring/            # S6 证据比较、评分与排序
│   │   └── reporting/          # 报告、证据展示与预测导出
│   ├── tools/                  # 共用化学计算与检索工具
│   ├── evaluation/             # 离线指标统计
│   └── web/                    # Web API 与 static_dev 前端扩展
├── skills/                     # 领域规则
├── memory/                     # 历史经验，默认只读召回
├── docs/orchestration/          # 设计、交接与历史修改说明
└── result/                     # 会话、运行记录和报告
```

## 离线检查

在 `jiepu_agent/` 目录下使用同一个 Python 环境安装依赖并运行测试。检索测试需要 SciPy，已列入 `requirements-retrieval.txt`。

```bash
python -m pip install -r requirements-workflow.txt -r requirements-retrieval.txt pytest
python -B -m macfin.orchestration.core.run --graph
python -B -m pytest -p no:cacheprovider -q -rs tests
node tests/orchestration/workflow_record_utils_test.cjs
```

图导出和离线测试无需模型密钥。最后一行单独使用 Node.js 检查前端记录导入。拆包后，命令行入口为 `macfin.orchestration.core.run`，Studio 工厂路径见 [langgraph.json](langgraph.json)。原运行的恢复指纹包含源码路径，恢复旧检查点时需使用创建它的代码版本与配置。

## 运行

在 jiepu_agent 目录激活 Python 环境后安装依赖：

```bash
python -m pip install -r requirements-workflow.txt
```

在 `jiepu_agent/.env` 设置 `DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL`、`DEEPSEEK_API_KEY`。三个值使用同一服务商的配置。`DEEPSEEK_*` 是通用接入变量，指向 Ollama 时可以运行本地模型。已经设置的进程环境变量优先，其次是 `.env`，最后是 `config/default.py`。

S3 默认使用 `WORKFLOW_S3_CONTEXT_MODE=evidence_first`。`WORKFLOW_S3_MAX_INPUT_TOKENS` 与 `WORKFLOW_S3_TOTAL_INPUT_TOKENS` 的默认值均为 `120000`。累计预算包含本次运行的 S3 补查、重试、回溯和格式修复。配置 `WORKFLOW_S3_CONTEXT_WINDOW` 可以把部署的可用上下文窗口也纳入检查，程序会扣除本次输出配额。

如有与实际模型匹配的 `tokenizer.json`，把它的本地路径填入 `WORKFLOW_S3_TOKENIZER_FILE`。默认用 UTF-8 字节数保守估计字节级 tokenizer 的用量，两种方式都预留消息包装开销。`model_calls.json` 中的 `input_budget` 记录发送前估算，`usage.prompt_tokens` 记录服务返回的输入用量。预算不足时记录 `input_budget_exceeded`，此前审核通过的候选仍可进入下一阶段。

旧配置 `compact` 和 `retrieve` 已停用。需要候选比较和局部补查时使用 `evidence_first`。变更配置后重启服务并新建运行。

`legacy` 保留原始完整对照路径。`WORKFLOW_S3_CONTEXT_MODE=legacy_table` 对完整输入复用列名和相同值，发送前验证逐项还原，记录 `scaffold_context_encoding`。显式 `legacy_table` 也执行单次、累计和上下文预算检查。未配置分词器时，字节估算可能更早触发降级。

模型输入中的本地路径在字符统计、分词和回放键生成前转换为文件名，有来源摘要时附 12 位 SHA-256 前缀。原始来源路径留在本地 `tool_calls.json` 与 `workflow.json`。该投影只处理文件位置，不保证文件名或自由文本已经匿名化。

完整复核在移除可选材料后仍超限时先试无损编码。单分支且观测与严格关系一一对应时，可合并边和观测，复用匹配峰区间、修饰配方与诊断表。仅在完整解码逐字段一致、计入说明后输入确实更小时采用。仍超限则依次尝试两级投影。L1 把未受保护的低于 1% 的峰折入 `other_peaks`。L2 在此基础上保留主前体的详细关系，次前体保留强峰、直接差量、必要路径与条款引用，按分支记录省略量。优先选已确认的活动前体，否则取输入中的首个活动前体。模型只能引用实际可见的归属编号。完整事实账本保留在本地。

`model_calls.json` 的 `budget_degradation` 记录超限时的原估算、上限和处理结果，`lossless` 表示完整可还原，`applied` 记录所选级别，`exhausted` 表示仍超限、未发送。无可安全折叠项、累计额度已用尽等情况仍可拒发。短包和局部补查不使用这两级投影。

`evidence_first` 从完整诊断记录和事实卡按分子式、前体、峰及亚型组织证据。元素超额阻断对应的登记组合，缺模板的组合和活动分子式保留待核验。短包逐峰提供有登记组成方案的分支的严格关系。影响当前排序的证据缺口会触发 `legacy_table` 全量回退，例如有已绑定的区分证据指向竞争亚型而该亚型的诊断来源缺失。短包和回退包共享可精确复原的重复值，保留原始编号、适用条件与例外。两条路径均检查 S3 单次、累计及上下文额度。超限时登记待核验组合，可在 `workflow.json` 的 `pending_candidates` 和审计报告中查阅。`model_calls.json` 的 `scaffold_evidence_preflight` 记录回退原因、涉及排序的证据缺口和待核验分支。

`WORKFLOW_S3_CANDIDATE_MATRIX` 在 `evidence_first` 下默认开启。至少两个可用登记亚型属于同一分子式和前体时，先展示 `candidate_evidence_matrix`。模型先读共享组成和参考命中，再按候选对比较支持范围、跨类参考、实验条件与例外。未列出的单元格为未知。程序不依据行数赋分、淘汰或重排。模板缺口继续通过原有待核验流程传递。只修引用时跳过矩阵。

候选展示按状态、同分支严格强参考峰数降序、亚型名称排列。沿用项目强峰口径，强度须大于 3% 且离前体超过 0.005 Da。显式相对损失还要匹配同支严格前体差量。`weak_reference_peak_count` 不参与排序。低于 1% 且缺少同支严格差量或适用条款的孤立参考差异只在 `weak_reference_only` 记峰号。仅在配平完整、修饰已知且全部方案均无甲基和甲氧基时过滤显式 −CH3 参考，`scaffold_evidence_preflight.composition_inapplicable` 保留原因和来源。

相对通道核验随候选矩阵默认开启（`WORKFLOW_S3_RELATIVE_CHANNELS=true`），无需额外设置。程序在 `relative_channels` 中对照本谱前体差量、各参考表的通道及同一参考物的多峰命中。若结构化组成归属的显式前体通道与所引严格差量矛盾，程序保留组成和模型原文，将冲突记入 `model_calls.json` 的 `scaffold_channel_conflicts` 和待核验项。该检查不解释自由文本。单次请求无可比通道或预算不足时，程序分别记录 `no_match` 或 `budget_fallback`，不改变后续请求的默认设置。

在 `model_calls.json` 的 `scaffold_evidence_matrix` 中可查分支、原始编号与发送状态。矩阵超出可用额度时先退回原证据包，记录 `budget_fallback`。已有局部复核优先对照同分支内有差异的可见通道，不单独增加模型调用。补查意图看首答的 `scaffold_local_review.lookup`，实际发送看补查记录的 `scaffold_review_delivery`。设 `WORKFLOW_S3_CANDIDATE_MATRIX=false` 可以关闭矩阵、对应的诊断记录共享及差异补查优先级。

`evidence_first` 会把活动分子式和前体分支下程序严格复核过的组成关系写入 `workflow.json` 的 `program_composition_evidence`，并显示在报告与审计报告中。同一峰的多种有效差量或来源并列保留。即使输入预算不够发出 S3，仍会保留这些记录。模型峰归属与程序组成证据分别记录，母核和裂解机理由独立证据判断。

短包初判已有可用母核时，程序可以执行一次局部补查。模型可将有实际观测支持的备选加入剩余名额，初判排序和有效归属继续保留。程序按每个候选查找漏用的严格组成强峰，优先复核直接前体关系。优先范围内只有一条可用关系时，可把它单独写入 `program_composition_assignment`。这项组成注释与模型归属及其覆盖率并列记录，同一分子式和前体的候选可共用它。需要模型继续判断的多解和备选仍受 S3 累计输入额度约束，`model_calls.json` 用 `scaffold_local_review` 记录补查范围和采纳情况。

局部候选补查分别记录参考谱的绝对 m/z 命中、当前前体严格复核的相对损失，以及同参考通道之间的实测片间差量。绝对 m/z 命中只提供参考。相对损失经严格核验、竞争候选均有已登记的参考通道表，而且已登记表中未见共享该损失时，可用作局部备选的条件性依据。参考资料有缺口时，明确记录待核验的竞争亚型。适用范围只涵盖该亚型的已加载规则，可以由同一前体分支的严格碎片离子支持保留备选。收录结果记录具体条款或差量编号。实验可比性未核实时，强度筛查标记和参考缺峰仅说明适用限制。证据不足的候选继续待核验。

在 `evidence_first` 下设置 `WORKFLOW_S3_KG_RULE_EXECUTION=true` 可启用图谱规则执行。程序从项目根目录的 `.aris/implement-stage/skill-knowledge-graph/skill-knowledge.sqlite` 读取登记规则、适用范围与信号索引。按活动分子式和前体核对极性、加合物、实测离子式或直接丢失，再按每条规则的峰类型、修饰条件和限制计算适用状态。已核对条款的执行结果写入 `program_rule_execution`。首答后，有区分作用且需要核对关联反例的观测可与候选、峰归属共用一次局部补查。运行兼容摘要包含图谱指纹。

通道索引 v2 增加 3 条正离子 `[M+H]+` 条件提示。165.0182 核对游离 3-OH，弱峰也可进入。135.0441 要求相对强度至少 3% 和两个羟基的配平可能性，按 HCD 来源约束。前体直接损失 C2O2 要求产物至少 2%。方法未知保持待核，已知冲突不支持。S6 的 `conditional_channels` 按实际候选结构列出相容、冲突或未知。条件提示不自动赋分、不授权规则归属、缺峰不否决。详见[评测汇总报告（第 3 节）](../分析报告/评测报告/解谱工作流评测汇总报告20261215.md#3-s3-预算亚型条件证据与事实卡复用离线核验)。

同一开关启用 S3 短包中 PMF 筛选表的逐行选取。程序根据已核验的分子式和 `[M+H]+` 前体挑选原表行，保留表头、适用条件、同名义质量的竞争行、原文反例和来源。无参考匹配或表格无法核对时沿用原片段，完整回退路径沿用原表。`model_calls.json` 的 `scaffold_pmf_screening_projection` 记录选取结果。

同一开关下，S3 在短包和完整复核包中按图谱的 `eligible_in` 关系查找全部有 S3 资格的来源。程序按分支过滤仪器能力、亚型、极性和修饰，从表格、原文和静态数据中检索诊断、竞争判别、例外和补充资料。对齐表格中可明确解析的带电离子式或丢失式可与严格观测核对。随原文送出的字段匹配写入 `program_rule_execution.source_signal_checks`，只说明组成相符，不授予规则编号或自动调整排序。参考资料写入 `kg_references`。

`WORKFLOW_S3_KG_REFERENCE_TOKENS` 默认 `1600`，是每次主请求可增加的估算输入上限，仍受单次、累计和上下文额度约束。设为 `0` 关闭追加原文，程序仍核对图谱字段。要停用三层结果生成，设置 `WORKFLOW_S3_KG_RULE_EXECUTION=false`。配置变化后重启工作流并新建运行。

在 `model_calls.json` 核对 `scaffold_kg_rule_execution` 的已检查条款与触发结果，并在 `scaffold_kg_retrieval` 查看 `scanned`、`eligible_skills`、`fact_checks` 和 `layers`。其中 `selected` 记录选中来源、行号及分支，`deferred` 记录超预算的位置，`skipped` 汇总筛除原因，`stale_sources` 列出来源版本异常，`added_tokens` 为重新编码后的净增量。暂缓清单不会触发额外模型调用。

三层程序结果包括结构化条件执行、全库合格表格字段匹配和专表精确选行。第一层有 7 条人工登记规则，以及从 FlavonoidSearch 的 `S6_LOOKUP` 批量编译、取得母核和计数后才可核验的 117 个表格单元。84 个检查中性丢失竞争，33 个检查 A/B 环条件。详见[技术方案第 3.1.1 节](../分析报告/技术方案/解谱工作流总技术方案20261215.md)。下游按 `workflow.json → state.scaffold_assessment.kg_decision_evidence` 绑定 S3 尝试和分支。S4 的待查强峰差量见 `modification_count_review.branches`。S5 按本谱完整配平记录重新核验，表格提示仅指导试放。

在 `evidence_first` 下，`WORKFLOW_S3_DECISION_PROJECTION` 默认开启。首答保留直接前体关系、诊断峰与反例、路径及存在独立依据的片间关系。只有同一分支的两个端点都已有通过核验的直接前体关系，并且该片间差量没有诊断、路径、谱库或竞争绑定时，才允许用汇总替代首答中的逐条关系。完整程序账本保留原关系，`scaffold_evidence_preflight.decision_projection` 记录保留和推迟的编号。采用新格式前会比较计入说明的预计输入用量。

排序缺口保留触发的分支、峰和关系。已核对的同分支观测足以覆盖各触发项时可在当前首答局部补证；资料仍无法核验时保留待核验并沿用完整复核。模型给出规则假设时，程序另行保存能与原记录逐字段吻合的严格组成归属。短包回复如果只有差量 ID 格式错误，程序单独隔离对应峰归属并记录原文，重新验证其余结果。`WORKFLOW_S3_DECISION_PROJECTION=false` 可切回上一版证据包和复核行为。

在 `evidence_first` 下，`WORKFLOW_S3_EVIDENCE_FACTORING` 默认开启。选定证据和短包或完整复核路径后，程序尝试按目标峰和碎片合并一一对应的观测与严格关系，在相邻记录内共享重复字段，并对可精确还原的未计算峰列表使用区间补集。逐字段还原一致且含说明的完整输入估算更小时才采用。可在 `model_calls.json` 的 `scaffold_context_encoding.factoring` 查看原包、新包与节省量，在 `usage` 查看实耗。

证据分组独立于决策投影。设置 `WORKFLOW_S3_EVIDENCE_FACTORING=false` 可关闭分组。调整开关后重新启动服务并新建运行。离线回放可以核对证据能否还原，模型作答的正确率需另测。

下列四个缓存、复核和重试开关默认关闭，适用于新建的 `evidence_first` 运行。

| 环境变量 | 启用后的行为 |
|---|---|
| `WORKFLOW_S3_CACHE_LAYOUT` | A 把固定指令和响应 Schema 放在系统消息中，共享规则排在谱图数据前 |
| `WORKFLOW_S3_KG_SPLIT` | B 将已选正文和本谱绑定可逆拆分。需同时启用 A |
| `WORKFLOW_S3_TARGETED_RETRY` | C1 本地处理限定的类型错误。在同一事实卡和证据范围内，可用已有图重试额度补一个证据绑定的缺失字段 |
| `WORKFLOW_S3_REVIEW_POOL` | C2 对局部补查的重复证据使用本包索引。完整请求缩小且还原一致时才采用 |

这些开关参与运行恢复兼容检查。变更后重启服务并新建运行。查看 `scaffold_prompt_layout`、`scaffold_review_delivery` 和 `scaffold_retry_call` 可核对采用的路径。

缓存布局在证据选择、路径压缩和回复格式确定后生成。完整报文还原不一致或超出预算时，依次尝试不拆分知识的布局和原始报文。缓存布局可能增加输入总量，前缀重合率仅用于离线比较。可复现前缀对照应固定原谱、S1/S2/R 状态、分词器、图谱额度和请求顺序。旧检查点与当前工具版本不兼容时需从原谱重算。

模型读取超时默认150秒；已有环境变量或`.env`中的`WORKFLOW_API_TIMEOUT`也需设为`150`。S2/S6默认首轮输出上限分别为8192/16384；S6首轮使用精简视图。S3无可用母核时定向尝试不同组合；候选引用错误只修相应候选，已通过结果继承。已知`annotation_errors`混入模型输出时另存为未验证备注，程序审计照常执行。完整证据和失败展示保留，详见[v0.38说明](docs/orchestration/v0.38_候选引用定向修复与审计备注隔离.md)。

```bash
python main_workflow_web.py --host 127.0.0.1 --port 8006 --history-dir result/workflow_history --result-dir result/workflow
```

打开 `http://127.0.0.1:8006/`。支持自动运行、单步执行、继续、流程图查看及运行记录导入/导出。单步执行一次节点尝试；暂停后用“执行下一步”或“继续全部”恢复。

## 碎片路径与候选审计

S3 按前体、分子式和相邻离子候选搜索，默认深度 3，最多展开 6,000 次，输出至多 80 条。S3 和 S4 的关系视图先按当前分支过滤，再取前 16 条。分支代表和全局入选路径都无法再改善时，程序可以提前结束。离线调用 `fragment_relationships` 时传入 `adaptive_search=False` 可关闭排名剪枝。

- 在 `tool_calls.json` 的 `fragment_relationships` 输出查看 `search_stats`。`stop_reason` 的 `exhausted`、`proven_bound`、`expansion_limit` 分别表示队列耗尽、上界证明其余候选无法入选、达到展开上限。`paths_found` 只统计实际展开得到的有效路径。
- 端点歧义单独计算。`topology_transitions` 记录状态转移次数，`max_topology_transitions` 默认 60,000。展示列表截短时 `ambiguous_endpoint_count` 保留截取前的总数。S3 合并证据时检查完整分支记录，若 `topology_complete=false` 则保留可能受影响的片间关系。
- 在 `evidence_first` 下，开启 `WORKFLOW_S3_EVIDENCE_FACTORING` 且配置 `WORKFLOW_S3_TOKENIZER_FILE` 时，程序在分支证据和图谱材料选定后尝试复用唯一严格关系及分支共有列表。仅在回解一致且整包估算输入 token 减少时采用。在 `model_calls.json` 的 `scaffold_context_encoding.path_compression` 查看估算节省量。没有配置分词器时沿用已有编码。
- 同一运行的峰、碎片、路径、组成差量和观测按内容复用。首次使用写入 `argument_snapshots`，后续审计保留 `argument_snapshot_refs`。查看单次完整入参时，向 `macfin.orchestration.core.audit_evidence.materialize_tool_arguments(records, call_id)` 传入整个 `tool_calls.json` 数组和调用编号。读取时校验摘要，兼容旧平铺记录。旧运行的断点仍受版本校验限制。


S3 在选定 Skill 与知识图谱资料后尝试复用同一来源的原文片段，以及知识图谱字段核验中的重复来源坐标。使用配置分词器计入说明后确实节省，且完整回解一致时，才采用该表示。规则编号、分支、适用条件、反例和引用权限按原记录保留。可在 `model_calls.json` 的 `scaffold_context_encoding.rule_factoring` 查看结果。

可设 `WORKFLOW_S3_COMPACT_RESPONSE=true` 试验简写组成归属。模型可在首答的 `peak_assignments` 中使用 `composition_loss_id` 引用同母式的可见严格关系，保留通道和可选引用。程序恢复峰、碎片及观测后用原契约审计。规则归属仍填完整字段。开关默认关闭，参与断点版本校验。配置变化后新建运行，在 `model_calls.json` 查看 `response_schema_format` 和 `expanded_composition_assignments`。

另一种实验格式由 `WORKFLOW_S3_ASSIGNMENT_REFS=true` 开启，默认关闭。它按分子式合并具有唯一直接前体关系的峰。两种简写同时开启时，优先采用预算内的 `COMPACT_RESPONSE`，同一回复只使用一种格式。分组简写验证失败后，重试停用分组格式。两种开关都参与恢复指纹。

分组峰号从最终发送的证据包核对。主前体沿用 `fN`，其他前体须保留 `hK-fN` 前缀且与真实前体一致。路径或规则压缩附加解码说明后仍可使用分组。若同时开启 `WORKFLOW_S3_CACHE_LAYOUT=true` 并通过预算及回解检查，系统消息使用通用 DirectPeaks 格式，分子式对应的可选峰号表放入用户包的 `flags`。同一直接关系只需写一次，独立的规则和路径证据仍需完整提交。实际展开时再次核验本次可见关系。未采用重排时仍使用逐分子式枚举。两项开关保持默认关闭，参见[总方案的历史验收结果](../分析报告/技术方案/解谱工作流总技术方案20261215.md)。

## S4 修饰分析与下游报告

S4 先排除已完成和被否决的分支，再为本轮目标选取路径与组成关系。模型按 `modification_task_scope.target_scaffold_ids` 逐一核对有依据的方案。多个母核可共用同一组分方案编号，修饰候选仍分别绑定母核。重试只处理剩余分支。

- `WORKFLOW_S4_PROGRAM_COMPOSITION=true` 默认开启。有 S3 严格组成账本时，各目标母核的 `program_composition.by_peak` 指向本次可见的原始差量。关系未送达或绑定不一致的峰进入 `pending_peak_ids`。多解峰的 `alternatives` 分列严格关系总数和可见编号。关掉此项可停止 S4 继承，原始 S3 审计仍保留。
- 使用 `ModelSettings.from_config` 且配置了与模型匹配的 `WORKFLOW_S3_TOKENIZER_FILE` 时，默认尝试 S4 表格传输和 S5、S6 表格传输。分别设 `WORKFLOW_S4_TABLE=false`、`WORKFLOW_DELIVERY_TABLE=false` 可关闭。没有分词器、回解不一致或含解码说明及 Schema 的整包估算 token 未下降时沿用原包。
- S4、S5 按任务内母核的分子式并集发送碎片明细，保留原始峰、分支汇总、反例和跨分支引用。任务外未引用的明细数量见 `fragment_detail_scope`，完整记录仍在事实卡。表格回解校验针对选取后的视图。S5、S6 完全相同的长字段可引用同列表内较早的记录，父候选、组装任务与报告目标仍分列。查看 `model_calls.json` 下的 `modification_context_encoding` 或 `delivery_context_encoding`，使用 `macfin.orchestration.scaffold.legacy_scaffold_table.recorded_request_payload(record)` 读取本次实际发送的逻辑数据。
- S4 的 `assignment_fields` 可按同一行的列还原。S5 按计划共享位点表中的相同属性。S6 的 `$peak_layers` 和 `$loss_refs` 分别还原证据状态和有序引用。发送前核对原值与整包分词，回解异常或没有节省时沿用原视图。

S4 在已登记母核上核算自带与新增的游离羟基、甲氧基、碳连甲基。复杂修饰留待组装后计数。对等元素拆分，先复核当前前体、实测峰和连续差量，再分别查 S3 的条件规则和参考表。参考命中仅提示比较顺序。可复用同母核已审计的组成归属试算另一登记方案，仍须通过常规检查。可查 `count_basis`、`modification_count_review` 了解计数和方案来源。

S5 先给各修饰分支保留名额。漏交时尝试有限的芳香取代组装，模型提出了无效结构时仍保留定向修复机会。程序固定已验证编辑，按环分配数量并合并 B 环反射等价的放置，优先覆盖不同的环分配。每次至多预览 24 个排列，最终最多保留 8 条。补充备选时在组装前排除同图。查看 `model_calls.json` 中的 `assembly_kg_site_review` 获取分支和原表匹配，查看 `assembly_kg_sampling` 及 `assembly_ring_trials` 获取实际选用的提示。同峰的不同解释仅计一次。程序候选与模型候选都须核对分子式、母核和适用的结构约束。未验证的位点保持假设，不据此增加评分。

S6 对同前体、同分子式共享已经审计的严格组成差量，分开核算有条款与实测依据的诊断通道。多结构比较时模型自评另列，保留缺失维度和权重，不把自评差异当成位点证据。

评分 0.5 的 `config/workflow_scoring.json` 六维权重不变，默认启用 `branch_contrast`、`graph_contrast`（`graph_min_margin=0.25`）和 `kg_contrast`，代码与配置均进入恢复指纹：

- `branch_contrast`：在同式同前体竞争图间补充两类不与 KG 条款重叠的严核比较——S3 相对通道须在同一参考物上至少两条实测 m/z 和具名差量同时对齐且计分通道在比较表中仅一类列出；S4 `count_preferences` 在同母核等式拆分竞争时，仅以严格强峰 CH3 与 CH4O 直接损失对给匹配方案的 CH4O 端点一次条件支持。
- `graph_contrast`：同一分子式分支并列首位图且具备共同审计强峰时，比较有限断键连通片段组成。要求强峰子集一致、总分优势不低于 `graph_min_margin`（未校准保护阈值，设为 0 关闭下限）；互补两侧与同重原子分割仅计一次，排除纯碳芳环内切分，含氧六元环的断口 ±1H 仅用于检出竞争解释并弃票。
- `kg_contrast`：将全量 KG 核验记录绑定到实际候选结构，按 `(peak_id, rule_key)` 撤下与候选图冲突的条款支持，并对同分支剩余强峰做结构条件、表单元与 SM-3 精确列比较。

上述通道共用统一的**单峰与离子组成额度**：同一峰在 `chemical_evidence` 与 `peak_explainability` 之间只拨付一次，进入 `reserved_peak_ids` 或已由 `graph_contrast` 比较的峰及其离子签名不再由下游重复计分。审计见 `candidate_scores.json` 中的 `chemical_evidence.allocated_peak_ids`、`kg_structure_mismatch`、`conditional_channels` 及 `peak_explainability` 下的 `peak_credits`、`branch_support`、`graph_review`、`graph_contrast`、`kg_contrast`。历史在线数据见[评测汇总报告（第 4 节）](../分析报告/评测报告/解谱工作流评测汇总报告20261215.md#4-归档去重十谱在线对照04-历史基线与-b10-修复)。

程序补录在 S4 峰审计中单列，S5 收到关联峰号和使用限制，S6 收到独立的 `program_composition_assignment` 及相关差量、观测和碎片。补录不计入模型归属覆盖率，不单独解锁结构组装或增加评分。同分子式和前体下的共有组成不能区分亚型。报告列出各方案的强峰归属和补录数量。

S5 的 `assembly_role` 区分模型提案（model）、缺分支补漏（coverage）和额外取样（exploratory），旧记录按原分支插入顺序恢复。证据分始终优先，探索图严格超过本分支代表时晋升为 `promoted`。同分时优先登记主候选和晋级图，层内保持生成顺序；所有合格图按规范异构 SMILES 去重后供复核。`tied_top_candidate_ids` 为登记集合，`evidence_top_candidate_ids` 为全部最高证据分集合，后者用于约束报告不得声称唯一首位；具体位置始终保持 `unverified`。

## 结果与评测

每次运行保存事实卡、工具及模型日志、SQLite 检查点和报告。首条记录与并列信息另存 `prediction_record.json`，汇总至结果根目录的 `predictions.csv`。评测输出的 `discrimination` 和 `evidence_discrimination` 分别核算登记集合与全部最高证据分图（含均匀随机预期、并列率、跨母核/同母核同计数异构并列率、独占正确/错误率），判断是否证据独占应看 `evidence_discrimination`。

本地工作流与 Web 服务在运行期间向 `events.jsonl`、`tool_events.jsonl` 和 `model_events.jsonl` 追加记录。后两份日志按调用在数组中的位置记录变更，`index` 从 0 开始，`set` 替换指定的顶层字段，`remove` 列出删除的字段。同一条调用可有多次更新，统计调用次数应读取导出的数组。阶段切换、重试、回溯及执行退出时发布完整的 `workflow.json`，单步在退出时发布。工具和模型各自有变更时才替换对应的 `tool_calls.json` 或 `model_calls.json`。运行中的 JSON 文件可能落后于实时进度。

恢复时应保留整个运行目录。SQLite 检查点决定下一个节点，调用日志补全尚未进入快照的结果。已保存的模型回复按原尝试和请求内容复用。远端已处理但本地尚未收到或保存回复时，客户端无法确认该请求是否已计费。代码或配置指纹发生变化时，旧记录仍可查看，继续运行需使用原版本和配置。

在 `jiepu_agent` 目录下执行以下命令可复测 95 峰原谱的本地写入量。脚本使用模拟模型回复、关闭经验检索，在 S4 首次请求处中止并计入收尾写入。输出统计三份主要 JSON 和新增 JSONL 的文件内容字节数，不含 SQLite、其他文件和文件系统开销。跨目录比较请求哈希时，应通过 `WORKFLOW_LIBRARY_CONFIG` 指定同一份谱库配置，避免默认路径差异影响模型输入。

```bash
python tests/orchestration/benchmark_workflow_io.py
```

```bash
python evaluate_predictions.py --predictions result/workflow/predictions.csv --labels ../batch_测试二_input.csv --output-dir result/evaluation --mces
```

按已完成结果统计骨架、取代基数量、位置和完整结构指标；`--mces` 为可选结构距离评测。真实标签仅供离线评测。

## 说明与文档

- [总技术方案](../分析报告/技术方案/解谱工作流总技术方案20261215.md)汇总数据流、适用条件、默认配置、审计方式和验收边界。

- 当前支持有限重试、分子式复核和有依据的母核回溯；S5 保留有效结构，仅补查未完成分支。S3/S4去重共享表，S6压缩差量、统一规则预算，超时重试使用更小视图；实际效果需服务器新运行确认。
- 修改代码、规则或执行配置后需新建运行，旧检查点不能跨不兼容版本继续。候选通过程序检查不等于结构确证，六维证据分不是正确概率。
