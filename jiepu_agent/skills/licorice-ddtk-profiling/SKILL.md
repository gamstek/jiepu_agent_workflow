---
name: licorice-ddtk-profiling
description: "甘草（licorice/GanCao/Glycyrrhiza）化学轮廓分析规则库：DDTK 剂量依赖靶向敲除方法学（三浓度 + heart-cutting 排废挖掘痕量成分）+ 六策略深度结构解析（对照品/MS-NMR COSY/极性/数学/装配/文献）+ 甘草专属碎片规则（liquiritigenin/isoliquiritigenin 骨架 137.0233/135.0088/119.0502、亚硫酸盐加合物 −H2SO3 系列、黄酮糖苷生物碱 144.1015/84.0809、皂苷糖链装配 351.0564/193.0348/497.1143、C-苷 −HOD、prenyl −IB/−IP），蒸馏自 Jiang ZZ et al., J. Pharm. Biomed. Anal. 115 (2015) 130-137 + 两份 SI（Table S1 含 232 化合物 m/z/MS2/NMR/归属）。触发场景：甘草药材化学轮廓分析、低丰度/痕量成分被高含量成分掩盖时的挖掘（DDTK 三浓度敲除）、同分异构体糖苷按保留行为排序、亚硫酸盐加合物（黄酮糖苷 SO3 加成）谱图解读、黄酮糖苷生物碱（2-哌啶/吡咯烷乙酰基）碎裂、三萜皂苷糖链类型判定（GluA-GluA / GluA-GluA-Glc / GluA-GluA-Rha）、MS-NMR 联用结构确证。与既有 skill 边界：皂苷 m/z 351/193 与 prenyl 黄酮负离子规则已含于 prenyl-saponin-msms（Qiao 2015）——本 skill 提供皂苷糖链三类完整装配体系与 GluA-GluA-Rha 系列（497/339/321/175）及甘草碱/亚硫酸盐专属规则；黄酮苷元通用碎裂 → flavonoid-msms/flavonoid-pmf-msms；糖苷环裂解命名 → flavonoid-glycoside-msms；保留时间判别 → flavonoid-qsrr-rt；通用理论 → msms-decode。"
---

# Licorice DDTK Chemical Profiling（甘草 DDTK 化学轮廓分析）

**Source**: Jiang ZZ, Wang YF*, et al. *Dose-dependent targeted knockout methodology combined
with deep structure elucidation strategies for Chinese licorice chemical profiling*.
J. Pharm. Biomed. Anal. 115 (2015) 130-137. DOI: https://doi.org/10.1016/j.jpba.2015.06.020
（天津中医药大学王跃飞课题组）
**PDF 文件**（三件一体）：`方法/Dose-dependent targeted knockout methodology combined with deep
structure elucidation strategies for Chinese licorice chemical profiling.pdf`（主文 8 页）、
`-SI01.pdf`（Table S1：232 化合物全表 + 缩写表）、`-SI-02.pdf`（91 页碎裂途径图）
**Generated**: 2026-08-18（resource2skill 蒸馏）

## 核心思想

中药复杂体系中**低含量成分被高含量成分掩盖**（动态范围限制 + 离子抑制）。
DDTK：同一提取物配成高/中/低三浓度，低浓度样看高含量峰、高浓度样把已知高含量峰
用六通阀切废——把痕量成分"挖"出来（峰数 50 → 232）。挖出来后用六策略逐层解析。

## 使用方式（第 0 步：确认场景）

1. **挖痕量成分** → DDTK 流程（`rules/ddtk-methodology.md`）——需要六通阀/切阀装置
2. **解析未知峰** → 六策略框架（`rules/structure-strategy.md`），Table S1 标记 a-f
   直接对应策略，可当解析依据索引
3. **谱图归属** → 按类别查规则文件（甘草碱/亚硫酸盐/皂苷/C-苷/prenyl），数值计算
   用 `references/licorice_screening.py`（m/z → 类别判别），**严禁心算**
4. 本 skill 的数值全部绑定本文 LC 条件（BEH Shield RP18 梯度 ACN），但**碎片规则
   与色谱条件无关**，可跨仪器使用；DDTK 排废时间窗则是本文体系的皮肤值

## 硬性规则

- **DDTK-1 敲除阈值**：仅敲除丰度 ≥50% 基峰强度（BPI）的高含量峰，防止误伤痕量成分
- **DDTK-2 排废依据**：切阀时间窗来自低/中浓度样品 BPI 色谱图的峰保留时间（UPLC
  重现性是前提）；换体系必须重新测定排废窗，不得沿用本文数值
- **SF-1 亚硫酸盐加合物**：黄酮糖苷 O-亚硫酸酯（−SO3 在糖上）在正负离子模式下都
  显示 **−H2SO3 (81.97 Da) 诊断丢失**；识别后与对应非加合物系列比对确认
- **SF-2 甘草碱**：碎片 144.1015（哌啶/吡咯烷鎓）、84.0809（C5H10N+）、70.0648 出现
  → 提示黄酮糖苷生物碱（[2-(2-piperidyl/pyrrolidinyl)acetyl]glucoside 取代）
- **SAP-1 皂苷装配**：负离子出现 351.0564/193.0348 → GluA-GluA 双糖链（3-OH）；
  出现 497.1143/339.0927/321.0822/175.0243 → GluA-GluA-Rha 三糖链；判定糖链后再
  按 [M-H-sapogenin] 丢失质量回推皂苷元
- 解析依据标注（a-f）与缩写解码必须用 Table S1 表注体系（`rules/structure-strategy.md`
  附录缩写表摘要），不凭空猜测缩写含义
- 结果输出必须带：类别判断、诊断碎片匹配、解析策略标注（a-f）、置信度

## 规则文件导航

| 文件 | 内容 |
|------|------|
| `rules/ddtk-methodology.md` | DDTK 三浓度 + heart-cutting 排废流程（DDTK 组） |
| `rules/structure-strategy.md` | 六策略框架 + a-f 标记 + MS-NMR COSY 流程（SES 组） |
| `rules/skeleton-diagnostics.md` | 甘草骨架特征碎片 + 三条洗脱规律（SKL 组） |
| `rules/sulfite-alkaloid.md` | 亚硫酸盐加合物 + 甘草碱规则（SF 组） |
| `rules/saponin-assembly.md` | 皂苷糖链装配三类体系（SAP 组） |
| `rules/other-classes.md` | C-苷/香豆素/prenyl/对照品补充碎片（OTH 组） |
| `rules/conditions.md` | UPLC/MS/p-HPLC/NMR 全套条件（皮肤层，COND 组） |
| `references/licorice_screening.py` | 可执行件：m/z → 甘草成分类别判别 |
| `references/provenance.md` | 溯源表（规则 → 论文页码映射） |
