# resource2skill

**把教程视频、文章、代码仓库蒸馏成可复用的 Claude Code skill。**
A Claude Code skill that turns human-created resources (tutorial videos, articles, repos)
into reusable, provenance-tracked skills — a local, unofficial implementation of the
method from Microsoft's **Resource2Skill** paper ([arXiv:2606.29538](https://arxiv.org/abs/2606.29538)).

> 一句话：丢给 Claude 一个教程链接，说「把它变成 skill」，它会看视频、抽规则、
> 过质检、装成 skill，并能用双臂盲评证明这个 skill 真的有用。

## 它是什么

论文的核心是一个「构建算子」：视觉 LM 把多模态资源蒸馏成技能条目（f_θ），
五道确定性质检门把关（A_D）。本项目把这套算子实现为 **Claude Code skill 本身**——
蒸馏者就是会话内的 Claude（自带视觉，无需额外 API），质检门是本地脚本。
于是它成了一个**用 skill 生产 skill** 的元技能。

与官方开源实现（[microsoft/Resource2Skill](https://github.com/microsoft/Resource2Skill)）的区别：
官方是完整的 runtime + 七域基准（GPT-5.x / Azure）；本项目是方法论的 Claude Code
移植，零额外配置，产物直接进 `~/.claude/skills/` 日常使用。

## 流程

```
采集(视频/文章/仓库, 长任务后台)
  → 蒸馏(Claude 看关键帧+字幕, 按统一负载格式产出规则)   → 停点①: 密度评估汇报
  → 五道质检门(完整性/溯源/去重/模态一致/可执行冒烟)
  → 入库(~/.claude/skills/ 或域技能库)                    → 停点②: 冒烟产物验收
  → (可选)双臂盲评验证(带 skill vs 不带, 防偏差协议)
```

关键纪律（全部来自实战踩坑）：
- **骨架/皮肤分层**——通用结构规则与源项目具体值分开，皮肤设为使用时第 0 步适配
- **派生标注**——补齐的缺口必须标 `[derived]`，不许冒充原始值
- **防过拟合**——同一条评委意见只允许触发一次可泛化的修改

## 实测结果（2026-07）

| 案例 | 协议 | 结果 |
|---|---|---|
| PPT 版式域（10 条技能，蒸馏自 3 个 YouTube 教程） | 双臂盲评，论文五轴 | 带技能 **6.6 vs 4.6**；对照臂 6/8 页因画布惯例失误截断 |
| 前端规范域（蒸馏自 Figma 课程视频） | 双臂盲评 ×2 轮 + 合规脚本 | 第 1 轮字面移植色板落败（−1.8）→ 修复后第 2 轮收敛至 **−0.32（打平）**；合规两轮 **0 违规 vs 46/59** |

第 1 轮的失败恰好复现了论文附录 J 的 *overly literal composition* 失败模式，
「验证→修 skill→复验收敛」的闭环因此成为本 skill 的一部分。

**PPT 域**（同一简报，左：带技能；右：无技能——注意右图底部被截断的第四层）：

| 带技能 | 无技能 |
|---|---|
| ![with](assets/ppt-with-skills.png) | ![without](assets/ppt-without-skills.png) |

**前端域**（同一简报的带 skill 臂，左：第 1 轮字面移植源色板；右：第 2 轮品牌适配后）：

| 第 1 轮（错） | 第 2 轮（修复后） |
|---|---|
| ![r1](assets/fe-round1-literal-transplant.png) | ![r2](assets/fe-round2-brand-adapted.png) |

## 安装

```bash
git clone https://github.com/shaowenglu-afk/resource2skill.git \
  ~/.claude/skills/resource2skill
```

依赖（按需）：`yt-dlp` `ffmpeg` `openai-whisper`（视频采集）；
`playwright` + Chrome（前端域冒烟）；`pptxgenjs` + LibreOffice（PPT 域）。

使用：在 Claude Code 里丢一个教程链接，说 **「把它变成 skill」**。

## 目录

```
SKILL.md                        # 流程编排 + 停点约定 + 纪律
scripts/
  fetch.sh                      # 视频采集: 下载+字幕(缺则whisper)+联络表抽帧
  fetch_article.sh              # 文章采集: Jina Reader + 导航壳检测
  gate_skill.py                 # 产物机械质检(frontmatter/溯源/去重/引用/派生纪律)
references/
  schema.md                     # 两种产物形态的条目规范
  distiller-template.md         # 蒸馏中间负载格式 + 密度评估口径
  domains.md                    # 目标域适配表(产物格式/接口契约/冒烟方式)
  validation.md                 # 双臂盲评协议(反偏差+防过拟合)
```

注：`domains.md` / `validation.md` 中引用的案例项目路径为作者本机示例，
替换为你自己的项目路径即可。

## 致谢与许可

方法来自论文 *RESOURCE2SKILL: Distilling Executable Agent Skills from Human-Created
Multimodal Resources*（Fan et al., Microsoft Research, 2026）。本项目与论文作者及
Microsoft 无关联。MIT License.
