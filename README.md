# jiepu_agent · 解谱 AI Agent

新版固定编排主线已迁移到 LangGraph，当前为 S1–S6 加独立 R 检索节点，支持 SQLite 检查点、单步和跨进程恢复。当前入口、安装及验证说明见 [jiepu_agent/README_WORKFLOW.md](jiepu_agent/README_WORKFLOW.md)。下文保留原多 Agent 架构说明。

从 MS/MS 谱图（precursor m/z + 20/40/60 eV 碎片峰）推断未知化合物结构（骨架类别、取代基数量与位置）的
AI Agent 系统。以黄酮类为核心场景，采用 **multi-agent 编排 + 裁判打分 + 经验记忆库** 的架构。

## 目录结构

```
jiepu_agent/
├── AGENT.md                     # 系统宪法：解谱推理协议（分子式先行、多候选输出、换大类硬性命令等）
├── main_agent.py                # 单 Agent 入口
├── main_multi_agent.py          # 多 Agent 编排入口
├── main_multi_agent_web.py      # Web 服务入口
├── macfin/                      # 核心实现
│   ├── agents/                  # 各子智能体（碎片/检索/裁判 …）
│   ├── constitution.py          # 宪法加载与校验
│   ├── tools/  utils/
│   └── web/                     # FastAPI 服务 + 前端
│       ├── app.py  session_manager.py
│       └── static/              # Multi-Agent 控制台前端（index.html / app.js / styles.css）
├── memory/                      # 经验记忆库：EXPERIENCE / FAILURE_CASES / KNOWLEDGE
├── skills/                      # 领域技能卡片（黄酮苷、花青素、C-糖苷、DART-MS/MS …）
├── rag/                         # 文献检索/入库脚本
├── result/                      # 运行产物存档：history/（单会话）与 multi_agent/（多智能体会话）
└── tests/                       # 测试与 fixtures
```

## 运行

```bash
conda env create -f environment.yml     # 或 pip install -r jiepu_agent/requirements.txt
# 依赖 .env 中的模型 API key（.env/ 已被 .gitignore 排除，本仓库不含任何密钥）
python jiepu_agent/main_multi_agent_web.py
```

## 说明

- 语料/模型/中间数据（`models/`、`方法/`、`data/`、`*.mgf`、`*.csv`）与 `.env/` 不入库，见 `.gitignore`。
- `jiepu_agent/result/` 保留会话存档用于复盘与回归，其中含实验谱图与推理过程；仓库为私有。
- 开发过程记忆见 `.dsh/`（开发全过程总结、会话索引）。
