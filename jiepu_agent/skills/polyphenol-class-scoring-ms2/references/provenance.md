# 溯源表 — polyphenol-class-scoring-ms2

## 资源信息

| 字段 | 值 |
|------|----|
| resource_id | cerrato2020-talanta-120573 |
| 标题 | A new software-assisted analytical workflow based on high-resolution mass spectrometry for the systematic study of phenolic compounds in complex matrices |
| 作者 | Cerrato A, Cannazza G, Capriotti AL, Citti C, La Barbera G, Laganà A, Montone CM, Piovesana S, Cavaliere C |
| 期刊 | Talanta 209 (2020) 120573，DOI: 10.1016/j.talanta.2019.120573 |
| 源文件 | `/root/gamstek/agent/方法/黄酮类化合物裂解-A new software-assisted analytical workflow based on high-resolution mass.docx`（SI，完整 13 表）+ 同名 `.pdf`（正文） |
| 蒸馏日期 | 2026-08-19（resource2skill） |
| 文本抽取 | docx XML 结构化解析（13 个 w:tbl 全部提取，无 OCR）；正文 pdftotext |
| 仪器条件 | Orbitrap（Thermo），TOP-5 DDA，HCD stepped NCE，70k/35k FWHM @200，隔离窗 2 m/z，ESI 正/负 |

## 范围声明

本 skill 蒸馏**类打分碎片体系（Table S4–S13）+ 数据库构建规则（Table S1 + 正文 §2.4）
+ Compound Discoverer 工作流参数（Table S2 + 正文 §2.5）**。**未蒸馏**：应用章节
（工业大麻 147 化合物列表，Table S15/S16 在 PDF SI 尾部，为结果数据非规则）、
鞣花单宁/原花青素的鉴定细节（正文结果讨论）、样品前处理。

## 规则 → 来源映射

| 规则/条目 | 来源位置 | 状态 |
|-----------|----------|------|
| Table S4 flavone 打分碎片（4 苷元 × 15 通道） | SI 表 S4（docx 表 3） | 原始（全量验算见下） |
| Table S5 flavonol 打分碎片（7 苷元 × 19 通道） | SI 表 S5（docx 表 4） | 原始（含分页续表，已合并） |
| Table S6 flavanone / S7 flavanonol / S8 flavanol | SI 表 S6–S8（docx 表 5–7） | 原始 |
| Table S9 isoflavone / S10 anthocyanin | SI 表 S9–S10（docx 表 8–9） | 原始（S10 Peonidin 错误已修正，见验算） |
| Table S11 cannflavin（−Prenyl 68 u 链） | SI 表 S11（docx 表 10） | 原始（C₂₁H₂₀O₆/C₂₆H₂₈O₆ 母离子已验算） |
| Table S12 HBA / S13 HCA 打分碎片 | SI 表 S12–S13（docx 表 11–12） | 原始 |
| Table S1 base units（31 母核 + 20 糖/醛/酸精确质量） | SI 表 S1（docx 表 0） | 原始 |
| 数据库构建规则：苷元 × 1–3 糖 + 酸酯；鞣花单宁 ≤5 没食子酰/HHDP；原花青素 2–5 聚体；45,567 条 | 正文 §2.4（pdftotext 行 208–258） | 原始（归纳） |
| CD 工作流参数：5 ppm / 0.2 min / C₁₀₀H₁₅₀O₅₀ClNNa / 加合离子清单 / 同位素拟合 ≥90% / 类打分 0% 过滤 | 正文 §2.5 + SI 表 S2（docx 表 1） | 原始 |
| 采集参数：TOP-5 DDA、70k/35k、AGC 200k/100k、隔离窗 2 m/z、动态排除 3 s | 正文 §2.3 | 原始 |

## 数值验算记录（2026-08-19）

**全量验算**：S4–S13 全部母离子（[M+H]⁺/[M−H]⁻/[M]⁺）共 61 项对照理论精确质量
（C 12.000000 / H 1.007825 / O 15.994915 / N 14.003074；质子 1.007276，电子 0.000549）：

| 结果 | 数量 |
|------|------|
| ±3 ppm 内自洽 | 60 |
| 不符 | 1 |

**唯一不符（文档错误，已在规则文件修正）**：
- Table S10 Peonidin [M]⁺ = 317.0663 → 理论 C₁₆H₁₃O₆⁺ = **301.0707**
  （Peonidin = 3′-OCH₃-cyanidin）。317.0663 实为 **Petunidin** 值
  （C₁₆H₁₃O₇⁺ = 317.0656，±2 ppm）——Peonidin 列错填了 Petunidin 的质量；
  同表 [M−CH₃]⁺ 302.0428（Peonidin 列）亦对应 C₁₆H₁₃O₇⁺−CH₃ 系，
  同源错行。规则文件用 301.0707 标注 [derived-corrected]。

**抽验**（RDA/环裂解碎片，±3 ppm）：151.0036（1,3A⁻）、153.0186（1,3A⁺）、
137.0237（0,2B⁺）、167.0339（0,2A⁺）、133.0295（1,3B⁻）、139.0392（flavanol 1,3A⁺）、
125.0244（1,4A⁻）、178.9985（1,2A⁻）——全部自洽。
**cannflavin 母离子**：C₂₁H₂₀O₆ [M+H]⁺ 369.1338 ✓（calc 369.1338）、
C₂₆H₂₈O₆ [M+H]⁺ 437.1958 ✓（calc 437.1958）。

## 已知局限（如实声明）

- **打分权重的仪器依赖**：全部权重来自单台 Orbitrap（HCD stepped NCE）——
  跨平台强度会漂移，第 0 步需本地标定
- **表 S14–S16 未收录**（标准品验证统计、大麻 147 化合物列表）——结果数据，
  非规则；需要时从 PDF 补采
- 碎片通道的**机制解释**论文未逐条给出（打分表只给数值）——判别要点为
  蒸馏时归纳，环裂解符号机制走 flavonoid-cring-cleavage
- S1 中 "Narigenin" 等拼写为原文如此（应为 Naringenin）；"Hydroxyferulyc acid"
  同——已按原文收录，不影晌数值

## 边界声明（去重）

| 相邻 skill | 边界 |
|------------|------|
| flavonoid-hram-diagnostics | 该库 27 条碎片表为**碎片→归属**视角（Jia 2019）；本库为**类打分/判类**视角（强度权重即打分系数）——同一 m/z 可能都出现，但用途不同；本库专收 C 环饱和类/花青素/酚酸/异戊烯基，不重复收录其 27 条 |
| flavonoid-cring-cleavage | 该库解释 C 环裂解命名与机制；本库只引用 1,3A/0,2B 等符号收表，机制不展开 |
| flavonoid-glycoside-msn / -isomers | 糖缀合物判别（位置/连接/乙酰基）不走本库；本库打分针对去糖后的苷元谱 |
| isoflavone-msms | 该库异黄酮碎裂规律（正离子）；本库 S9 为打分权重视角，互补不重复 |
| flavonoid-msms / msms-decode | 苷元判据 / 通用理论；本库为类打分体系（含黄酮外多酚类） |
| flavonoid-qsrr-rt | Table S3 的 32 标准品 RT 已在本库 database-workflow 引用为校准点来源，未复制数据 |
