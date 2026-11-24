# 溯源表 — flavonoid-molecular-networking

## 资源信息

| 字段 | 值 |
|------|----|
| resource_id | jssc.70230-david-2025 |
| 标题 | Integrating LC-MS/MS and Molecular Networking for Advanced Analysis and Comprehensive Flavonoids Annotation |
| 作者 | Priscillia Ann David, Anis Irfan Norazhar, Mohamad Shazeli Che Zain |
| 单位 | Universiti Sains Malaysia（USM）+ Universiti Teknologi MARA（UITM），Malaysia |
| 期刊 | Journal of Separation Science 2025, 48(7), jssc.70230（REVIEW ARTICLE，14 页 + 91 篇参考文献） |
| 年份 | 2025-07（Web of Science 下载 2026-01-19） |
| 源文件 | `/root/gamstek/agent/方法/综述-J of Separation Science - 2025 - David - Integrating LC‐MS MS and Molecular Networking for Advance Analysis and.pdf` |
| 蒸馏日期 | 2026-08-19（resource2skill） |
| 文本抽取 | pymupdf 直接提取（PDF 完好，15 页含封面），全文 79,837 字符 → `/tmp/jss_molnet.txt` |
| 关键词 | flavonoids \| isomers \| mass spectrometry \| molecular networking |

## 范围声明

本 skill 蒸馏**第 3-5 章**（MN 方法学层：工作流选型、GNPS 工具链、案例模式、局限）。**未蒸馏**：
- **第 2 章**（LC-MS/MS 去重复化应用与局限：A+/B+ 诊断离子、O/C 糖苷、在线库比对、基质效应）——与 flavonoid-glycoside-msn（阿布拉江 2006）及 flavonoid-ms3-annotation 等碎裂规则 skill 高度重叠，去重决定不蒸
- 第 1 章引言中黄酮生物合成背景（shikimic acid/phenylpropanoid 途径）——纯背景概念，无可执行规则
- 综述 91 篇参考文献的具体实验细节（案例数值仅作模式提炼引用）

## 规则 → 来源映射

| 规则/条目 | 来源位置 | 状态 |
|-----------|----------|------|
| 核心思想（结构相似 → 谱相似 → 网络聚类） | 第 3 章引言（正文第 255-280 行区） | 原始 |
| cosine 相似度（0-1，考虑匹配碎片数/相对强度/母离子精度；Δm/z 移位匹配） | §3.1（正文 336-370 行区） | 原始 |
| MS-Cluster 共识谱去重 | §3.1 | 原始 |
| 网络元素语义（节点/边粗细/自环节点/簇） | §3.1 | 原始 |
| CLMN 四步工作流 + Cytoscape 可视化 | §3.1（Figure 3 说明） | 原始 |
| FBMN 预处理六步（降噪→色谱图→解卷积→同位素过滤→对齐→缺口填充） | §3.1（MZmine 步骤） | 原始 |
| FBMN 上传文件约定（.csv + .mgf） | §3.1 | 原始 |
| 特征工具 MZmine/XCMS/MS-DIAL | §3.1、IIMN 段 | 原始 |
| FBMN 适用少量样品、多样本对齐困难、计算成本 | §3.1（引 [52]） | 原始 |
| **CLMN vs FBMN 七维对比表** | **Table 2**（正文 861 行区） | 原始（核心表） |
| IIMN（MS1 形状相关层、加合物/同位素/源内碎片合并、2021 Schmid、玉米羟基肉桂酸案例、3 网络输出 .graphml） | §3.2 IIMN 段（Figure 4A） | 原始 |
| BMN（2018 Dorrestein、Pearson 相关活性分数、节点大小/饼图语义、Morinda 案例 16 化合物 + loganic acid + kaempferol-3-O-rutinoside） | §3.2 BMN 段（Figure 4B） | 原始 |
| GNPS 平台（在线工作流、自动谱库去重复化、数据共享） | §3 引言（正文 320 行区） | 原始 |
| NAP/MolNetEnhancer/DEREPLICATOR/MS2LDA 四工具定位 | §3 引言 + §3.1 后段 + Moringa/Equisetum 案例 | 原始 |
| **谱库匹配率 2-5%** | §5.1（引 da Silva 2015 [83]） | 原始（数值锚点） |
| 质量精度定义 + 亚 ppm（Orbitrap/FT-ICR）vs Q/TOF | §5.1（引 [80-82]） | 原始 |
| 仪器间谱不一致 + 嵌合 MS2 谱 | §5.1（引 [84]） | 原始 |
| 计算资源需求 | §5.1 | 原始 |
| 多组学整合展望 | §5.2 | 原始 |
| **Table 1 全量案例映射**（14 植物行 + Table 2 引用） | Table 1（正文 480-860 行区） | 原始（二次文献数据） |
| MS-targeted isolation 流程 + Christia 案例（60 代谢物/20 黄酮、两个新 apigenin 衍生物 NMR 确证） | §4 后段（正文 900 行区，引 [67]） | 原始 |
| 双离子化模式 + 质量亏损过滤前置增强 | §4 后段（综述明确"newly proposed strategies"） | 原始 |
| P1-P6 策略模式提炼 | 蒸馏归纳（基于 Table 1 行间规律） | **[derived]**（归纳自案例表，非论文原文条款） |
| 置信度 L1-L4 分级 | 蒸馏归纳（基于 §5.1 匹配率现实 + 案例 NMR 确证惯例） | **已标注**（分级体系为通用惯例，论文未给出该命名） |
| GNPS 具体默认参数（cosine 阈值、质量容差数值） | 综述未给出 | **缺失**——使用时按平台版本默认 + 文献校准，记录为 `[derived]` |
| 与碎裂规则 skills 的衔接纪律 | 蒸馏设计（基于 jiepu_agent 既有 skill 体系） | **[derived]**（非论文内容，属技能库集成设计） |

## 数值/事实核对（2026-08-19）

- 案例数值抽查与原文一致：Adenocalymma 63 个糖缀合物 ✓、Ginkgo 70 化合物 ✓、甘草 1301 化合物 ✓、Brassica 45 黄酮 ✓、山楂 74 化合物（3 quercetagetin + 5 槲皮素/山奈酚衍生物 + 6 原花青素）✓、Christia 60 代谢物/20 黄酮 ✓、Morinda 16 潜在活性化合物 ✓、匹配率 2-5%（da Silva 2015）✓、FBMN 2018/IIMN 2021/BMN 2018 时间线 ✓
- 引用文献号与文内一致（[16] Hwang 2003 等——本 skill 未涉及）

## 已知局限（如实声明）

- **综述级二次文献**：Table 1/2 案例数据全部转引自原文文献——本 skill 的案例模式（P1-P6）是归纳提炼，单案例细节以原文为准；引用原文文献时需回到原论文核对
- **无具体 GNPS 参数**：cosine 阈值、质量容差、最小匹配峰数等默认参数综述未给——参数使用须按实际平台（GNPS/MZmine 版本）校准并记录 `[derived]`
- 置信度分级（L1-L4）与衔接纪律为本技能库集成设计（[derived]），非综述内容
- 综述发表于 2025-07，内容截至引文年份（最新引文 2023）——2024-2025 的 MN 方法学进展（如新型传播算法）未覆盖
- 第 2 章 LC-MS 去重复化部分未蒸（重叠），若需黄酮诊断离子规则请走 flavonoid-glycoside-msn 等

## 边界声明（去重）

| 相邻 skill/脚本 | 边界 |
|-----------------|------|
| flavonoid-glycoside-msn / flavonoid-ms3-annotation / flavonoid-comprehensive-annotation / isoflavone-msms | 碎裂规则层（单谱图确证）；本 skill 是数据集级工作流层（候选产生与组织）——互补不重叠。本 skill 明确不重复 A+/B+ 诊断离子等内容 |
| polyphenol-class-scoring-ms2 | 多酚类评分规则；MN 家族簇可作为其候选池 |
| msms-decode | Domon-Costello 命名理论（谱解读）；MN 节点谱解读时互引 |
| glucuronide-saponin-msn / prenyl-saponin-msms | 皂苷类规则；MN 可应用于任何天然产物类（非黄酮专属）——本 skill 案例以黄酮为主，方法学部分通用 |
| batch_msms.py | 批处理谱图提取解析脚本；本 skill 为其非靶向数据组织与注释提供方法学指南 |
