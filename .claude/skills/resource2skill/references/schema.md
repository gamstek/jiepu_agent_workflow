# 技能条目 Schema（泛化版，自包含）

论文五元组 s = (分类路径, 文本, 视觉, 代码, 元数据) 在两种产物形态下的落地。

## 形态 A：Claude Code skill（规范/方法论类，最常用）

```
~/.claude/skills/<name>/
  SKILL.md                 # frontmatter(name, description) + 使用方式 + 硬性规则
  references/
    <可执行件>             # tokens.css / 模板 / 脚本——「代码」模态
    checklist.md           # 交付检查清单（含反例）
    provenance.md          # 溯源表——必须有
```

必守约定：
- **description 即触发器**：写清什么场景必读（"写/改 X 时必读"），并声明与既有
  skill 的边界分工（去重门的实现方式）
- **骨架/皮肤分层**：源资源的具体值（品牌色、示例字体）标明出处，并在 SKILL.md
  「使用方式」里设「第 0 步适配」；通用结构规则（档位/状态/层级）才是不变骨架
- **provenance.md 表**：每条规则/token 一行 → 来源时间戳（或行号/URL）→
  状态（原始 | 派生）。派生值必须标 `[derived]`，不许冒充原始值

## 形态 B：域技能库条目（版式/操作类，配合执行后端）

```
<project>/skills_wiki/<domain>/<slug>/
  meta.json        # skill_id=sha1(域|资源|序号)[:12], 分类路径, tags, applicability,
                   # source_type, modalities_present, exec_ok
  text/overview.md # 四节：机制 / 适用条件 / 输入 / 预期效果（≥200 字符）
  visual/*.png     # 源视频关键帧或渲染示例（可空）
  code/<统一签名>  # 按域接口契约（见 domains.md），可空→纯参考条目
  source/ref.json  # {resource_id, node_index} → 指向资源 manifest
```

## 蒸馏粒度参考（来自官方实现的 tier 划分）

token（单个数值/参数）→ snippet（代码片段）→ component（独立组件/版式函数）→
shell（页面/文档骨架）→ archetype（整套成品范式）。
一个资源通常蒸出多条不同粒度的条目；宁缺毋滥——部分接地的条目比没有更糟。
