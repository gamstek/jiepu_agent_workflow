---
name: flavonoid-glycoside-msn
description: "黄酮醇糖苷 ESI-MSⁿ 多级质谱系统碎裂规则库（单-O-糖苷 3-O/7-O 位置判别与碰撞能优化、糖间键 1→6/1→2 机制与 Z₀⁻ 离子、乙酰化糖苷 42/60 连续丢失、3,7-二-O-糖苷 [Y₀−2H]⁻ 特征离子决策树、[M+Na]⁺/[M+H]⁺ 电离与 DP 电压效应），蒸馏自阿布拉江·克依木博士论文（协和医科大学 2006，再帕尔·阿不力孜指导；(+/-)ESI-MSⁿ QTRAP 线性离子阱，MS²/MS³）。触发场景：黄酮醇 O-糖苷 MS²/MS³ 谱的糖基位置判定（3-O vs 7-O vs 3,7-二-O）、[Y₀−H]•⁻ 自由基苷元离子与 [Y₀−2H]⁻ 双脱氢离子解读、二糖苷糖间键连接判别、乙酰化糖苷特征丢失（H₂C=CO 42 / CH₃COOH 60）、[M+Na]⁺ 谱判别与去簇电压 (DP) 对电离影响、碰撞能 (CE) 优化档位选择、多级质谱 (MS³) 指纹比对法。与 flavonoid-glycoside-isomers（Pilon 2019 判别阈值封装）边界：本库为源头实验论文的完整 MSⁿ 规律与机制（含 3,7-二-O 决策树、乙酰化、碰撞能/DP 优化），isomers 为比值/强度阈值快查；与 flavonoid-glycoside-msms（正离子碎裂规律/环裂解命名）边界：本库 MS²/MS³ 多级质谱系统规律，名义质量 u 级。"
---

# 黄酮醇糖苷 ESI-MSⁿ 多级质谱碎裂规则（Flavonol Glycoside MSⁿ Rules）

**Source**: 阿布拉江·克依木. 黄酮苷类天然产物的质谱分析方法研究（博士论文）.
中国协和医科大学，2006（指导教师：再帕尔·阿不力孜）
**Instrument**: QTRAP 四极杆-线性离子阱（AB Sciex），TurboIonspray，(+/-)ESI-MSⁿ
（Q1/EMS/EPI/MS²/MS³），CE 正 20–50 eV / 负 −25~−45 eV，DP 正 150–120 V / 负 −145~−125 V
**Generated**: 2026-08-19（resource2skill 蒸馏；OCR 恢复自损坏 PDF，数字已逐条验算）
**Status**: 本库是 **Pilon 2019（flavonoid-glycoside-isomers）规则的源头实验数据**——
Pilon Table 2 的 [Y₀−H]•⁻/Y₀⁻ 位置比值、di-O 特征离子等即汇编自此类研究。

## 质量声明

- 本库全部 m/z 为**名义质量（整数 u）**（QTRAP 低分辨；论文原文即整数）——精确归属走
  `flavonoid-hram-diagnostics` 或 calc_* 工具
- 规则基于 **(+/-)ESI-MSⁿ 多级质谱**：MS² 定糖型/糖数/位置特征离子，MS³ 定糖位（指纹比对）
- 负离子为主；正离子（[M+H]⁺/[M+Na]⁺）规则单独标注

## How to Use This Skill

- **单-O-糖苷位置判别**（3-O vs 7-O）— MS² 出现 [Y₀−H]•⁻（=Y₀⁻−1）强于 Y₀⁻ → 3-O；
  Y₀⁻ 为主、自由基离子弱 → 7-O → `rules/position-single-glycoside.md`
- **碰撞能优化** — 判位置用 CE 20–40 eV（负）；3,7-二-O 用 −35~−45 eV；
  乙酰胺内丢 AcOH 需更高 CE → 查各 rule 文件的「碰撞能」节
- **二糖苷糖间键**（1→6 vs 1→2）— 负离子比较 Y₀⁻ vs [Y₀−H]•⁻ 相对强度 +
  Z₀⁻ (Y₀⁻−18) 出现 → `rules/diglycoside-linkage.md`
- **乙酰化糖苷** — 负离子 [M−H]⁻ 出现 −42 (H₂C=CO)/−60 (CH₃COOH) 连续丢失 →
  `rules/acetyl-glycosides.md`
- **3,7-二-O-糖苷** — MS² 是否产生 [Y₀−H]•⁻ + [Y₀−2H]⁻ 双特征离子判单/双取代，
  MS³ 比较 Y₀⁻/[Y₀−H]•⁻ 定糖位 → `rules/di-O-glycosides.md`（Scheme 5-6 决策树）
- **案例对照** — 化合物 33–37 完整碎裂链（论文实测，数字已验算）→ `rules/cases.md`

## 硬性规则

1. **[Y₀−H]•⁻ / [Y₀−2H]⁻ 特征离子只在负离子出现**；[M+H]⁺ 谱看不到（用 [Y₀+H]⁺ 基峰）
2. 3-O 位糖以**均裂丢自由基**（如 Glc 163 u）→ [Y₀−H]•⁻；7-O 位糖以**中性丢失**（如 Ara 132 u）
   优先 → 这是位置判别的机制基础，两条路径不能混
3. 二氢黄酮（C 环饱和）**不产生 [Y₀−H]•⁻**——谱上无自由基苷元离子 ≠ 7-O，先查母核类型
4. 比值/强度比较必须在**同一 CE 档**下进行（CE 改变会反转离子强弱）
5. 判位置至少两个独立证据（如 自由基离子强度 + MS³ 指纹比对），单证据不下结论

## 数值计算（沿用已注册 calc_* 工具）

与其余黄酮 skill 共用：`calc_exact_mass` / `calc_ppm` / `enumerate_formulas` /
`calc_isotope_pattern` / `match_neutral_loss` / `find_complementary_ions` /
`evaluate_structure_hypotheses`。名义质量初筛用 `match_neutral_loss`，最终归属用
`calc_exact_mass` 验证（本库表注给理论值）。

## 与既有 skill 的边界分工

| 场景 | 用哪个 |
|------|--------|
| MS²/MS³ 多级质谱系统规律：位置特征离子、糖间键机制、乙酰基丢失、3,7-二-O 决策树、碰撞能/DP 优化、MS³ 指纹比对 | **本 skill** |
| Pilon 2019 判别阈值快查（[Y₀−H]•⁻/Y₀⁻ 比值 3–4/1、糖间键 13–89%、双 CE 流程） | flavonoid-glycoside-isomers |
| 正离子碎裂规律、环裂解命名（名义质量） | flavonoid-glycoside-msms |
| HRAM 精确质量碎片表、精确中性丢失、同 m/z 跨类异构 | flavonoid-hram-diagnostics |
| 苷元类别判定（153/167/151、EBG） | flavonoid-msms |
| 通用碎裂理论（EE 规则、互补离子） | msms-decode |
| 保留时间预测/校准 | flavonoid-qsrr-rt |

**第 0 步适配**：本库规则蒸馏自 QTRAP 线性离子阱数据（CE 正 20–50 / 负 −25~−45 eV，
DP 正 150–120 / 负 −145~−125 V，TurboIonspray）。其他平台（Q-TOF、Orbitrap）的
CE/DP 绝对值与离子强度响应不同——先用本地标准品标定再外推。
