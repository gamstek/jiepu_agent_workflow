# 目标域适配表

每个目标域只需定义三件事：**产物格式、统一接口契约、冒烟测试**。
新域照此表补一行 + 建一个冒烟脚本即可。

| 目标域 | 产物格式 | 接口契约 | 冒烟测试（exec_ok） |
|---|---|---|---|
| Claude Code skill（方法论/规范类） | `~/.claude/skills/<name>/`：SKILL.md + references/ | description 写清触发词与边界 | 有可执行件则跑域内冒烟；纯文本 skill 免冒烟（reference-only） |
| 前端设计规范 | SKILL.md + tokens.css + checklist + provenance | 标准 CSS 变量名集（--color-*/--font-size-*/--space-*/--radius-*/--shadow-*） | `r2s-frontend/pipeline/smoke.py tokens.css out.png`：变量齐全 + Chrome 截图 |
| PPT 版式技能 | `skills_wiki/ppt/<slug>/` 五件套 | `module.exports = function apply(pptx, slide, params)`，画布 13.333×7.5in | `r2s-ppt/pipeline/gates.py`（执行 + soffice 渲染） |
| n8n 工作流模式 | workflow JSON 片段 + 说明 | n8n 节点 JSON schema | POST 到 n8n API 导入校验（`~/n8n-docker/` 实例）；或 n8n-mcp validate |
| 通用文字方法论 | 纯文本 SKILL.md | — | 免冒烟，标 reference-only |

## 已建成的域机器

- PPT：`~/论文转实践/r2s-ppt/pipeline/`（gates.py 五门全实现 + render.py + retrieve.py BM25）
- 前端：`~/论文转实践/r2s-frontend/pipeline/`（smoke_page.html 契约页 + smoke.py）

## 技能条目 schema（wiki 型域通用）

见 `~/论文转实践/r2s-ppt/schema.md`。核心：五元组
(分类路径, 文本说明, 视觉示例, 可执行代码, 元数据)，skill_id = sha1(域|资源|序号) 前 12 位。

## 选域经验（论文 + 本地验证）

- 收益 ∝ 模型对该域惯例的陌生度（论文：UE5 +38.2pp vs Reaper +4.1pp）
- 视频是不可替代的来源（去掉视频均分 68.9→59.4）；版式/操作类技能几乎只能来自视频
- 每域 ~200 条饱和，前 200 条收益最大——起步库 10 条即可见效（本地 PPT 域实测）
