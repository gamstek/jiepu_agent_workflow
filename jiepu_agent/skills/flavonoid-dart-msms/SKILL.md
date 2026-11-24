---
name: flavonoid-dart-msms
description: "黄酮苷元 DART 环境电离串联质谱专属规则库（正离子 [M+H]+，无色谱直接分析）：7 亚型 RDA/交叉环碎裂规则（flavone 1,3A+/1,3B+/0,4B+ + C3O2 专属、flavonol RDA 最丰富 + CHO 碎裂专属、isoflavone/dihydroflavone/flavane/chalcone/dihydrochalcone 各自的 RDA 离子组合与 B 环丢失、甲氧基 CH3· 消除 + RDA/交叉环抑制效应）、8 组 21 个苷元异构体诊断离子表（apigenin 203.07、baicalein 103.05/123.01/169.01、genistein 149.02/159.05、galangin 105.03/165.02/242.06、wogonin MS3 199.04/224.05 等）、FlavoFinder 判定工作流（m/z 450 截断线、Δ15.02 甲氧基筛查、[M-CH3]+ 选作 MS3 母离子）、DART 定量方法学（内标 acetyl rimantadine、R2 0.9902-0.9993、RSD 5.19-16.30%）。蒸馏自 Wang et al., Rapid Commun. Mass Spectrom. 2025, 40:e10169（南京师大+UBC，DART-SVP + Orbitrap Fusion Lumos，CID 30-42 eV）。触发场景：DART/环境电离源的黄酮直接分析（无色谱混合物鉴定）、黄酮苷元亚型判定、同分异构体区分（C 环差异/甲氧基位置）、黄酮定量分析（内标校正）。与既有 skill 边界：负离子 Aij-/Bij- 命名与丰度定量见 flavonoid-cring-cleavage；糖缀合物异构体（3-O vs 7-O、糖间键）见 flavonoid-glycoside-isomers；LC-ESI HRAM 通用黄酮规则见 flavonoid-msms；正离子 RDA 前缀命名体系与 msms-decode/flavonoid-glycoside-msms 一致（机制不重复展开）；本库是全库唯一环境电离（DART）通道 + 苷元异构体诊断离子库。"
---

# 黄酮 DART 环境电离串联质谱（flavonoid-dart-msms）

来源：Wang et al., *Direct Identification and Quantification of Flavonoids and Their Structural Isomers Using Ambient Ionization Tandem Mass Spectrometry*, Rapid Commun. Mass Spectrom. 2025, 40:e10169（南京师范大学 + UBC）。

**DART 是什么**：直接实时分析（Direct Analysis in Real Time）——环境电离源，样品无需色谱分离/衍生化，直接分析混合物。本文用 DART + Orbitrap 串联质谱，正离子 [M+H]+ 模式，几分钟完成定性定量。

## 定位：与既有黄酮 skill 体系的通道差异

```
LC-ESI 体系（既有 skills）：有色谱 → 糖缀合物/负离子规则为主
     ↓
DART 环境电离（本 skill）：无色谱 → 苷元直接分析，[M+H]+ 正离子
     RDA/交叉环/中性丢失 = 唯一结构信息来源 → 诊断离子即判别依据
```

**核心差异**：无色谱意味着**异构体不靠 RT 区分，全靠谱特征**——诊断离子必须记牢；同时混合样品中同质量异构体（如 apigenin/baicalein/genistein/galangin 都是 270）在 MS1 只有一个峰，必须对同一母离子做 MS2 才能分开。

## How to Use

1. 拿到 DART-MS/MS 数据（或想设计 DART 实验）：先判**亚型**——7 亚型的 RDA 离子组合与交叉环特征 → [rules/subtype-fragmentation.md](rules/subtype-fragmentation.md)
2. 亚型定了再分**异构体**：查 8 组 21 化合物诊断离子表；甲氧基化合物走 MS3 路径 → [rules/isomer-diagnostics.md](rules/isomer-diagnostics.md)
3. 完整决策流程：m/z 450 截断 → MS2 → Δ15.02 甲氧基筛查 → MS3 → 诊断离子比对 → [rules/workflow-flavofinder.md](rules/workflow-flavofinder.md)
4. 要定量：内标校正 + 标准曲线 + 性能参数参照 → [rules/quantitative-methodology.md](rules/quantitative-methodology.md)
5. 出结论前核对 DART 专属陷阱（无色谱 → 混合谱、同质量异构体、RSD 高）

## 硬性规则（先读）

1. **DART 只有 [M+H]+ 通道**：本文全正离子；负离子规则（Aij−/Bij−）不适用，别混用两个体系
2. **MS1 一个峰 ≠ 一个化合物**：同质量异构体（270 = apigenin/baicalein/genistein/galangin）MS1 合并，必须逐个母离子做 MS2 用诊断离子区分——这是无色谱的代价，也是本 skill 的核心价值
3. **甲氧基黄酮先找 Δ15.02**：CH₃· 消除主导（基峰 [M−CH₃]+），RDA 被抑制——遇到甲氧基化合物直接走 MS3（母离子 [M−CH₃]+），别在 MS2 里等 RDA
4. **m/z 450 截断线**：黄酮 MW 一般 <410；未知物 MS1 m/z>450 先别当黄酮候选
5. **C₃O₂ 交叉环只属 flavone**（且需 A 环 5,7-OH）；CHO 碎裂只属 flavonol——这两个是亚型判定的高信号特征
6. **DART 定量 RSD 天然高**（5.19-16.30%）：必须内标校正，结果解读留余量；同位素标记内标才能进一步压 RSD

## 与相邻 skill 的边界

| 相邻 skill | 边界 |
|------------|------|
| flavonoid-cring-cleavage | 该库负离子 Aij−/Bij− 命名 + 丰度定量（LC-ESI）；本库正离子 1,3A+ 前缀命名（与 RC-1 体系一致）——命名体系通用，碎裂规则按通道分开 |
| flavonoid-glycoside-isomers | 该库糖缀合物异构体（3-O vs 7-O、糖间键 1→2/1→6）；本库**苷元**异构体（C 环差异/甲氧基位置）——对象不同 |
| flavonoid-msms | 该库 LC-ESI HRAM 通用黄酮规则（30 化合物）；本库 DART 名义质量 + 特定 8 组诊断离子表——规则层重叠的 RDA/甲氧基部分不重复展开 |
| msms-decode / flavonoid-glycoside-msms | RDA 前缀命名通用理论；本库引用其命名，机制不重复 |
| flavonoid-molecular-networking | 该库非靶向数据集工作流（GNPS）；DART 无色谱数据天然适合其直注样品模式，但本库是单化合物诊断离子层——上游工作流 + 下游确证关系 |
| flavonoid-hram-diagnostics | 精确质量层通用；本库以名义质量 + 5 位小数特征离子（如 203.07）为主 |

## 质量声明

- 仪器：DART-SVP（Ion Sense）+ Vapur 接口 + Tribrid Orbitrap Fusion Lumos；CID 30-42 eV 手动调；activation Q 0.25；隔离窗 1 m/z；分辨率 60000；n≥6
- 27 个标准品（Table S1）；特征离子 m/z 为论文实测值，本文蒸馏时已独立验算（见 provenance）
- 部分数据（Table S1 全表、S2 定量参数全表、S3-S9 各异构体谱）在 Supporting Information——本 skill 以主文本规则为准；SI 数值按需补采
