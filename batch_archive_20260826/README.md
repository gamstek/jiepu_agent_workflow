# Batch 测试档案 2026-08-26

全链路重测快照,用于任何损坏(代码/记忆/结果)后恢复。

## 目录

| 路径 | 内容 |
|------|------|
| `inputs/` | 测试输入 CSV(含全量 `batch_v5_input.csv` 864 行,9 条错误记录提取自它;v9/v10/v11 为剥离 InChI 的干净版) |
| `results/batch_vN/` | 各批次 results.jsonl + results.csv(原始字段级判定) |
| `memory_snapshot/memory_CURRENT/` | **真实 memory 完整快照**(2026-08-26,最终状态) |
| `memory_snapshot/mem_vN/` | 各批次测试用临时记忆(含各批学习产物,可追溯) |

## 各批次含义

| 批次 | 输入 | 环境 | 结论 |
|------|------|------|------|
| v5 | 9 条错误记录 | 旧规则,**含 InChI 泄漏** | 2/9 翻转(ZGC0367 真翻、ZGC0772 靠泄漏假翻) |
| v6 | ZGC0504+ZGC0079 | 母核裁决规则,有泄漏但未引用 | 2/2 全对(可信) |
| v7 | 剩余 5 条 | 母核规则,有泄漏(0446 轻微引用) | 核心字段全对,位置全 False(judge 口径冲突) |
| v8 | ZGC0388 | 有泄漏 | 1 条,模型用 InChI 判据,作废 |
| v9 | 5 条,剥离 InChI | 反向约束 + 新 judge 候选口径 | ZGC0677✅ ZGC0563✅,其余 3 条 PMF 位置失败 |
| v10 | ZGC0367+ZGC0772,剥离 InChI | 同上 | ZGC0367 位置错(biochanin A vs 7,3'-diOH);ZGC0772 空输出 error |
| v11 | ZGC0772 单条 | 同上 | 输出完整但位置"不可分",False |

## 干净环境最终状态(9 条)

- ✅ ZGC0504(isoflavone biochanin A)、ZGC0079(flavonol galangin)、ZGC0677(flavone wogonin 型)、ZGC0563(diosmetin 候选)
- ❌ ZGC0388/0446/0735/0367/0772——全部位置字段失败(PMF/甲氧基异构体:IL-1 不可分纪律 + 候选不全 + 无俗名异构体覆盖缺失)

## 代码改动清单(commit 内)

1. `AGENT.md` 规则 7/8/9:继承纪律、写卡不确定性、母核裁决 + 105/119 反向约束
2. `main_agent.py` / `main_multi_agent.py`:提示词同步(母核裁决纪律、反向约束、候选穷举)
3. `batch_msms.py`:
   - build_query 不再拼接 InChi(修复泄漏)
   - 启动守卫:输入含 inchi 元数据 → WARN 告警
   - JUDGE_SYSTEM_PROMPT 规则 4:位置字段支持候选集合判定(候选含标准答案→true)+ 俗名映射表
4. `skills/polyphenol-class-scoring-ms2/SKILL.md`:硬性规则 7a(105/119 反向约束)

## 恢复指引

- 记忆损坏 → 拷回 `memory_snapshot/memory_CURRENT/` 到 `jiepu_agent/memory/`
- 结果丢失 → `results/batch_vN/` 拷回 `jiepu_agent/result/batch_vN/`
- 输入丢失 → `inputs/*.csv`(注意:`.csv` 在 .gitignore,需 `git add -f` 或从 commit 恢复)
- 复跑某一批 → 用对应 inputs/ 下的 CSV + `--memory` 指向对应 mem_snapshot 副本

## 待办(未做)

- PMF 位置组合穷举表(skill)+ IL-1 修正允许候选集合输出 → 重测剩余 5 条
