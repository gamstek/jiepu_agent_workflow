# 溯源表 — flavonoid-glycoside-isomers

## 资源信息

| 字段 | 值 |
|------|----|
| resource_id | pilon2019-ac-8b05479 |
| 标题 | Mass Spectral Similarity Networking and Gas-Phase Fragmentation Reactions in the Structural Analysis of Flavonoid Glycoconjugates |
| 作者 | Alan Cesar Pilon, Haiwei Gu, Daniel Raftery, Vanderlan da Silva Bolzani, Norberto Peporine Lopes, Ian Castro-Gamboa, Fausto Carnevale Neto |
| 期刊 | Anal. Chem. 2019, 91, 10413–10423，DOI: 10.1021/acs.analchem.8b05479 |
| 源文件 | `/root/gamstek/agent/方法/黄酮-Mass Spectral Similarity Networking and Gas-Phase Fragmentation Reactions in the Structural Analysis of Flavonoid Glycoconjugates.pdf` |
| 蒸馏日期 | 2026-08-19（resource2skill） |
| 文本抽取 | `pdftotext -layout`（行号以下表「行号」栏为准） |

## 范围声明

本 skill 蒸馏**判别规则部分**（Table 2 的糖位置/糖间键/di-O/甲氧基规则 + 双 CE 流程 +
2 个完整注释案例）。论文其余内容**未蒸馏**：GNPS 分子网络方法学（聚类参数、Cytoscape
布局、cosine 阈值）、Table 1 网络统计、化学分类学数据（Table S-2 在 SI，未收录）。

## 规则 → 来源映射

| 规则/条目 | 来源位置 | 状态 |
|-----------|----------|------|
| [Y₀−H]•⁻/Y₀⁻ 比值：O-3 = 3–4、O-7 = 1 | Table 2「position of sugar」行（PDF 第 4 页，pdftotext 行 239-249） | 原始（文献汇编） |
| 3,7-di-O → [Yi−2H]⁻ | Table 2（行 247-255） | 原始（文献汇编） |
| di-O → Y0<Y1；O-di → Y0>Y1 | Table 2「di-O or O-di」行（行 251-254） | 原始（文献汇编） |
| 糖间键 (1→2) = 13–89%、(1→6) <13% + Yi*⁺ 内部残基 | Table 2「interglycosidic bond」行（行 257-261） | 原始（文献汇编） |
| 甲氧基 −15/−16/−32 系列 | Table 2「methoxy substituent」行（行 262-263） | 原始（文献汇编；精确值验算见下） |
| 糖型/糖数 −132/−146/−162、mono/di/tri | Table 2「sugar type / no. of sugars」行（行 240-246） | 原始（与既有库重叠，仅收糖数视角） |
| 苷元 RDA 0,2A+/1,3A+/0,2B+ | Table 2「aglycone」行（行 266-272） | 原始（与 flavonoid-glycoside-msms 环裂解命名重叠，未展开） |
| 双 CE 判别流程（15 eV 糖间键 / 35 eV 位置） | 正文 Figure 5 说明（行 331-335）+ 结论（行 344-370） | 原始（论文实验设计归纳） |
| 案例 1：node 6411 → 4′-methoxykaempferol-3-O-hexoside | Figure 6 说明（行 339-362）+ 结论（行 355-361） | 原始（数字已验算自洽） |
| 案例 2：node 7833 → 3′,4′-dimethoxymyricetin-3-O-dideoxyhexosyl-(1→2)-dideoxyhexoside | 结论（行 362-370） | 原始（数字已验算自洽） |
| GNPS 自动注释误判率 70%/86% | Table 1（行 124-125） | 原始 |
| 15 eV 网络混聚糖苷类代谢物 | 正文（行 258-263） | 原始 |
| 精确值 CH₃• 15.02348 / CH₄ 16.03130 / CH₃OH 32.02621 | 验算记录 | [derived]（理论精确质量，走 calc_exact_mass） |
| 案例验算 299 = C₁₆H₁₁O₆⁻、345 = C₁₇H₁₃O₈⁻ | 验算记录 | [derived-verified]（论文整数 m/z 与元素组成自洽） |
| 比值 >1.6 判 O-3（案例实测值 vs 表 3–4） | 结论（行 358-359） | 原始（论文案例实测 299/298 > 1.6） |

## 数值验算记录（2026-08-19）

| 项 | 结果 |
|----|------|
| 案例 1 自洽性 | 461−162 = 299 ✓；299 = C₁₆H₁₁O₆⁻（计算 299.05611）✓；比值 299/298 > 1.6 @35 eV 判 O-3 ✓ |
| 案例 2 自洽性 | 637−292 = 345 ✓；345 = C₁₇H₁₃O₈⁻（计算 345.06159）✓；330/329 = −CH₃• 相关 ✓ |
| 甲氧基精确值 | CH₃• 15.02348 / CH₄ 16.03130 / CH₃OH 32.02621 ✓ |
| 糖丢失 | −132.04/−146.06/−162.05（与 flavonoid-hram-diagnostics 同源一致）✓ |

## 已知局限（如实声明）

- Table 2 为**文献汇编**（论文自注），比值/强度阈值是文献值而非本研究原始标定——
  使用前建议用本地标准品标定（SKILL.md「第 0 步适配」）
- 论文 m/z 为**整数 u 级**（Q-TOF 未给精确质量）——精确归属必须走
  flavonoid-hram-diagnostics 或 calc_* 工具
- **SI 未收录**：64 个注释化合物全表（Table S-2）、机理图（S-10~S-14）、案例谱图
  （S-15/S-16）在补充材料，本 skill 未含——需要时补采
- 案例 1 的 m/z 269 诊断碎片论文未给元素组成——只收录"4′-OCH₃ 诊断碎片"结论，
  不做精确质量推断

## 边界声明（去重）

| 相邻 skill | 边界 |
|------------|------|
| flavonoid-glycoside-msms | 该库正离子碎裂规律/环裂解命名（名义质量）；本库负离子比值/强度判别规则 |
| flavonoid-hram-diagnostics | 该库精确质量碎片表 + 正离子糖苷丢失；本库负离子位置/键连接/碰撞能维度 |
| flavonoid-msms / msms-decode | 苷元判据 / 通用理论，不涉及糖缀合物异构判别 |
