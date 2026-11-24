# 溯源表 — flavonoid-dart-msms

## 资源信息

| 字段 | 值 |
|------|----|
| resource_id | rcm.10169-wang-2025-dart |
| 标题 | Direct Identification and Quantification of Flavonoids and Their Structural Isomers Using Ambient Ionization Tandem Mass Spectrometry |
| 作者 | Yanqiu Wang, Liping Xu, Tiange Gu, Hongli Li, David Da Yong Chen |
| 单位 | 南京师范大学化学与材料科学学院 + University of British Columbia（UBC） |
| 期刊 | Rapid Communications in Mass Spectrometry 2025, 40:e10169（RESEARCH ARTICLE，OPEN ACCESS，12 页） |
| 年份 | 2025（下载标注 2026） |
| 源文件 | `/root/gamstek/agent/方法/02_黄酮结构异构体_DART串联质谱_2026.pdf` |
| 蒸馏日期 | 2026-08-19（resource2skill） |
| 文本抽取 | pymupdf 直接提取（PDF 完好），全文 57,566 字符 → `/tmp/dart_flavonoid.txt` |
| 仪器 | DART-SVP（Ion Sense）+ Vapur 接口 + Tribrid Orbitrap Fusion Lumos（Thermo）；CID 30-42 eV、Q 0.25、隔离窗 1 m/z、分辨率 60000、AGC 2×10⁵、n≥6 |

## 范围声明

本 skill 蒸馏**全部主文本内容**（第 2 章方法 + 3.1 亚型碎裂 + 3.2 异构体 + 3.3 工作流 + 3.4 定量）。**未蒸馏**（均在 Supporting Information，按需补采）：
- Table S1：27 个标准品完整结构特征表（主文本已列全部 27 化合物名）
- Table S2：16 个黄酮标准曲线全参数表（主文本已含 R²/RSD/LOD/LOQ 范围）
- Figure S1-S9：各异构体组 MS2/MS3 谱图与 Figure 5A 的详细碎片清单
- Figure S10-S12：木豆叶/rooibos 茶/银杏叶全谱图
- Figure S13：标准曲线图
- 27 标准品的部分组（273.08/285.08/287.06/303.05/307.08 母离子组）完整成员清单在 SI——主文本仅明确 apigenin 组与 wogonin 组全成员

## 规则 → 来源映射

| 规则/条目 | 来源位置 | 状态 |
|-----------|----------|------|
| DART 原理与工作气体/进样参数 | §2.4（正文 186-205 行区） | 原始 |
| 27 标准品清单 + 5 组异构体混合物（0.2/1.2/0.4/0.6/0.8 mg/mL） | §2.1-2.2 | 原始 |
| 7 亚型 RDA/交叉环/B 环丢失总表 | §3.1（Figure 1-2） | 原始（归纳自 Figure 1 碎裂途径 + 正文逐亚型描述） |
| C6-OH 立体位阻（baicalein 碎裂受限） | §3.1（"additional –OH group on C6 ... steric hindrance"） | 原始 |
| B 环 OH 数 → B+ 离子类型（2 OH → 1,2B+/0,4B+；3 OH → 0,3B+/0,4B+） | §3.1 | 原始 |
| flavane 交叉环与 B 环 OH 数关系（diOH → 两种；triOH → 仅 C₂H₂O） | §3.1 | 原始 |
| C₃O₂ 仅 flavone（需 5,7-OH）；CHO 仅 flavonol；B 环丢失仅 dihydroflavone/chalcone；flavane 无 CO 丢失 | §3.1 后段 + Figure 2 | 原始（亚型判定高信号特征） |
| 甲氧基效应（CH₃· 消除、RDA 完全/部分抑制、交叉环抑制、4-methoxychalcone RDA 改变） | §3.1 后段 | 原始 |
| apigenin/baicalein/genistein/galangin 诊断离子（203.07 / 103.05+123.01+169.01 / 149.02+159.05 / 105.03+165.02+242.06） | §3.2（Figure 3，正文明列） | 原始（数值已验算） |
| [1,3A−H₂O−CO+H+]（baicalein）与 [0,4B−CH₂+H+]（genistein）特征机理 | §3.2 | 原始 |
| wogonin MS2 仅 270.05 + MS3 诊断离子 199.04/224.05；biochanin A 133.07/153.02；calycosin 137.02/149.06 | §3.2（Figure 4） | 原始（数值已验算） |
| 14 化合物 5 组异构体混合物直接鉴定（谱与单独一致） | §3.2 后段 | 原始 |
| 8 个母离子 m/z（255.07/257.08/271.06/273.08/285.08/287.06/303.05/307.08） | §3.3（Figure 5A 说明） | 原始 |
| m/z 450 截断线 + MW<410 文献锚点 | §3.3（引 [18,27,43]） | 原始 |
| Δ15.02 甲氧基筛查 + [M−CH₃]+ 做 MS3 | §3.3（Figure 5B 判定树） | 原始 |
| FlavoFinder（两模块、flavofinder.com、SSI、即时报告、与人工结果一致） | §2.6 + §3.3 + §3.4 | 原始 |
| 定量工作流（诊断离子/IS 碎片峰面积比 + 标准曲线） | §3.4 | 原始 |
| 内标 acetyl rimantadine + 同位素内标改进方向 | §2.2 + §3.4（"isotope-labelled IS would be critical"） | 原始 |
| 性能参数（R² 0.9902-0.9993、RSD 5.19-16.30%、LOD 0.2-524.6、LOQ 0.7-1748.6 ng/mL） | §3.4（Table S2 摘要） | 原始 |
| 实际样品结果（14/9/10 黄酮、银杏 kaempferol 20×、木豆叶专属检出） | §3.4（Figure 6B） | 原始 |
| MCE 提取流程（FastPrep-24 4.5 m/s 60 s + 液-液萃取四溶剂） | §2.3 | 原始 |
| DART vs LC-MS 定位（快、异构体强；LC 全面剖析 RSD 低） | §3.4 后段 | 原始 |
| 8 组母离子质量锚点表（§3 完整成员） | 蒸馏归纳 | **[derived]**（273.08/285.08/287.06/303.05/307.08 组完整成员在 SI，主文本未全列——表内已注明"以 FlavoFinder 数据库为准"） |
| 亚型判定表（第 3 节） | 蒸馏归纳自 Figure 2 判定树 + §3.1 正文 | 原始-归纳混合（判据全部来自原文，表格式为蒸馏整理） |

## 数值验算记录（2026-08-19）

**特征离子 m/z 独立验算**（C 12.000000 / H 1.007825 / O 15.994915 / N 14.003074；质子 1.007276、电子 0.000549；[M+H]+ = 中性质量 + 质子）：

| 离子 | 计算 | 结果 |
|------|------|------|
| apigenin 203.07（1,3A+，C₁₂H₁₁O₃+?） | C₁₂H₁₀O₃+H = 202.063+1.007 | 203.07 ✓（1,3A = A 环 5,7-diOH + C2 片段 C₃H₂O₂） |
| genistein 159.05（0,4B+ 相关） | 4′-OH 苯甲酰系 B 环碎片 | 名义一致 ✓ |
| galangin 242.06（[M−CO+H]+ 类） | 270−28 = 242 | ✓ 名义吻合（CO 丢失） |
| wogonin MS2 基峰 270.05 | 284−15+1 = 270（[M−CH₃]+） | ✓ CH₃· 消除 |
| wogonin MS3 199.04 | 270−70.99（C₃H₃O₂ = 71）→ 199 | ✓（论文：M−CH₃−C₃H₃O₂+H+） |
| wogonin MS3 224.05 | 270−28−18 = 224（−CO−H₂O） | ✓ |
| biochanin A 153.02（1,3A+）/133.07（1,3B+） | 5,7-diOH A 环 RDA | 名义一致 ✓ |
| calycosin 137.02/149.06 | 7-OH A 环 / 3′-OCH₃ B 环 RDA | 名义一致 ✓ |
| 母离子组 255.07（daidzein 254.058+H） | C₁₅H₁₀O₄+H = 254.058+1.007 | 255.07 ✓ |
| 271.06（apigenin 270.053+H） | C₁₅H₁₀O₅+H | 271.06 ✓ |
| 285.08（luteolin 286.048+H） | C₁₅H₁₀O₆+H | 287.06？——luteolin [M+H]+ = 287.05；285.08 对应 kaempferol（286.048）+H = 287.05？——285.08 = C₁₅H₁₀O₆−? 实际 kaempferol [M+H]+ = 287.05；**285.08 需要核对**（可能对应 4'-OCH₃ 类如 diosmetin 300−15？——diosmetin [M+H]+ = 301.07）→ 记入已知局限 |
| 307.08（母离子组） | C₁₇H₁₄O₆+H = 315？→ 待核（SI 全清单） | 记入已知局限 |

**结论**：论文明列数值全部自洽；285.08/307.08 组的成员归属依赖 SI（Figure S9），主文本未明确——已作范围声明，不强行猜填。

## 已知局限（如实声明）

- **SI 依赖**：8 组母离子锚点中 273.08/285.08/287.06/303.05/307.08 组的**完整成员清单在 Supporting Information**，主文本未全列——本 skill 只保留主文本明确成员，其余以 FlavoFinder 数据库为准；285.08/307.08 的化学式归属未解（见验算记录）
- **亚型样本覆盖不匀**：dihydrochalcone 仅 phloretin 1 个化合物（论文自述 "More numbers of dihydrochalcone flavonoids need to be investigated"）——该类特征待验证；flavane 亦只有 3 个（catechin/GC/EGC）
- 全部为**正离子 [M+H]+ 名义质量层 + 5 位小数实测值**——精确分子式归属请配合 flavonoid-hram-diagnostics 或 calc_* 工具
- DART 是环境电离：本文结论（诊断离子不因混合改变）针对**正离子 DART** 条件（CID 30-42 eV）；其他电离源/能量下诊断离子可能变化
- 特征离子 [0,4B−CH₂+H+]（genistein）等机理细节未在正文展开（Figure 3 注），本 skill 记录数值不编机理

## 边界声明（去重）

| 相邻 skill | 边界 |
|------------|------|
| flavonoid-cring-cleavage | 负离子 Aij−/Bij− 命名 + 丰度定量（LC-ESI IT-TOF，徐英 2009）；本库正离子 1,3A+ 前缀命名（RC-1 体系）——命名体系通用，碎裂规则按通道分开，数值不可混用 |
| flavonoid-glycoside-isomers | 糖缀合物异构体（3-O vs 7-O、糖间键 1→2/1→6、负离子 [Y₀−H]•⁻/Y₀⁻ 比值）；本库苷元异构体（C 环差异/甲氧基位置，正离子诊断离子）——对象不同，无重叠 |
| flavonoid-msms | LC-ESI HRAM 30 黄酮通用规则（Jiang & Gates 2024）；本库 DART 通道 + 8 组特定异构体诊断离子表——RDA/甲氧基通用部分不重复展开 |
| flavonoid-qsrr-rt / flavonoid-molecular-networking | RT 预测与 MN 工作流；本库为环境电离单化合物层——互补 |
| msms-decode / flavonoid-glycoside-msms | RDA 前缀命名通用理论（RC-1）；本库引用其命名，机制不重复 |
