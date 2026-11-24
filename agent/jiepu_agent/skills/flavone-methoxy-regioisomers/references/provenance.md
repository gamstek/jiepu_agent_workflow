# 溯源表 — flavone-methoxy-regioisomers

## 资源信息

| 字段 | 值 |
|------|----|
| resource_id | ansa.202100016-noreen-2021 |
| 标题 | Isolation, separation, identification, and quantification of bioactive methylated flavone regioisomers by UHPLC-MS/MS |
| 作者 | Hafiza Noreen, Edward N. Smith, Muhammad Farman, Tim D.W. Claridge, James S.O. McCullagh |
| 单位 | Quaid-i-Azam University（巴基斯坦）+ University of Oxford（英国） |
| 期刊 | Analytical Science Advances 2021, 2(7): 364-372（Full Article，9 页） |
| 年份 | 2021-04（接收） |
| 源文件 | `/root/gamstek/agent/方法/03_甲基黄酮位置异构体_UHPLC-MS-MS_2021.pdf` |
| 蒸馏日期 | 2026-08-19（resource2skill） |
| 文本抽取 | pymupdf 直接提取（PDF 完好），全文 38,625 字符 → `/tmp/meflavone_iso.txt` |
| 仪器 | Waters Acquity UPLC + Xevo G2-S Q-TOF；负离子 ESI；CID 20-40 eV ramp；隔离窗 1.0 m/z；AGC 1e5、Max IT 50 ms、Loop count 5 |

## 范围声明

本 skill 蒸馏**全部主文本**（3.1 鉴定、3.2 MS/MS 判别、3.3 定量、4 结论）。**未蒸馏**：
- Supporting Information（Table N1 产物离子相对丰度全表、Table N2 NMR 数据全表、Figure N1-N10 谱图、5 浓度重现性图）——本 skill 数值以主文本明列为准，SI 按需补采
- 引言药理综述部分（diosmetin/chrysoeriol 生物活性文献——背景层，不蒸）
- 手性色谱替代方案细节（结论仅提及）

## 规则 → 来源映射

| 规则/条目 | 来源位置 | 状态 |
|-----------|----------|------|
| [M−H]⁻ 299.0560/299.0554（C₁₆H₁₂O₆，±1.34 ppm）+ 二聚体 599.1192/599.1186 | §3.1（正文 258-290 行区） | 原始（已验算 ✓） |
| RT 5.02 vs 5.04 min（差 0.02 min 可复现）+ 混合进样双峰重叠 | §3.1 | 原始 |
| 甲基化位点保留排序 7 > 3′(5′) ≈ 4′ > 3 > 5 | §3.1（引 [20-22] 文献经验规则） | 原始（引文经验规则） |
| 产物离子 m/z 相同、丰度差异判别（256：36.16% vs 9.97%；227：7.49%） | §3.2 + SI Table N1 | 原始（36.16/9.97 在主文本明列） |
| 母离子相对丰度 3.53 vs 1.09 | §3.2（Figure 3 说明） | 原始 |
| m/z 256 = [M−H−CH₃·−CO]⁻；227 = [M−H−CH₃·−CO−CHO]⁻ | §3.2（Scheme 1） | 原始（名义 ✓；精确值重算） |
| 1,3A⁻ 151 / 1,3A⁻−CO₂ 107（含完整 A 环 + O1/C4/O4；Ma et al. 命名） | §3.2 | 原始（名义 ✓；精确值重算） |
| 1,3A⁻ 未甲基化 → 甲基在 B 环（A 环 2 OH 判定） | §3.2 | 原始 |
| RDA 碎片保留甲基于原环 | §3.2（"retained the methoxy group at the original methylated ring"） | 原始 |
| CO 丢失 C 环 C-4 位理论上更有利 | §3.2（Scheme 1 机理） | 原始（机理为论文推断） |
| C5/C7 甲基化排除（NMR A 环 H-6/H-8 meta 偶合 2.1 Hz 佐证） | §3.2（引 [16] + NMR） | 原始 |
| 定量：LLOD 1.26/LLOQ 4.22 µg/mL、线性 5-100、y=128507x−107121、R² 0.991、r 0.995 | §3.3 | 原始 |
| 同元素组成异构体离子化能力相似假设 | §3.3（引 [29]） | 原始 |
| 1.60 mg/10 g 植物材料（用 diosmetin 标准品定量 chrysoeriol） | §3.3 | 原始 |
| NMR/NOESY 确证甲氧基位置 | §3.2 + §4 | 原始 |
| 手性色谱替代 vs UHPLC-MS/MS 实用路径 | §4 结论 | 原始 |
| 丰度判别条件纪律（同条件/triplicate/多浓度） | §3.2（重现性验证设计） | 原始-归纳 |
| 组合证据链纪律（RT→MS→NMR 三层） | 蒸馏归纳 | **[derived]**（流程为论文实际执行顺序的整理） |
| UV Band II 辅助信号（251 宽 vs 252 尖、222 nm） | §3.1（Figure 1 描述） | 原始（低置信辅助） |

## 数值验算记录（2026-08-19）

**OCR 系统性偏移声明（重要）**：论文 PDF 文本层中**碎片离子精确小数存在系统性 +0.15 Da 偏移**（已独立验证：母离子 299.0560 正确 0.4 mDa，但全部产物离子偏移 0.14-0.15 Da）。疑似 PDF 文本转换层错误——**本 skill 一律以重算精确值 + 论文名义质量为准**：

| 离子 | 论文文本值 | 重算值 | 偏移 | 结论 |
|------|-----------|--------|------|------|
| [M−H]⁻ | 299.0560 | 299.0556 | 0.4 mDa | ✓ 可信 |
| [M−H−CH₃·]⁻ | 284.1743 | 284.0321 | −142 mDa | ✗ 用重算值 |
| [M−H−CH₃·−CO]⁻ | 256.1845 | 256.0372 | −147 mDa | ✗ 用重算值 |
| [M−H−CH₃·−CO−CHO]⁻ | 227.1854 | 227.0345 | −151 mDa | ✗ 用重算值 |
| 1,3A⁻ | 151.1565 | 151.0031 | −153 mDa | ✗ 用重算值 |
| 1,3A⁻−CO₂ | 107.1619 | 107.0133 | −149 mDa | ✗ 用重算值 |

（重算基于：C 12.000000 / H 1.007825 / O 15.994915；[M−H]⁻ = 中性质量 − 1.007276 − 0.000549；CH₃· 15.0235、CO 27.9949、CHO 29.0027、CO₂ 43.9898；1,3A⁻ = C₇H₃O₄⁻ 151.0026 与 C₇H₄O₄⁻ 之差的说明：1,3A⁻ 为 5,7-diOH A 环含 O1/C4/O4——质量平衡 151.003 ≈ A 环 C₆H₂(OH)₂ + C₃H₂O₃ 组合，论文未给离子式，本表按质量反推名义一致）

**名义质量核对**：299/284/256/227/151/107 全部与论文一致 ✓；丰度 36.16%/9.97%/7.49%/8.50%/6.12%、母离子 3.53/1.09 与主文本一致 ✓

## 已知局限（如实声明）

- **单案例对**（diosmetin/chrysoeriol 一对）——3′ vs 4′-OCH₃ 的丰度判别规律是否适用于其他甲氧基位置异构体对**未经验证**；泛化使用时必须按方法学链自建标定
- **丰度判别的仪器依赖性**：36.16% vs 9.97% 是 Xevo G2-S Q-TOF + 20-40 eV ramp 条件下数值——跨仪器/能量需重新标定
- OCR 精确小数偏移（见上）——已重算；若用户拿到原版 PDF 可复核
- 机理细节（为何 3′-OCH₃ 使 [M−H−CH₃·−CO]⁻ 更强）论文未完全展开——本 skill 按数值规律使用，不编机理
- 5 位甲基化（5-OCH₃）与 3 位甲基化在排序规则中的位置（5 位受氢键约束）为文献经验，非本篇实测

## 边界声明（去重）

| 相邻 skill | 边界 |
|------------|------|
| flavonoid-dart-msms | 正离子 DART 甲氧基组（诊断离子 + MS3 策略，不同亚型组）；本库负离子同亚型 B 环 3′/4′-OCH₃ 丰度判别——判别原理不同，互补不重叠 |
| flavonoid-cring-cleavage | Ma et al. Aij⁻ 命名体系一致（机制不重复）；本库增量：甲基化环判定 + 丰度判别 + RT 排序 |
| flavonoid-msms | 通用 30 黄酮 HRAM 规则（含 CH₃·/CH₄ 归属）；本库专一对深度案例，无规则层重复 |
| flavonoid-qsrr-rt | QSRR 模型 vs 经验排序——RT 排序规则可作 QSRR 特征参考 |
| flavonoid-glycoside-isomers | 糖缀合物异构体（对象不同）；本库苷元甲氧基位点 |
