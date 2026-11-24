---
name: flavonoid-glycoside-isomers
description: "黄酮糖缀合物异构体判别规则库（负离子 [Y0-H]•-/Y0- 比值定糖基位置、糖间键 1→2/1→6 强度阈值、di-O vs O-di、甲氧基丢失系列、双碰撞能判别流程），蒸馏自 Pilon et al., Anal. Chem. 2019, 91, 10413-10423（GNPS 分子网络 + 气相碎裂规则，Q-TOF 正/负离子）。触发场景：黄酮 O-糖苷的糖基位置判定（3-O vs 7-O vs 3,7-O）、二糖苷糖间键连接判别（1→2 vs 1→6）、di-O 双糖苷与 O-二糖苷区分、负离子谱 [Y0-H]•-/Y0- 比值解读、甲氧基黄酮 −15/−16/−32 丢失归属、多碰撞能数据（15/35 eV）下利用碎裂差异判别异构体、分子网络节点注释。与 flavonoid-glycoside-msms（正离子碎裂规律/环裂解命名，名义质量）边界：负离子比值/强度判别规则 → 本 skill；与 flavonoid-hram-diagnostics（精确质量层）边界：本库为名义质量 u 级（论文未给 5 位小数），精确值见各表注。"
---

# Flavonoid Glycoside Isomer Discrimination（黄酮糖缀合物异构判别）

**Source**: Pilon AC, Gu H, Raftery D, Bolzani VS, Lopes NP, Castro-Gamboa I, Carnevale Neto F.
*Mass Spectral Similarity Networking and Gas-Phase Fragmentation Reactions in the Structural
Analysis of Flavonoid Glycoconjugates*. Anal. Chem. 2019, 91, 10413–10423.
DOI: 10.1021/acs.analchem.8b05479（LC-ESI-QTOF MS/MS，正/负离子，多碰撞能）
**Dataset**: Chrysobalanaceae 科 6 属植物 + 64 个黄酮糖缀合物注释（Table S-2 在 SI，未收录）；
Table 2 判别规则为**文献汇编**（论文自注基于 MS2 黄酮文献）
**Generated**: 2026-08-19（resource2skill 蒸馏，案例数字已验算）

## 质量声明

本库数值为**名义质量**（整数 u，论文 Q-TOF 未给精确质量），规则多为**负离子模式**。
精确质量校验与正离子碎片归属走 flavonoid-hram-diagnostics / flavonoid-glycoside-msms。

## How to Use This Skill

- **糖基位置判定** — 负离子谱有 Y0⁻/[Y₀−H]•⁻ 相邻离子对 → 算强度比值 →
  查 `rules/negative-ion-position-rules.md`（O-3 ratio 3–4 / O-7 ratio 1）
- **糖间键** — 二糖苷出现 Yi⁻ 中间碎片 → 按峰底强度阈值判 1→2 / 1→6
  （`rules/interglycosidic-linkage.md`）
- **碰撞能依赖** — 手上有 ≥2 个 CE 的数据 → 用双 CE 判别流程
  （`rules/collision-energy-workflow.md`：15 eV 定糖间键、35 eV 定位置）
- **甲氧基** — [M−H]⁻ 出现 −15/−16/−32 系列 → 甲氧基黄酮；结合诊断碎片定位
  （`rules/methoxy-substituents.md`）
- **案例对照** — 完整推理链示例（`rules/cases.md`：6411 → 4′-methoxykaempferol-3-O-hexoside、
  7833 → 3′,4′-dimethoxymyricetin-3-O-dideoxyhexosyl-(1→2)-dideoxyhexoside）

## 硬性规则

1. **比值/强度规则只适用于负离子模式**（[Y₀−H]•⁻/Y₀⁻、Yi⁻），正离子谱不能直接套用
2. 论文 Table 2 为文献汇编——用之前先对照案例确认（cases.md 两个案例是论文实测自洽数据）
3. 名义质量仅作初筛；最终归属用 `calc_exact_mass` 验证（本库表注给出精确值）
4. 判别需 ≥2 个独立证据（如 比值 + 丢失 + tR），单证据不判位置
5. 碰撞能差异是**判别工具不是误差来源**：同一化合物不同 CE 谱不同，比较异构体时用同一 CE 档

## 数值计算（沿用已注册 calc_* 工具）

与其余黄酮 skill 共用：`calc_exact_mass` / `calc_ppm` / `enumerate_formulas` /
`calc_isotope_pattern` / `match_neutral_loss` / `find_complementary_ions` /
`evaluate_structure_hypotheses`。中性丢失初筛用 `match_neutral_loss`。

## 与既有 skill 的边界分工

| 场景 | 用哪个 |
|------|--------|
| 负离子比值/强度判别（糖位置/糖间键/di-O）、双 CE 流程、甲氧基 −15/−16/−32 | **本 skill** |
| 正离子碎裂规律、环裂解命名、糖苷碎裂模式（名义质量） | flavonoid-glycoside-msms |
| HRAM 精确质量碎片表、精确中性丢失、同 m/z 跨类异构（[M-Cl]+ vs [M+H]+） | flavonoid-hram-diagnostics |
| 苷元类别判定（153/167/151、EBG） | flavonoid-msms |
| 通用碎裂理论（EE 规则、互补离子） | msms-decode |
| 保留时间预测/校准 | flavonoid-qsrr-rt |

**第 0 步适配**：本库规则蒸馏自 Q-TOF 数据（CE 15/25/30/35/45 eV 阶梯，Agilent 6520）。
其他平台/仪器差异可能影响比值与强度阈值的绝对值——先用本地标准品标定再外推。
