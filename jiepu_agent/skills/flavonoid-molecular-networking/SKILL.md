---
name: flavonoid-molecular-networking
description: 黄酮非靶向 MS/MS 数据的分子网络（MN）注释工作流——GNPS 平台、CLMN/FBMN 选型、IIMN/BMN 扩展、NAP/MolNetEnhancer/DEREPLICATOR/MS2LDA 注释工具组合、注释置信度分级与陷阱。触发词：分子网络、molecular networking、GNPS、FBMN、CLMN、IIMN、BMN、去重复化 dereplication、非靶向代谢组学、批处理谱图注释、MS-targeted isolation。与各黄酮碎裂规则 skill（flavonoid-glycoside-msn 等）分工：MN 负责数据集级组织与候选簇，碎裂规则负责单节点谱图确证。
---

# 黄酮分子网络（Molecular Networking）注释工作流

来源：David et al., *Integrating LC-MS/MS and Molecular Networking for Advanced Analysis and Comprehensive Flavonoids Annotation*, J. Sep. Sci. 2025, 48(7)（综述）。

本 skill 蒸馏自该综述**第 3-5 章**（MN 方法学层）；第 2 章（LC-MS 去重复化、A+/B+ 诊断离子）与 flavonoid-glycoside-msn / flavonoid-ms3-annotation 重叠，**未蒸**（见 references/provenance.md 边界声明）。

## 定位：jiepu_agent 解谱体系中的哪一层

```
非靶向原始数据（LC-MS/MS 批处理）
        │  ← 本 skill：数据集级组织与注释工作流
        ▼
分子网络（分子家族簇 + 候选节点 + 注释传播）
        │  ← 下游：各碎裂规则 skill 确认单个节点
        ▼
化合物结构判定（flavonoid-glycoside-msn / isoflavone-msms / ...）
```

**核心思想**：结构相似的分子 → MS/MS 谱相似（cosine 相似度 0-1）→ 网络聚类成"分子家族"簇。MN 解决手工逐谱检查在大数据集下不可行的问题，实现快速去重复化与新化合物发现。

## How to Use

1. 拿到非靶向数据集先问：**单样品/小样本数还是多样本复杂集？** → [rules/workflow-selection.md](rules/workflow-selection.md)（CLMN vs FBMN 选型 + IIMN/BMN 扩展）
2. 定好工作流后搭平台组合：GNPS 核心 + 四注释工具各自定位与组合策略 → [rules/gnps-toolchain.md](rules/gnps-toolchain.md)
3. 对网络结果做注释与置信度判断：谱库匹配率现实（2-5%）、异构体策略、MS-targeted isolation 流程 → [rules/annotation-guidance.md](rules/annotation-guidance.md)
4. 遇到具体植物/家族案例，查案例模式库找可复用的策略模板 → [rules/case-patterns.md](rules/case-patterns.md)
5. 出结果前过一遍陷阱清单（嵌合谱/质量精度/误簇）→ [rules/limitations.md](rules/limitations.md)

## 硬性规则（先读）

1. **先选型再开工**：数据集复杂度决定工作流——单样品快速概览用 CLMN；多样本、异构体区分、相对定量必须 FBMN。选错型是 MN 应用最常见错误
2. **FBMN 不是 CLMN 的升级版，是适用范围不同**：FBMN 对多样本色谱漂移敏感、计算成本高；CLMN 无定量能力、异构体区分受限（Table 2 七维对比，workflow-selection.md 第 1 节）
3. **谱库匹配率只有 2-5%**：网络里绝大多数节点靠注释传播/亚结构推理获得"putative"级结论——**置信度必须分级声明，不许把候选当确证**（annotation-guidance.md 第 1-2 节）
4. **异构体是 MN 的软肋**：靠 cosine 相似度分不开位置异构体/立体异构体——用 FBMN 的 RT/同位素/IMS 信息，或用双离子化模式 MS/MS 增强
5. **MS-targeted isolation 是 MN 最高的落地价值**：MN 定位"新骨架候选簇"→ 定向分离 → NMR 确证（案例：Christia 两个新 C-糖苷）。这是从"putative"升级到"确证"的唯一路径
6. **谱质量决定网络质量**：质量精度差 → 误簇 + 假注释；嵌合 MS2 谱（共洗脱）→ 污染节点。出网络前先过质量过滤

## 与相邻 skill 的边界

| 相邻 skill | 分工 |
|------------|------|
| batch_msms.py | 批处理谱图提取/解析脚本；本 skill 是其非靶向数据组织与注释的方法学指南 |
| flavonoid-glycoside-msn / flavonoid-ms3-annotation / flavonoid-comprehensive-annotation | 单节点（候选化合物）谱图确证的碎裂规则；本 skill 负责先产生候选节点与家族簇，不重复碎裂规则 |
| isoflavone-msms | 异黄酮专属碎裂规则，处理 MN 簇内异黄酮节点的下游确证 |
| polyphenol-class-scoring-ms2 | 多酚类评分；MN 家族簇可作为其输入的候选池 |
| msms-decode | Domon-Costello 命名理论（MSⁿ 谱图解读），用于 MN 节点谱的解读 |

## 质量声明

- 综述为**二次文献**（案例数据均来自引用文献），本 skill 的"规则"为工作流决策与方法学归纳，数值锚点（匹配率 2-5% 等）来自综述引文
- GNPS 具体默认参数（cosine 阈值、质量容差数值）综述未给出——凡涉及均按行业惯例补齐并标 `[derived]`，使用前按实际平台版本校准
- 案例表中的化合物家族-技术对应是**模式提炼**，不是硬性规则（同家族不同复杂度数据集可能选不同工作流）
