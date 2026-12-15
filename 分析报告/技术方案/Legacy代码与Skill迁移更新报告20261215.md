# Legacy 代码与 Skill 迁移更新报告

2026-12-15 · [当前总方案](解谱工作流总技术方案20261215.md) · [评测汇总报告](../评测报告/解谱工作流评测汇总报告20261215.md)

本次只登记替代关系和保留原因。旧入口、Agent 类、Skill 目录、脚本、原始规则、历史报告和兼容模式均保留原位。以下代码路径相对 [jiepu_agent](../../jiepu_agent/)。判断来自当前入口、导入链、规则选择、数据库构建清单和恢复指纹。未启动历史服务，外部脚本是否仍在使用旧端口尚未核对。

## 1. 先区分三种 legacy

| 名称 | 现状 | 本次处理 |
|---|---|---|
| 旧版单 Agent、多 Agent 及 Web 会话 | 自主 ReAct 调度已经退出当前解谱主线，旧入口仍可被脚本引用 | 列为历史兼容入口，不启动、不拆除 |
| S3 的 `legacy`、`legacy_table` | 仍是 LangGraph 内的上下文模式。前者提供原始完整载荷，后者可逆压缩完整载荷 | 保留。新十谱对照用前者，新版完整复核还会用后者 |
| Skill 知识与旧版提示词 | 部分选材、计算和规则执行转入结构化流程，原文、模板、共用工具和指纹仍有使用者 | 逐项区分数据源、运行时依赖和已退出的行为 |

当前主线由 [main_workflow_web.py](../../jiepu_agent/main_workflow_web.py) 加载 [workflow_app.py](../../jiepu_agent/macfin/web/workflow_app.py)，调用 `WorkflowService` 和 `graph.py`。旧版 Web 从 `main_multi_agent_web.py` 经 `macfin/web/__init__.py:create_app` 延迟导入 `app.py` 和 `session_manager.py`。界面事件中保留的 `main_agent` 名称也用于旧前端协议，不能据此判断后端运行了旧调度器。

### 1.1 仓库还有一棵独立的旧工程目录

顶层 [README](../../README.md) 指向 `jiepu_agent/`。另一个 [agent/jiepu_agent/](../../agent/jiepu_agent/) 也有 `main_agent.py`、`main_multi_agent.py`、`main_multi_agent_web.py` 和 `batch_msms.py`，没有主线的 `macfin/orchestration/`。本次两种模式都来自顶层工程，未以嵌套目录执行 legacy。

- 嵌套工程的 [Web 入口](../../agent/jiepu_agent/macfin/web/app.py) 注册 [solve_api.py](../../agent/jiepu_agent/macfin/web/solve_api.py)。该路由使用本目录的 `macfin/spectrum/` 做解析、候选、碎片、评分与绘图。另有 [iceberg_srv.py](../../agent/jiepu_agent/iceberg_srv.py) 提供预测谱服务。当前主线的预测谱维度要求可追溯的真实结果，旧服务源码存在并不能证明已接入。
- 对两棵 `skills/` 按相对路径与 SHA-256 比较，忽略字节码缓存。两边目录名相同，191 个同路径文件内容一致。顶层另有 `composition-mass-only.md`。两棵 `macfin/` 与 `config/` 的内容有差异，不能整目录覆盖。KG 的来源清单以顶层为准，以下 23 个目录仅计一次。
- 两棵工程都可暴露同名 `macfin` 包。复现实验前核对工作目录与实际模块路径。本次每次运行都检查服务类来自指定快照。是否仍有部署依赖旧 `solve_api` 与 ICEBERG 服务需要另查，本次原位保留。

## 2. 旧设计和实际依赖

| 原位置与设计 | 新主线如何处理 | 仍然存在的依赖与风险 |
|---|---|---|
| [main_agent.py](../../jiepu_agent/main_agent.py) 单 Agent 交互、Skill 目录发现 | 固定节点和阶段工具清单 | 旧命令行和 `SubAgent` 仍在，且复用多 Agent 文件中的目录发现函数 |
| [main_multi_agent.py](../../jiepu_agent/main_multi_agent.py) 构建主从 Agent、路由、会商及提示词 | `graph.py` 固定阶段，`routing.py` 处理修复与回溯，`context_policy.py` 限制工具 | 旧 Web 仍构建该系统。新主线通过 AST 读取其中 `SKELETON_CLASS_CHEATSHEET`。移动常量也会影响主线 |
| [main_multi_agent_web.py](../../jiepu_agent/main_multi_agent_web.py)、`macfin/web/app.py`、`session_manager.py` | `workflow_app.py` 用工作流状态和检查点驱动会话 | 旧会话、事件和 API 客户端仍依赖。前端静态目录有共享用途 |
| `macfin/agents/base_agent.py`、`tool_agent.py`、`main_agent.py`、`sub_agent.py` | `real_nodes.py` 与 `model_client.py` 限定请求、响应契约和工具证据 | 旧入口仍调用。`tool_agent.py` 还进入新运行指纹。`batch_msms.py` 有 `BaseAgent` 引用 |
| `macfin/tools/agent_dispatch.py` 的分发、流水线和会议 | 状态图的确定性转移和节点内复核 | 旧多 Agent 仍可使用。没有依据删除其工具工厂 |
| [agent_work_deprecated.py](../../jiepu_agent/macfin/tools/agent_work_deprecated.py) 的 chain 和 debate | 当前解谱图不调度这两种会话工具 | `macfin/tools/__init__.py` 仍导出两个工厂，`macfin/agents/main_agent.py` 仍有构造方法。直接移除可能导致导入失败 |
| [batch_msms.py](../../jiepu_agent/batch_msms.py) 的旧会话客户端、提示词和批处理 | 当前可直接运行工作流后以预测记录评测 | 旧客户端仍调用建会话、聊天、压缩和快照接口。本次盲测直接调用工作流服务，未验证旧客户端等价迁移 |
| 旧记忆工具、谱库工具、通用计算工具 | `experience.py` 提供只读或禁用模式，R 和 S1 分别承担检索、计算 | 共用能力仍在。记忆后端可经 `macfin.tools.memory`、`semantic_memory` 导入包。盲测关闭记忆，不代表功能已经废弃 |

### 2.1 容易误删的四个旧文件

[legacy_prompts.py](../../jiepu_agent/macfin/orchestration/llm/legacy_prompts.py) 的 `LEGACY_FILES` 由 [recovery.py](../../jiepu_agent/macfin/orchestration/core/recovery.py) 纳入运行指纹。

- `config/default_sub_agents.json` 仍提供 spectrum、fragment、denovo、retrieval 原始提示词记录。S3 与 S4 共用 fragment 来源。
- `main_multi_agent.py` 仍为 S3、S4、S6 提供原始判别链字符串。读取过程解析语法树，无需启动旧 Agent。
- `AGENT.md` 和 `macfin/agents/tool_agent.py` 仍参与指纹。阶段化判谱纪律还在 [protocol.py](../../jiepu_agent/macfin/orchestration/llm/protocol.py) 中标注原来源。参与指纹并不表示整个文件作为提示词发送。

`macfin/orchestration/scaffold/legacy_scaffold_table.py` 是在用的传输模块。S3 的短包、完整复核、后续阶段表格化及历史请求回解都与它有关。本轮 B10 的修复就位于该文件。删除旧模式会同时破坏历史对照和现行回退路径。

## 3. Skill 知识迁移到了哪里

[入库清单](../../.aris/implement-stage/skill-knowledge-graph/scope.json)、[原文覆盖](../../.aris/implement-stage/skill-knowledge-graph/coverage.json)、[阶段策略](../../jiepu_agent/macfin/orchestration/llm/context_policy.py) 与实际 23 个目录分别核对。17 个专用来源加 3 个混合来源形成 20 个主体来源包。另有 3 个目录按独立用途保留。进入 S3 阶段范围的主体来源有 17 个，实际选择还取决于极性、任务、采集条件和预算。

| 来源目录，均在 `skills/` 下 | 新方案使用范围 | 保留理由 |
|---|---|---|
| `flavonoid-msms`、`flavonoid-pmf-msms`、`flavonoid-glycoside-msms`、`flavonoid-hram-diagnostics`、`isoflavone-msms` | 主体知识。检索母核、PMF、糖苷、高分辨和异黄酮信号 | 筛表、判据、实验限制、原始章节和引用在规则路由中仍有用途 |
| `flavonoid-c-glycoside-fragmentation`、`flavonoid-comprehensive-annotation`、`flavonoid-cring-cleavage`、`flavonoid-proanthocyanidin-gallate-esi` | 主体知识。阶段策略含负离子条件 | 正离子盲测没有验证这些条件。保留原文、反例和脚本 |
| `flavonoid-anthocyanin-ccs`、`flavonoid-dart-msms`、`flavonoid-glycoside-msn`、`flavonoid-ms3-annotation`、`flavonoid-proanthocyanidin-msms` | 主体知识。分别依赖 CCS、DART、已归属 MSⁿ、已归属 MS³、MALDI | 数据缺失时不能只凭名称套用规则 |
| `flavone-methoxy-regioisomers`、`flavonoid-glycoside-isomers`、`flavonoid-qsrr-rt` | 主体知识。当前策略给 S4、S5、S6，未列入 S3 | 前两项有负离子条件，保留时间需标定的参考。仍供后续分析及人工核验 |
| `licorice-ddtk-profiling`、`polyphenol-class-scoring-ms2`、`prenyl-saponin-msms` | 混合来源，按清单选与黄酮相关的文件、段落或表行 | 未选范围、其他物质和原脚本仍属于原包，不应整体标废 |
| `msms-decode` | 通用解谱知识，主体 KG 之外 | S2、S6 优先材料和多阶段基础规则直接依赖 |
| `flavonoid-molecular-networking` | 主体 KG 之外，允许登记的两条芹菜素糖苷个例及出处节选 | 网络分析依赖多谱任务，两个个例无法覆盖工作流 |
| `glucuronide-saponin-msn` | 独立三萜皂苷领域 | 未作黄酮包迁移，使用受多级谱条件限制 |

### 3.1 已被新方案接管的行为

- **路由与选材。** 旧 Agent 的目录发现、任务分发和自由读文件已由主线的阶段策略、[规则选择](../../jiepu_agent/macfin/orchestration/llm/rule_context.py) 和 [KG 检索](../../jiepu_agent/macfin/orchestration/kg/scaffold_kg_retrieval.py) 分工。主线仍保留条件匹配的 Markdown 和阶段纪律。当前文件选择上限为 6 份，单份 4,800 字符，总计 16,000 字符。这与图谱参考净增量的 token 预算是不同限制。
- **可核条款。** [scaffold_rule_kg.json](../../jiepu_agent/macfin/orchestration/kg/scaffold_rule_kg.json) 登记 DI-1、DI-2、DI-3、FD-3，由 [执行器](../../jiepu_agent/macfin/orchestration/kg/scaffold_rule_execution.py) 将信号与适用条件绑定。部分原文章节可由可追溯的执行结果替代重复发送。其余自动抽取的章节、表格和个例仍按原文权限处理。233 个带编号章节不能算作 233 条可自动判定的规则。
- **结构化数据。** [静态索引](../../jiepu_agent/macfin/orchestration/kg/scaffold_kg_dispatch.py) 核对来源和本谱事实。清单从 `char_fragment_lookup.py`、`cring_lookup.py`、`flavonoid_ms3.py`、`qsrr_retention.py`、`nominal_loss_lookup.py`、`licorice_screening.py` 选取静态数据。原脚本的完整算法、命令行与其他数据未被这些记录替代。
- **计算与验证。** S1 负责统一计算，S3 证据账本、S4 配平、S5 位点组装和 S6 图比较分别负责可验证步骤。旧提示中的经验判断降为有范围的线索。生成有效结构、强峰组成可解释和确证位置有不同的验证条件。

### 3.2 仍在使用原文的明确例子

[protocol.py](../../jiepu_agent/macfin/orchestration/llm/protocol.py) 的 `RULE_PRIORITIES` 仍列出 S2 的 `msms-decode/rules/ch2-basic-rules.md`，S3 的 PMF `screening-table.md` 和糖苷 `subclass-diagnostic-ions.md`，S4 的 `glycoside-fragmentation.md`，S5 和 S6 的 `identification-limits.md`。具体发送要经过阶段和条件过滤。`recovery.fingerprint` 仍读取 `skills/*/rules/*.md`。即使当次请求没有选入某文件，移除原文也可能改变恢复指纹和来源校验。

## 4. 维护建议与核验记录

以下步骤用于后续评估是否分离旧入口和 Skill。编排层本轮按职责划分子包，旧入口和 Skill 仍保留原位。

1. 先盘点旧启动脚本、Web 路由、旧批处理和外部调用方。把“当前主线没有调用”和“所有客户端已迁移”分别举证。
2. 若分离旧提示词，先比较原始字符串、来源摘要、完整消息、指纹和旧运行恢复行为。保留可回放的版本说明。
3. 若改变 Skill 目录，在副本重建并核验来源摘要、行范围、条件、反例和登记条款，核对正负离子、错仪器、跨前体和混合来源。确认原文直读与只读记忆导入仍可用。
4. 回归覆盖旧模式对照、新版完整复核、历史请求解码、S4 至 S6 证据传递和预测导出。用新谱另测结构命中和成本，再决定是否进入物理迁移。

这批十谱对照使用的图谱含 20 个主体来源、17 个 S3 范围来源、4 条核验规则和 8 组观测。合并版已扩展为 7 条登记规则、8 条通道和 14 组观测，详见[图谱说明](../../.aris/implement-stage/skill-knowledge-graph/README.md)。新十谱只覆盖 LangGraph 内的两套配置。旧版自主 Agent、旧批处理服务、外部谱库在线命中、负离子与多级谱的效果仍未在本轮实测。
