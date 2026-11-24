---
name: flavonoid-proanthocyanidin-msms
description: "原花青素（黄烷-3-醇低聚体）负离子 MALDI ToF/ToF 测序规则库（QM 醌甲基裂解 ΔM 286.0477/288.0634 键型测序 + HRF −126.0317 + RDA −152.0473 成对/−168.0423 单个 + m/z 299 混合型组合离子 + 支链判别 + 20 个标准品诊断离子表），蒸馏自 Rush et al., J. Agric. Food Chem. 66 (2018) 11355-11361（负离子 MALDI 高能 CID，DP 2-5，可可/花生/肉桂来源 20 化合物）。触发场景：原花青素/儿茶素/表儿茶素低聚体的负离子 MS² 谱——聚合度与 A/B 键型计数（质量亏缺法）、QM 系列 ΔM 286/288 逐级测序判键序、RDA 成对离子（18 Da 差）数 B 键、A 型单 RDA 离子、HRF −126 系列、m/z 299 混合型标志、支链判别（键型矛盾 + QM 离子缺失/异常）。与 polyphenol-class-scoring-ms2（多酚类打分判类，flavanol 通道判类视角）边界：本库为聚合体机制/测序层，可为其 flavanol 通道提供机制丢失值支撑，不重复判类；与 flavonoid-glycoside-msms（黄酮糖苷）边界：原花青素无糖基，苷元类规则不适用；正离子 BFF（benzofuran）机制本库无数据（Li & Deinzer 2007 付费墙未蒸馏），且负离子 MALDI 高能 CID 本就无 BFF。"
---

# Proanthocyanidin MS/MS Sequencing（原花青素负离子测序规则库）

**Source**: Rush MD, Rue EA, Wong A, Kowalski P, Glinski JA, van Breemen RB.
*Rapid Determination of Procyanidins Using MALDI-ToF/ToF Mass Spectrometry*.
J. Agric. Food Chem. 66 (2018) 43, 11355-11361. DOI: 10.1021/acs.jafc.8b04258
（PMC6296472 author manuscript；负离子 MALDI ToF/ToF，高能 CID）
**Dataset**: 20 个原花青素（DP 2-5），纯化自可可/花生皮/肉桂（procyanidin B1/B2/B5、C1、
cocoa tetramer D、cocoa pentamer E、procyanidin A1/A2、peanut trimer A/B/C/D、
peanut tetramer E/F、cinnamtannin B1/D1、lindetannin、aesculitannin B、
parameritannin A1、cassiatannin A），覆盖 1A/2A/1B/2B/3B/4B/1A1B/1A2B/2A1B 全部键型组合
**Generated**: 2026-08-26（resource2skill 蒸馏，数值逐条 calc_exact_mass 验算校对）

## 质量声明（本库核心定位）

本库为**原花青素聚合体专属**测序规则库，机制丢失值为 **HRAM 精确质量**（负离子层）。
论文 Table 1 为 MALDI 报告值，存在 **±7~42 mDa 双向校准噪声**（如 863.140 vs calc
863.1823），**所有机制丢失值已用 calc_exact_mass 规范化**；Table 1 的诊断离子
（QM/RDA/HRF 集合）只作**整数层模式匹配**，不作精确质量比对。

## How to Use This Skill

- **聚合度与键型计数** — 已知 [M−H]⁻（精确）→ 按 290.0790/单体推算 DP；
  A 键数 = 质量亏缺 / 2.0157（每 A 键比 B 键少 2 Da）→ `rules/procyanidin-fragmentation-mechanisms.md`
- **QM 测序判键序** — 实测丢失与本库规则表值（ΔM 286.0477 A 键 / 288.0634 B 键）
  直接做差核对（`calc_exact_mass` 验证丢失组成），逐级推链；端基/延伸单元离子
  289.0712/287.0556/285.0399 佐证 → `rules/procyanidin-sequencing-protocol.md`
  （注意：通用 `match_neutral_loss` 通配表上限仅 93 Da，本库机制丢失 126/152/168/170/
  286/288/564 全部超出其范围，返回空是正常现象，勿据此否定丢失）
- **RDA/HRF 确认** — RDA 成对离子（−152.0473/−170.0579，18 Da 差）数 B 键数；
  A 键单离子 −168.0423；HRF −126.0317 通用 → 三机制互相印证
- **混合型/支链判别** — m/z 299 组合离子（286+152+126 = 564 Da 组合丢失）出现 →
  混合型；键型计数矛盾 + QM 中间离子缺失/异常 → 支链
- **诊断离子对照** — 需要与文献标准品数据点交叉验证 → `rules/diagnostic-ion-table.md`

## 硬性规则

1. **机制丢失值用精确质量**（本库 calc 规范化值）：ΔM 286.0477 (C₁₅H₁₀O₆, A 键) /
   288.0634 (C₁₅H₁₂O₆, B 键)；HRF 126.0317 (C₆H₆O₃)；RDA 152.0473 (C₈H₈O₃) /
   168.0423 (C₈H₈O₄) / 170.0579 (152+18)。论文 Table 1 原值只作整数层匹配
2. **A/B 键型 2 Da 差是核心判别**：QM 产物离子 285.0399 (A) vs 287.0556 (B 延伸单元)
   差 2 Da；ΔM 286 vs 288 差 2 Da——所有键型判别本质是 2 Da 分辨
3. **RDA 成对规则**：B 键产生一对 18 Da 离子（[M−H−152]⁻ 与 [M−H−170]⁻），
   对数 = B 键数；A 键只产生单个 [M−H−168]⁻ 离子
4. **m/z 299 混合型判据**：299 = [M−H−564]，564 = 286 (QM-A) + 152 (RDA-B) + 126 (HRF)，
   仅混合型出现（纯 A/B 型低于检出限）——见到 299 即判混合型，但其缺失**不否定**混合型
   （peanut trimer D/E/F 无 299）
5. **支链判据（三重信号）**：① RDA 对数量与质量推导的键型计数矛盾
   （parameritannin A1：质量算 2A1B，RDA 两对 ⇒ 实为 1A2B）② QM 系列中间离子缺失
   （无 575/577）③ QM 离子质量异常（573 低于任何 A/B 理论 QM 产物）
6. **本库只测序到键型/键序/支链层**，不判立体化学（C2/C3 顺反 epicatechin/catechin、
   4→6 vs 4→8 连接位）——论文明示需 NMR 确证
7. **模式维度边界**：本库规则蒸馏自**负离子 MALDI 高能 CID**（无 BFF 形成）；
   正离子 ESI 谱的 BFF 机制不适用本库

## 数值计算（优先用已注册的 calc_* 工具，不要手算）

与其余黄酮 skill 共用同一套 7 个已注册工具：`calc_exact_mass` / `calc_ppm` /
`enumerate_formulas` / `calc_isotope_pattern` / `match_neutral_loss` /
`find_complementary_ions` / `evaluate_structure_hypotheses`。

**典型调用链**：实测 [M−H]⁻ → `calc_exact_mass`(验算前体式，键型计数) → 逐级 QM 丢失
与本库规则表值做差核对（ΔM 286.0477/288.0634；`match_neutral_loss` 通配表不覆盖 >93 Da
的机制丢失，勿依赖）→ RDA 对做差核对（152.0473/170.0579/168.0423）→
`evaluate_structure_hypotheses`(A/B 键序候选裁决)。

## 与既有 skill 的边界分工

| 场景 | 用哪个 |
|------|--------|
| 原花青素 QM/HRF/RDA 机制丢失、ΔM 286/288 测序、支链判别、m/z 299 | **本 skill** |
| 多酚类判类打分（flavanol 通道 137/125/109 判类碎片、类打分权重） | polyphenol-class-scoring-ms2（本库机制值可作其 flavanol 通道的丢失层支撑） |
| 黄酮糖苷碎裂（花青素糖苷、O/C-糖苷、环裂解命名） | flavonoid-glycoside-msms / flavonoid-c-glycoside-fragmentation |
| 苷元类别判定（153/167/151、EBG） | flavonoid-msms |
| 正离子 BFF 机制（原花青素正离子碎裂） | 缺口：Li & Deinzer 2007（付费墙）未蒸馏，本库不含 |
| 通用碎裂理论 / 精确质量工具 | msms-decode |

**第 0 步适配**：本库数值蒸馏自 Bruker ultrafleXtreme 负离子 MALDI ToF/ToF 高能 CID
（argon，反射模式）。若目标谱图为 ESI-QTOF/Orbitrap 负离子谱，机制丢失值可直接引用
（丢失系列与平台无关），但 2 Da 分辨与成对规则要求 **HRAM 数据**；若为正离子谱，
QM/RDA 也已被报道（文中引 ESI 正离子文献 13/14），但 BFF 通道会叠加，判别需谨慎。

## 质量声明附录

- 前体式 [M−H]⁻ 验算 20/20 通过；QM/HRF/RDA 机制丢失值全部 calc 规范化；
  测序链守恒（peanut tetramer E 1149→863→575→289）逐级验证通过
- 论文 Table 1 [M−H]⁻ 与诊断离子为 MALDI 报告值，与 calc 偏差 ±7~42 mDa——
  引用诊断离子时用整数层，引用精确质量时用本库 calc 值
