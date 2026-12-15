# 解谱Agent：LangGraph编排现状与重构说明

整理日期：2026-11-24，更新：2026-11-25。代码基线：`langgraph-workflow-0.38`。

v0.38在S3写入State前逐候选检查嵌套引用，错误定位到字段，仅补查出错候选并继承已通过结果；已知`annotation_errors`混入模型输出时另存为未验证备注，实际程序审计照常执行。沿用v0.37的输出预算与母核替代组合重试，分子式复核仍按原数值条件执行。详见[v0.38说明](v0.38_候选引用定向修复与审计备注隔离.md)。

v0.35将默认读取超时设为150秒，新增S3/S4发送视图去重，以及S6差量表、合并规则预算、结构/评分/经验去重和超时后的精简重试。完整State、事实卡、候选、校验、重试次数及失败展示保留；详见[v0.35输入优化说明](v0.35_输入去重与S6预算.md)。本次仅静态修改，尚待服务器验证。

本文所有代码路径均相对项目主代码目录 `jiepu_agent/`。原版多Agent入口、旧副本与历史输出不作为新版工作流实现依据。

## 1. 当前方案概述

当前方案是“固定业务阶段＋固定工具调用＋阶段内模型分析”。LangGraph负责按条件执行节点、传递状态、记录检查点、支持暂停和恢复；解谱工具负责数值与结构检查；模型负责比较假设、解释碎片、提出母核/修饰/结构候选，以及综合分析。

正式主线为：

```text
S1 事实整理
 → S2 分子式与加合物
 → R 谱库检索
 → S3 母核
 → S4 取代基与位置
 → S5 结构组装与程序校验
 → S6 校验报告
```

任务书中的六阶段骨架仍对应S1至S6，R是额外显式加入的谱库检索节点。因此代码实际注册七个节点；部分界面显示的最大步骤数也是7。


### 1.1 LangGraph负责什么

|能力|当前实现|项目业务代码负责的部分|
|---|---|---|
|节点与条件边|`StateGraph`、`add_node`、`add_conditional_edges`|定义阶段职责、允许的目标节点和转移条件|
|节点间状态传递|图状态中的`workflow`快照|Pydantic校验字段、证据引用、候选关联和预算|
|重试与回溯的调度|条件边执行同节点或上游节点|计算是否重试、回溯到哪里、清空哪些结果|
|持久检查点|服务使用SQLite `SqliteSaver`|运行目录、兼容指纹、单运行写锁及审计文件|
|单步、继续与检查|图中断、`invoke(None)`、`get_state`、历史查询|网页按钮/API、用户中止和业务状态展示|
|流程可视化|`get_graph().draw_mermaid()`|节点中文名称、运行状态和证据展示|

LangGraph不直接计算ppm，不自行决定分子式，不自动定义事实卡，也不会自动调用所有Skill。上述行为都需要项目代码显式实现。

### 1.2 当前没有采用的机制

- 没有使用`ToolNode`让模型自由挑选工具；模型请求没有注册可调用的`tools`。
- 没有使用消息列表的`add_messages`累积完整聊天历史。
- 没有把每个候选或每个化学工具做成独立子图。
- 没有使用模型输出的自然语言直接改变下一节点。
- 当前单步控制属于节点边界的暂停/继续，不等于已经实现候选级人工审批流程。

## 2. 代码分层与入口

```text
main_workflow_web.py / orchestration.core.run
                  ↓
web.workflow_app：会话、后台任务、HTTP/SSE接口
                  ↓
WorkflowService：运行目录、模型/工具实例、检查点和交付文件
                  ↓
Workflow：run / resume / inspect / history
                  ↓
graph.build_graph：原生StateGraph
                  ↓
StageExecutor：单次尝试、输出校验、预算、状态转移
                  ↓
RealNodes / FactCardBuilder：阶段内业务分析
       ↙                  ↘
ToolRunner                JsonModelClient
固定工具与缓存             阶段提示词＋结构化上下文＋JSON Schema
```

|文件|职责与主要入口|
|---|---|
|`main_workflow_web.py`|正式workflow服务启动入口，默认8006端口|
|`macfin/orchestration/core/run.py`|命令行执行、单步、恢复、检查和图导出|
|`macfin/web/workflow_app.py`|`WebSession`、`WorkflowSessions`、创建运行与恢复API|
|`macfin/orchestration/core/service.py`|`WorkflowService`，组织运行和审计/预测/报告产物|
|`macfin/orchestration/core/workflow.py`|`Workflow`，封装LangGraph运行及检查点查询|
|`macfin/orchestration/core/graph.py`|`GraphState`、`DESTINATIONS`、`build_graph`|
|`macfin/orchestration/core/execution.py`|`StageExecutor.attempt/transition/fallback`|
|`macfin/orchestration/core/routing.py`|`route_after`与候选进入下一阶段的检查|
|`macfin/orchestration/core/state.py`|`WorkflowState`、`WorkflowPolicy`、尝试记录及追加规则|
|`macfin/orchestration/core/schemas.py`|谱图、事实卡、候选、阶段结果、证据和报告契约|
|`macfin/orchestration/core/real_nodes.py`|实际阶段实现、模型上下文、固定工具顺序及修复任务|
|`macfin/orchestration/assembly/assembly_scope.py`|S5已完成/未完成分支识别、请求范围裁剪和定向修复任务|
|`macfin/orchestration/assembly/structure_assembly.py`|项目自定义的有限位点编辑计划及RDKit组装入口|
|`macfin/orchestration/reporting/reporting.py`、`macfin/orchestration/reporting/report_input.py`、`macfin/orchestration/reporting/report_compaction.py`|S6报告数据包、证据投影、差量/规则/经验预算及超时后的更小视图；不替换原始State|
|`macfin/orchestration/llm/stage_input.py`|S3/S4重复峰、碎片、前体丢失和枚举明细的发送侧去重|
|`macfin/orchestration/llm/response_repair.py`、`macfin/orchestration/scaffold/scaffold_constraints.py`、`macfin/orchestration/scaffold/scaffold_reference_scope.py`、`macfin/orchestration/assembly/modification_scope.py`|保值语法修复与模型审计备注隔离、母核元素约束及失败指纹、S3候选引用定向修复、S4定向补查与已通过分支继承|
|`macfin/orchestration/spectrum/calculations.py`|`FactCardBuilder`、`ToolRunner`和计算适配|
|`macfin/orchestration/llm/model_client.py`|模型请求、JSON解析、引用校验与请求记录复用|
|`macfin/orchestration/llm/context_policy.py`|阶段工具权限、Skill包适用范围和运行目录表|
|`macfin/orchestration/llm/rule_context.py`|规则检索、完整段落选择与字符预算|
|`macfin/orchestration/llm/protocol.py`|阶段提示词、复用的原版分析要求|
|`macfin/orchestration/core/recovery.py`|SQLite检查点、执行指纹、运行写锁|

正式服务路径没有调用原版`spectrum_agent/fragment_agent/retrieval_agent`对象来代替各阶段。原版能力通过工具接口、专业提示词及规则片段复用，阶段入口由`RealNodes.mapping()`提供。

## 3. 实际流程与允许路径

### 3.1 业务主线图

```mermaid
flowchart TD
    A([输入解析与创建运行]) --> S1["S1 事实整理"]
    S1 --> S2["S2 分子式与加合物"]
    S2 --> R["R 谱库检索"]
    R --> S3["S3 母核"]
    S3 --> S4["S4 取代基与位置"]
    S4 --> S5["S5 组装与程序校验"]
    S5 --> S6["S6 校验报告"]
    S6 --> Z([结束])
    S3 -. "分子式复核" .-> S2
    S4 -. "分子式复核" .-> S2
    S4 -. "有已审阅家族反证及替代家族" .-> S3
```


### 3.2 图中允许的目标节点

以下逐项对应`graph.py`的`DESTINATIONS。

|当前节点|图允许的下一节点|
|---|---|
|S1|S1、S2、S6|
|S2|S2、R、S6|
|R|R、S3、S6|
|S3|S2、S3、S4、S6|
|S4|S2、S4、S3、S5、S6|
|S5|S5、S6|
|S6|S6、END|

每个图节点的执行顺序为：

```text
读取GraphState.workflow
 → 校验WorkflowState及当前阶段
 → StageExecutor.attempt：只执行一次尝试
 → StageExecutor.transition：计算目标节点
 → 返回新的workflow快照与next_node
 → LangGraph条件边执行下一步
```


`build_graph`还保留可选`prepare_input`入口；当前`Workflow`正式服务没有传入该参数。网页和CLI先在图外解析谱图，正式运行从S1开始。

## 4. 各阶段职责与输入输出

|节点|读取的主要输入|固定程序工作|模型职责|写入结果与继续条件|
|---|---|---|---|---|
|S1|解析后的谱图、原始质量、声明加合物、搜索配置|质量含义分支、分子式枚举、理论同位素、碎片式、丢失、互补关系和基础连接图|无模型分析|`facts_result`；存在可用前体假设和分子式候选进入S2|
|S2|当前事实卡、程序适用检查、必要经验；回溯时增加触发记录和候选池|检查ppm/DBE/氮规则/氢数等；复核时预核算并追加符合条件的新候选|比较分子式与质量解释，说明保留、排除和不确定性；复核时提出额外假设|`formula_assessment`；活动分子式非空进入R|
|R|活动分子式、对应前体解释、原始谱峰|调用共享谱库接口并记录来源与检索范围|无模型分析|`retrieval_result`；不可用/未命中不自动作化学排除，正常记录后进入S3|
|S3|活动分子式、事实卡关系、谱库证据、适用规则/经验|有限母核筛选、路径/分支、母核定义和逐峰归属检查|比较母核、诊断组合、连续丢失和替代假设|`scaffold_assessment`；有可继续分析的母核进入S4，也可能触发S2复核|
|S4|S3母核、修饰组合、峰/路径证据、规则/经验|修饰单位加载、元素平衡、母核绑定、峰归属和家族反证检查|分析取代基数量、位置候选、竞争解释与证据缺口|`modification_assessment`；至少一个可用方案进入S5，否则修复、复核、家族回溯或转S6|
|S5|未完成分支的母核/修饰方案、位置假设、组装计划与失败反馈；已完成结构仅给保留摘要|限定待处理分支、生成编辑计划、RDKit组装、结构合法性/公式/母核/基团核对及重复失败拦截|仅为未完成分支选择位点或生成完整SMILES并定向修复|`structure_candidates`；继承此前有效结构，按预算补齐缺口后进入S6，无有效结构时转失败总结|
|S6|各阶段结果、程序裁决、评分输入、证据及限制|决定候选集合/弃权、校验综合分析、计算排序并渲染报告|综合判断、候选比较、自评和风险说明；无结构时只做简短总结|`validation_report`；完成或兜底后结束|


## 5. State、事实卡与上下文共享

### 5.1 两层状态

LangGraph外层`GraphState`主要包含：

```python
workflow: dict  # WorkflowState的JSON快照
next_node: str # 已校验的目标节点
```

当前图按节点返回的完整快照更新`workflow`。没有为候选列表配置并行归并reducer；未来引入并行候选分析时，需要先设计合并、ID及冲突规则。

内层`WorkflowState`是Pydantic领域状态，主要字段如下：

|类别|代表字段|用途|
|---|---|---|
|输入与版本|`run_id`、`spectrum`、`input_hash`、`code_version`、`model_profile`|识别本轮输入和执行环境|
|预算与能力|`policy`、`capabilities`|重试/回溯上限、记忆策略及外部能力状态|
|阶段结果|七个`RESULT_FIELDS`对应字段|保存下游可以引用的结构化结果|
|执行状态|`current_stage`、`current_attempt_id`、`stages`、`run_status`|当前阶段及各阶段累计尝试次数|
|复核和家族回溯|`formula_review_*`、`backtrack_count`、家族范围|区分两类回溯及分析周期|
|证据和历史|`evidence_registry`、`attempt_history`、`events`|引用绑定、错误、耗时、被替代结果及控制事件|

状态更新通常使用`validated_update`，重新校验候选ID、跨阶段关系、引用及预算。不能把未经校验的字典替换当作正常状态提交。

### 5.2 事实卡与阶段结论分开

- 事实卡存于`facts_result.fact_card`，保存S1输入和计算。
- S2选择的活动分子式另存`active_formula_ids`；S3/S4不得从共享事实卡中自行重新激活未选候选。
- 母核、修饰、SMILES和综合分析分别保存在对应阶段结果中，后续模型通过程序组装的payload读取。
- 共享摘要由`shared_context.compact_fact_card`生成。S3/S4再去重重复表；正常S6经`report_input.project_report_input`及`report_compaction`投影，压缩事实卡、方案、峰/路径、来源、分子式评估，并统一差量、规则、经验和结构/评分元数据的发送视图。原始卡及State保留，压缩前后字符数和省略范围进入请求记录。
- 每次模型请求主要由阶段提示词、当前payload、JSON Schema组成，不是把全部聊天记录自动塞给每个节点。

### 5.3 追加和回溯

普通更新不允许替换已发布事实卡。S2复核使用专门`attach_formula_supplement`入口，受来源、阶段、候选数量及只追加规则限制。

可以追加的内容包括新分子式、碎片式、逐峰计算状态、理论同位素、元素差量及证据；相应搜索统计和基础关系图可随追加更新。原始峰、原始质量、已有候选及其计算不被覆盖，原始S1快照仍留在历史中。

## 6. 三类控制行为：重试、分子式复核、母核回溯

|行为|解决的问题|预算/范围|结果处理|
|---|---|---|---|
|同节点重试|JSON/引用/结构或分析输出可修复|默认首次＋最多2次重试；并非所有错误都可重试|下一次获得定向反馈；工具和模型记录可复用；S5继承有效结构，仅补查未完成分支|
|分子式复核|已有母式与数值证据不相容，或出现有依据的额外分子式提案|S3/S4→S2，最多1轮|保留事实卡，清空当前S2、R、S3、S4、S5、S6；重新选择后重跑下游|
|母核家族回溯|已有经过审阅、覆盖适用范围的家族反证，且有替代家族|S4→S3，最多1次，并受剩余阶段尝试预算约束|保留分子式和谱库结果，清空S3至S6，限定替代家族|

### 6.1 分子式复核的程序触发

主要条件之一为：

1. 基峰和至少另一个>3%的强峰，在所有活动分子式下都已完成碎片式搜索但无匹配；前体附近未计算、`not_run`不能冒充此条件。
2. S4所有当前方案的母核/修饰单位检查适用且通过，组成平衡失败，并且没有登记的可用组成方案。


### 6.2 S4进入S5的最低要求

母核/组成、修饰身份和引用等必要检查通过后，需要有至少一条有效强峰审计证据，或满足已登记的弱谱组合入口。没有有效证据、存在无效归属或实际化学/结构检查失败，不能通过改状态放行。

弱谱入口是程序代理：条件前体附近峰占主导、碎片整体较弱，且至少两个不同峰通过离子式及组成差量/明确规则条款核对，其中至少一个弱峰。该入口允许生成待验证结构，不确认唯一结构或位点。

缺峰、谱库未命中、有限模板没有覆盖、SMILES填写错误，都不自动等于家族反证。当前家族否决主要依赖带输入/公式/证据绑定的人工审阅记录，不是模型自由填写一个否决字段。


### 6.3 S6失败与兜底

无有效结构时，S6使用简短上下文，最多一次模型总结；失败后程序兜底，不重复大上下文请求。没有此前有效模型结果等情况，也可能直接返回已有状态而不调用总结模型。

已有有效结构时，S6可以做正常综合分析及有限重试。综合分析失败不会自动删除此前已通过程序检查的候选。最终`candidate_set`表示候选集合，`abstain`表示当前没有可交付结构；两者都不应伪装为结构确证。

## 7. 工具与Skill的实际安排

### 7.1 固定工具权限表

以下是`context_policy.STAGE_TOOLS`的阶段允许范围；允许范围不表示每次运行全部调用。例如S2新增核算工具主要用于回溯，记忆工具可以因配置禁用而不执行。

|阶段|允许的固定工具|
|---|---|
|S1|`enumerate_formulas`、`calc_ppm`、`calc_isotope_pattern`、`fragment_formulas`、`loss_batch`、`find_complementary_ions`、`formula_loss_candidates`、`basic_peak_relationships`|
|S2|`formula_program_checks`、`retrieve_experience`、`calc_exact_mass`、`calc_ppm`、`fragment_formulas`、`calc_isotope_pattern`、`formula_loss_candidates`、`basic_peak_relationships`、`formula_review_seeds`|
|R|`search_spectral_library`|
|S3|`scaffold_screen`、`fragment_relationships`、`evaluate_scaffold`、`peak_assignment_audit`、`retrieve_experience`|
|S4|`family_review_check`、`modification_plan_check`、`peak_assignment_audit`、`retrieve_experience`|
|S5|`validate_structure`、`retrieve_experience`、`structure_assembly_plan`、`assemble_structure`|
|S6|无独立化学工具调用权限，读取已有结果并综合/校验/评分|

`ToolRunner`验证阶段权限，记录实参、输出、缓存来源、耗时与版本。`loss_batch`内部批量复用原中性丢失匹配接口，不等于模型能够自由调用这些底层函数。

### 7.2 规则注入与模型职责

模型请求不注册工具。节点程序先计算与检索，再把结果、允许引用的证据、规则片段及必要修复任务传给模型。

规则按阶段、候选母核/修饰、极性、已知仪器能力及模型请求的规则主题过滤。通常最多6个规则文件、单文件4800字符、总16000字符；按完整段落选择。分子式专门复核继承此前实际加载的有限片段，不全量注入Skill。

S6对检索与继承合并后的正文另设统一预算：v0.36首次即8000字符，读取超时后5000字符；差量软预算首次24行、超时后16行，必要关系可超过预算。阶段协议在system中发送一次。S6真实发送范围以`report_rule_selection`为准，省略不代表化学排除，完整引用及原规则仍留在审计来源中。

模型能够分析并请求下一次补充规则主题，但下一次实际读取仍由程序按范围和预算执行。知识包可加载，不等于其中每条化学规则都已验证适用于当前样品。



## 8. 检查点、单步与多轮会话

### 8.1 session_id与run_id

|标识|含义|恢复行为|
|---|---|---|
|`session_id`|网页会话，保存用户消息和事件列表|加载历史页面不等于恢复一次未完成计算|
|`run_id`|一张谱图的一次workflow运行|作为LangGraph的`configurable.thread_id`，绑定检查点|
|`attempt_id`|某节点的一次尝试|格式为运行ID＋阶段＋累计序号，用于对齐工具/模型记录|

同一网页会话再次提交谱图，会创建新的`run_id`，不是自动将之前所有对话当作新的解谱上下文。单步/继续接口恢复当前已有运行；当前实现尚不是任意自然语言追问都能增量修改同一图状态的通用对话Agent。

### 8.2 暂停和继续

- 新运行单步提交：`interrupt_before=S1`，先保存起点，尚未执行S1。
- 恢复时单步：在阶段节点执行后中断；一次执行一个节点尝试，可能是重试或回溯步骤，不一定推进到下一个化学阶段。
- 自动继续：`invoke(None)`从检查点待执行节点继续，直至结束或被中止。
- 暂停由检查点`next`及服务的`graph.execution_status`共同表达；不能只依据`WorkflowState.run_status`判断是否正在执行。

每个运行独立保存`checkpoints.sqlite`。代码默认使用同步持久化；`Workflow`直接使用而未传持久saver时则是内存检查点。服务使用运行写锁防止同一运行同时被两个执行进程恢复。

### 8.3 兼容性与复用

恢复前校验执行指纹，涉及代码、规则、工具、模型端点/名称/输出配置、依赖、谱库来源及执行配置。配置变化时拒绝混用旧检查点，需要新运行；旧报告仍可作为历史查看。

工具缓存按工具、规范化参数及版本复用；中断节点还按尝试/调用位置核对原调用。模型按尝试和请求内容哈希复用已记录响应。检查点并不保证所有外部请求“恰好一次”：请求已经发生但响应尚未持久化就进程退出时，仍需考虑恢复时再次请求的边界。

## 9. 操作入口与运行产物

以下命令仅供接手人员使用，本次没有执行。工作目录为主代码`jiepu_agent/`，需使用项目已有依赖环境；持久检查点还依赖单独的`langgraph-checkpoint-sqlite`包。

```bash
# 服务入口
python main_workflow_web.py --host 127.0.0.1 --port 8006 --history-dir result/workflow_history_admin --result-dir result/workflow_admin

# 从当前代码实际构建并输出LangGraph图，不发模型请求
python -m macfin.orchestration.core.run --graph

# 查看已有运行的检查点，不发模型请求
python -m macfin.orchestration.core.run --inspect --output-dir <运行目录>

# 创建运行但先停在S1前；需要真实输入与有效配置
python -m macfin.orchestration.core.run <谱图文本路径> --output-dir <新运行目录> --step

# 下一次执行一个节点尝试；模型阶段可能产生API费用
python -m macfin.orchestration.core.run --resume --step --output-dir <运行目录>
```

普通谱图提交使用`POST /api/session/{sid}/chat`；`execution_mode=step`创建暂停运行。后续`POST /workflow/step`、`POST /workflow/resume`均位于同一会话API前缀下。`GET /workflow/status`、`GET /workflow/checkpoints`、`GET /workflow/graph`用于查看状态。

运行目录的主要产物：

|文件|用途|
|---|---|
|`run.json`|运行清单、执行指纹、依赖版本和目录策略|
|`checkpoints.sqlite`、`checkpoints.json`|实际图检查点与历史摘要|
|`graph.mmd`|该运行由LangGraph实际导出的允许拓扑，不等于已走过的执行轨迹|
|`workflow.json`、`control_events.json`|领域状态、工具/模型记录及控制操作|
|`fact_card_summary.json`、`fact_card_evidence.json`|共享精简视图和完整事实卡，追加后同步更新|
|`tool_calls.json`、`model_calls.json`|调用参数、返回、耗时、错误、缓存和用量等实际记录|
|`formula_review_records.json`|复核候选池逐项预核算/正式核算/选择状态|
|`candidate_scores.json`、`candidate_progress.json`|评分与候选进展，即使页面隐藏模块也保留|
|`report.md`、`audit_report.md`|精简结论和详细审计报告|
|`prediction_record.json`及汇总`predictions.csv`|完整候选、唯一Top-1及批处理评估输入|



## 10. 已实现能力、边界和验证状态

|能力|当前代码状态|需要保留的边界|
|---|---|---|
|原生StateGraph管理七节点|已实现|业务路由由程序计算，模型不任意跳阶段|
|结构化状态与候选关联|已实现|事实卡/选择结果/解释假设分离，禁止跨母式借用碎片ID|
|分子式复核及追加|已实现|最多一次；保留原始输入，质量失败不被理论质量覆盖|
|弱谱、弱峰组合及缺峰适用性|已实现相关程序入口|只是可检验代理/条件证据，不能自动确证结构|
|母核位点编辑与RDKit校验|已实现项目自定义的有限编辑入口|仅支持芳香C-H位点的羟基、甲氧基、甲基；乙酰基等走完整SMILES及程序核对|
|单步、继续、检查点和审计|已实现|节点边界恢复，代码变化后不能强行继续旧检查点|
|只读历史经验召回|已实现，可配置|经验不是本谱实测事实，不自动写回或重建索引|
|谱库匹配接口|已接入共享接口|实际数据源是否齐全需要部署环境确认，缺库不是化学否决|
|预测谱验证|当前正式workflow未接入|S6中记为不可用，不能伪造预测相似度|
|六维排序与报告|已实现临时规则及来源记录|是证据积分，未经统计校准，不是结构正确概率|
|自由工具规划、候选并行子图、自然语言增量对话|当前未实现||

