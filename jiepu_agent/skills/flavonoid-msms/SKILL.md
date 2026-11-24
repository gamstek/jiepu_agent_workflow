---
name: flavonoid-msms
description: "黄酮类化合物 ESI-MS/MS 碎裂规律解码规则库，蒸馏自 Jiang & Gates, Molecules 2024, 29, 5246（30 种黄酮正/负离子 HRAM-MS/MS 系统表征）。触发场景：黄酮/异黄酮/黄烷醇类化合物的 MS/MS 谱图解读、未知黄酮结构鉴定（A 环取代模式判定）、黄酮同分异构体区分（能量断裂图）、含甲氧基黄酮的 CH3·/CH4 丢失归属、黄酮中性丢失质量差查询。与 msms-decode（通用药物/农药 MS/MS 规则库）边界：本 skill 只覆盖黄酮亚类专属规律，通用碎裂规则（EE 规则、互补离子、RDA）见 msms-decode。"
---

<!-- argument-hint: [topic: diagnostic-ions | neutral-losses | radical-loss | isomer-distinction | acquisition] -->

# Flavonoid ESI-MS/MS Fragmentation Rules（黄酮碎裂规律）

**Source**: Jiang C, Gates PJ. *Systematic Characterisation of the Fragmentation of Flavonoids Using
High-Resolution Accurate Mass Electrospray Tandem Mass Spectrometry*. Molecules 2024, 29, 5246.
DOI: 10.3390/molecules29225246（布里斯托大学；CC BY 4.0 开放获取）
**Dataset**: 30 种黄酮、6 个亚类（flavonol/flavanone/isoflavone/flavone/flavanol/flavanolol）、
正负离子双模式、Orbitrap Elite HRAM CID-MS/MS
**Generated**: 2026-08-17（resource2skill 蒸馏）

## How to Use This Skill

- **无参数** — 加载核心框架（诊断离子三规则 + 中性丢失表）
- **诊断离子查询** — 输入产物离子 m/z 153/167/151 → 判定 A 环取代模式（`rules/diagnostic-ions.md`）
- **中性丢失查询** — 给出质量差 → 查正/负离子常见丢失表（`rules/neutral-losses.md`）
- **甲氧基黄酮** — CH3· vs CH4 丢失归属与竞争判定（`rules/radical-loss.md`）
- **异构体区分** — 三对已表征异构体（rhamnetin/isorhamnetin、kaempferol/fisetin、
  chrysin/daidzein）的 EBG 判据（`rules/isomer-distinction.md`）
- **采集复现** — 论文仪器与方法参数（`rules/acquisition.md`）

## 数值计算（优先用已注册的 calc_* 工具，不要手算）

每个 agent 已注册 7 个直接可调用的工具，**数值计算一律调用工具**，工具返回的 JSON 即为最终数值：

| 黄酮场景 | 工具 |
|---------|------|
| 产物离子分子式精确质量（如 C7H5O4+ → 应≈153.0182） | `calc_exact_mass(formula)` |
| 实测 m/z 与理论 m/z 的 ppm 偏差校验（本文 HRAM 误差 ≤4.3 ppm） | `calc_ppm(measured_mz, formula, adduct)` |
| 未知 PI 精确质量 → 分子式候选枚举 | `enumerate_formulas(neutral_mass, ...)` |
| 同位素峰型验证（Cl/Br 无；黄酮仅 C/H/O，单同位素峰主导） | `calc_isotope_pattern(formula)` |
| PI−产物 质量差 → 匹配常见中性丢失（H2O 18 / CO 28 / CH3· 15 / CH4 16 / CH3OH 32 ...） | `match_neutral_loss(delta_mass)` |
| 互补离子对校验（m/z 和 = [M+H]+1 或 −1） | `find_complementary_ions(precursor_mz, fragments)` |
| 多分子式候选 + 实测碎片 → 结构假设评分 | `evaluate_structure_hypotheses(...)` |

**黄酮典型调用链**：`enumerate_formulas`(PI 分子式候选) → `calc_ppm`(候选校验) →
`match_neutral_loss`(归属每个丢失) → `calc_exact_mass`(诊断离子 153/167/151 精确质量验证)。

## 与 msms-decode 的边界分工

| 场景 | 用哪个 |
|------|--------|
| 黄酮亚类专属规则（A 环诊断离子、CH4 丢失、EBG 判据） | **本 skill** |
| 通用碎裂理论（EE 规则、互补离子、RDA 机理、中性丢失枚举） | msms-decode |
| 药物/农药等非黄酮化合物谱图 | msms-decode |

## 核心速查（详见 rules/）

**三个关键诊断离子**（正离子模式，C 环 rC1,4^A / rC3,10^A 裂解产物）：
| 产物离子 | 指示结构 | 裂解 |
|---------|---------|------|
| m/z 153 | A 环 C-6/C-8 两个 OH + C 环 C-4 有 C=O | rC1,4^A |
| m/z 167 | A 环 C-6 OH + C-8 OCH3 + C 环 C-4 C=O | rC1,4^A |
| m/z 151 | A 环 C-6/C-8 两个 OH，C 环 C-4 无酮（CH2，黄烷醇） | rC3,10^A |

**中性丢失主导规律**：正离子 H2O(18)/CO(28) 主导；甲氧基 → CH3·(15)；
负离子另有 CH4(16)——仅 rhamnetin/isorhamnetin（需 C 环 meta-OH + 邻位 OH）。

## 关键纪律

- 数值优先：所有 m/z 均来自 HRAM 精确质量表（Tables A4-A11，误差 ≤4.3 ppm），
  判别时应优先用精确质量（1 Da 名义质量仅作初筛）
- 规则适用条件必须带离子模式（正/负）与化合物亚类——同亚类未必同丢失，
  只有**同亚类结构异构体**才有相同丢失谱
- 本库只覆盖论文 30 种黄酮实测范围；超出范围（如糖苷）的结论属外推，
  需在报告中标注
