# 解谱主线 · LangGraph 版（v0.38）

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
│   ├── orchestration/          # 节点、状态、路由、事实卡与检查点
│   ├── tools/                  # 共用化学计算与检索工具
│   ├── evaluation/             # 离线指标统计
│   └── web/                    # Web API 与 static_dev 前端扩展
├── skills/                     # 领域规则
├── memory/                     # 历史经验，默认只读召回
├── docs/orchestration/          # 设计、交接与历史修改说明
└── result/                     # 会话、运行记录和报告
```

## 运行

在 jiepu_agent 目录激活 Python 环境后安装依赖：

```bash
python -m pip install -r requirements-workflow.txt
```

环境变量填写：在`config/default.py`添加 `DEEPSEEK_API_KEY`，按需设置 `DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL`。

模型读取超时默认150秒；已有环境变量或`.env`中的`WORKFLOW_API_TIMEOUT`也需设为`150`。S2/S6默认首轮输出上限分别为8192/16384；S6首轮使用精简视图。S3无可用母核时定向尝试不同组合；候选引用错误只修相应候选，已通过结果继承。已知`annotation_errors`混入模型输出时另存为未验证备注，程序审计照常执行。完整证据和失败展示保留，详见[v0.38说明](docs/orchestration/v0.38_候选引用定向修复与审计备注隔离.md)。

```bash
python main_workflow_web.py --host 127.0.0.1 --port 8006 --history-dir result/workflow_history --result-dir result/workflow
```

打开 `http://127.0.0.1:8006/`。支持自动运行、单步执行、继续、流程图查看及运行记录导入/导出。单步执行一次节点尝试；暂停后用“执行下一步”或“继续全部”恢复。

## 结果与评测

每次运行保存事实卡、工具/模型日志、SQLite 检查点及报告；唯一 Top-1 另存 `prediction_record.json`，汇总至结果根目录的 `predictions.csv`。

```bash
python evaluate_predictions.py --predictions result/workflow/predictions.csv --labels ../batch_测试二_input.csv --output-dir result/evaluation --mces
```

按已完成结果统计骨架、取代基数量、位置和完整结构指标；`--mces` 为可选结构距离评测。真实标签仅供离线评测。

## 说明与文档

- 当前支持有限重试、分子式复核和有依据的母核回溯；S5 保留有效结构，仅补查未完成分支。S3/S4去重共享表，S6压缩差量、统一规则预算，超时重试使用更小视图；实际效果需服务器新运行确认。
- 修改代码、规则或执行配置后需新建运行，旧检查点不能跨不兼容版本继续。候选通过程序检查不等于结构确证，六维证据分不是正确概率。
-
