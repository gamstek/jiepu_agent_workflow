---
name: flavonoid-proanthocyanidin-gallate-esi
description: "葡萄酒/葡萄来源原花青素的负离子 ESI-QTOF 解谱扩展库（四种单体含 gallate/gallocatechin 诊断离子 305.0661/441.0822/457.0771 + 没食子酰基丢失 152.0111 vs RDA 152.0473 的 36 mDa 判别 + 缺失即判据 + 结构 I-VI 图式 + z=2 双电荷 + amide HILIC 保留行为 + 996 化合物理论库构建 + Kendrick 质量缺陷可视化），蒸馏自 Frost et al., Molecules 23 (2018) 2687（UHPLC-HILIC-Q-TOF 负离子，葡萄/红酒，DP 1-10）。触发场景：含没食子酰化（gallate）或 gallocatechin 单元的原花青素负离子谱——galloyl 丢失 152.0111 与 RDA 152.0473 在整数层同为 152 需 HRAM 分辨、305.0667 缺失判无 gallocatechin 延伸、441.0827 判 gallate 端基、DP≥4 双电荷 [M-2H]2-（576.1268 四聚/864.1902 六聚）、HILIC 保留随 DP/修饰变化、KMD 缺陷值判修饰组合、理论分子式库候选匹配。与 flavonoid-proanthocyanidin-msms（Rush 2018，MALDI 高能 CID，catechin/epicatechin 骨架）边界：本库为其**增量扩展**——QM/HRF/RDA 骨架机制（289/287、577、865、425/407、739/695、ΔM 286/288）引用 Rush 库不重复，本库只新增 gallate/gallocatechin 单元诊断、152.0111 判别、z=2、HILIC/KMD/理论库工作流；正离子 BFF 缺口（Li & Deinzer）两库均不含。"
---

# Proanthocyanidin Gallate/ESI Extension（原花青素 gallate/ESI 扩展库）

**Source**: Frost S, Lerno LA, Zweigenbaum J, Heymann H, Ebeler SE.
*Characterization of Red Wine Proanthocyanidins Using a Putative Proanthocyanidin Database,
Amide Hydrophilic Interaction Liquid Chromatography (HILIC), and Time-of-Flight Mass Spectrometry*.
Molecules 23 (2018) 10, 2687. DOI: 10.3390/molecules23102687（MDPI gold OA，负离子 ESI-QTOF）
**Dataset**: 2 个红酒样品（Em0/Em8），89 个暂定化合物 / 21 种分子式；理论库 996 化合物
（4 单体 × DP 1-10）；MS/MS 案例：gallate 二聚 729.1488、catechin 三聚 865.1954、
含 gallocatechin 四聚 (z=2)、catechin 六聚 (z=2)
**Generated**: 2026-08-26（resource2skill 蒸馏，数值逐条 calc_exact_mass 验算校对）

## 质量声明（本库核心定位）

本库是 `flavonoid-proanthocyanidin-msms`（Rush 库）的**增量扩展**：骨架机制（HRF/QM/RDA
丢失值、ΔM 286/288 测序、支链判别）在 Rush 库，本库不重复；本库提供 Rush 库没有的
**gallate/gallocatechin 单元诊断、152.0111 vs 152.0473 判别、z=2 双电荷、HILIC 保留、
KMD 与理论库工作流**。数值为 calc_exact_mass 规范化值（论文 ESI 实测 ±0.5~2.3 mDa 噪声
已校正）。

## How to Use This Skill

- **单体判别（含修饰）** — 负离子谱中找 289.0712/287.0556（catechin）、305.0661
  （gallocatechin）、441.0822（catechin-3-O-gallate）、457.0771（gallocatechin-3-O-gallate）；
  **缺失即判据**：305 缺失 = 无 gallocatechin 延伸单元（论文关键判据）→
  `rules/gallate-gallocatechin-diagnostics.md`
- **152 丢失判别（核心新增）** — 出现 152 Da 丢失时先分辨：galloyl 152.0111 (C₇H₄O₄)
  还是 RDA 152.0473 (C₈H₈O₃)？**36.4 mDa 差，整数层相同，必须 HRAM**；gallate 丢失后
  出现降级链离子（729.1461 → 577.1350）
- **双电荷处理** — DP≥4 出现 [M−2H]²⁻（四聚 576.1268、六聚 864.1902）；与同质量
  单电荷离子区分（864.19 z=2 vs 1729.39 z=1）→ `rules/esi-multicharge-hilic.md`
- **HILIC 保留** — amide HILIC 中 DP↑ 保留↑（二聚 ~4.7 min → 十聚 ~16 min），
  gallate 增保留，同式异构体 RT 相邻——RT + 公式匹配联合判候选
- **KMD 可视化** — 基准 C₁₅H₁₂O₆（288/288.0634），纯 catechin 链缺陷 |KMD| ≈ 0.015，
  每 gallocatechin 取代缺陷幅值减 ~0.009 → `rules/kmd-database-workflow.md`
- **理论库匹配** — 4 单体 × DP≤10 枚举候选分子式（B 型连接假设）→
  `calc_exact_mass`/`enumerate_formulas` 核对 → MS/MS 确认

## 硬性规则

1. **所有 m/z 为精确质量**（calc 规范化）；论文 ESI 实测存在 ±2.3 mDa 内噪声，
   个别报告值（695.1319、863.1652）超出枚举范围——只作整数层参考，不入规则
2. **152 Da 丢失必须先辨 galloyl vs RDA**：152.0111 (C₇H₄O₄) vs 152.0473 (C₈H₈O₃)，
   Δ36.4 mDa——整数层相同，HRAM 不分辨即错判（gallate 化合物同时有这两种丢失通道）
3. **缺失即判据**：305.0661 缺失 = 无 gallocatechin 延伸单元；441.0822 缺失 =
   无 gallate——与"出现即证据"同等强度（论文明确用缺失做确认）
4. **gallate/gallocatechin 只见于端基单元**（论文观测）：延伸单元只有 catechin
   287.0556——与 Rush 库的 287/285 2 Da 判别叠加使用
5. **z=2 双电荷**：DP≥4 常见 [M−2H]²⁻（质谱图 m/z 减半）；判聚合度先按 z=2
   还原（864.19 ×2 = 1728.38 = 六聚）再套 Rush 库测序逻辑
6. **KMD 用论文符号约定**：KMD = KNM 名义 − KNM（负数）；纯 catechin 链 |KMD| ≈ 0.0152，
   每 +16 Da（gallocatechin 取代）缺陷幅值减 ~0.009
7. **理论库 B 型连接假设**：996 化合物按 B 型键枚举（A 键不枚举）——理论库命中只是
   候选，键型必须 MS/MS 确认（Rush 库 ΔM 286/288 判 A/B）

## 数值计算（优先用已注册的 calc_* 工具，不要手算）

与其余黄酮 skill 共用同一套 7 个已注册工具：`calc_exact_mass` / `calc_ppm` /
`enumerate_formulas` / `calc_isotope_pattern` / `match_neutral_loss` /
`find_complementary_ions` / `evaluate_structure_hypotheses`。

**典型调用链**：实测 [M−H]⁻ → `calc_exact_mass`(候选式核对) → 152 Da 丢失做差核对
（前体 − 碎片 vs calc 152.0111/152.0473，Δ36.4 mDa 需 HRAM；注意通配
`match_neutral_loss` 表上限仅 93 Da，152/286/288 类机制丢失全部超出返回空，勿依赖）
→ 单元离子核对（289/287/305/441/457）→ 双电荷先还原（z=2 时 m/z 加倍再套
calc_ppm，勿直接对 z=2 值做单电荷式核对）→ Rush 库 ΔM 286/288 测序 →
`evaluate_structure_hypotheses`(修饰组合裁决)。

## 与既有 skill 的边界分工

| 场景 | 用哪个 |
|------|--------|
| gallate/gallocatechin 单元诊断、152.0111 判别、z=2、HILIC、KMD、理论库 | **本 skill** |
| 原花青素骨架机制（HRF/QM/RDA 丢失值、ΔM 286/288 测序、支链判别、诊断离子表） | flavonoid-proanthocyanidin-msms（Rush 库，本库不重复） |
| 多酚类判类打分（flavanol 通道判类碎片） | polyphenol-class-scoring-ms2 |
| 通用多酚数据库构建（45,567 条 Compound Discoverer 库） | polyphenol-class-scoring-ms2（本库 996 库为原花青素专属，边界互补） |
| 保留时间预测/QSRR | flavonoid-qsrr-rt（本库提供 HILIC DP-保留观测数据点供其参考，不做预测模型） |
| 黄酮糖苷/单体黄酮 | flavonoid-glycoside-* / flavonoid-msms |
| 正离子 BFF 机制 | 缺口：Li & Deinzer 2007（付费墙）未蒸馏，两库均不含 |
| 通用碎裂理论 / 精确质量工具 | msms-decode |

**第 0 步适配**：本库数值蒸馏自 Agilent 6545 QTOF 负离子 ESI（amide HILIC，
10 mM ammonium formate 乙腈/水梯度，DP 1-10）。若目标谱图平台/色谱不同，丢失值与
单元离子可直接引用（与平台无关）；HILIC 保留数值为观测数据点，仅作相对规律
（DP↑保留↑），具体 RT 不可跨方法外推。
