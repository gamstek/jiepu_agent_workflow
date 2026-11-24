# 注释置信度与结构确证指南

## 1. 谱库匹配率的现实（最重要锚点）

**MS/MS 谱库匹配目前只能匹配已知物质约 2-5%**（综述引 da Silva 2015 "Illuminating the dark matter in metabolomics"）。含义：

- 网络里 95%+ 的节点**没有直接谱库匹配**——它们靠 NAP 传播、MS2LDA 亚结构、MolNetEnhancer 层次化获得注释
- 因此 MN 产出的绝大部分是 **putative（候选）级注释**，不是确证
- 谱库完备度直接决定网络可解释比例——这是 MN 的技术天花板之一

## 2. 注释置信度分级（输出纪律）

| 级别 | 依据 | 表述 |
|------|------|------|
| L1 确证 | NMR 确证（含标准品/定向分离） | "identified / characterized" |
| L2 高置信候选 | 谱库匹配 + 标准品比对（含 RT） | "confirmed by standard" |
| L3 候选 | 谱库匹配（无标准品）或 NAP 传播 + 碎裂规则支持 | "putatively annotated" |
| L4 亚结构级 | MS2LDA 主题 / 质量亏损过滤 / 分子家族归属 | "substructure-level / family-level" |

**纪律**：报告按级标注，L3/L4 不许写成"鉴定"。跨级过渡只能靠 NMR（或标准品 RT+谱双证）。

## 3. 异构体处理（MN 软肋的补法）

- cosine 相似度分不开：**位置异构体**（如 C-6 vs C-8 糖苷位）、**立体异构体**（如 p-香豆酰化的 E/Z）、**构型异构体**
- FBMN 的补强信息：保留时间（RT）、同位素模式、离子迁移谱（IMS）数据——FBMN 才能对比这些维度
- 双离子化模式 MS/MS：正负联合谱增强异构体区分（Ginkgo 案例：p-香豆酰化黄酮醇糖苷构型异构体成功区分）
- 异构体区分失败时：网络会把异构体连成强边簇——**不要把簇内不同异构体当同一化合物**；用保留行为/色谱分离确认（与 glucuronide-saponin-msn 的 tigloyl/angeloyl 教训同构：谱不可分 → 换色谱/NMR）

## 4. MS-targeted isolation（MN → 确证的标准路径）

```
① CLMN/FBMN 从全谱数据中定位新骨架候选簇（putative 新化合物）
② 按网络节点质量/特征做定向分离（mass-targeted isolation）
③ 1D/2D NMR 表征 → 确证结构 → 回链网络节点
```

**案例（Christia vespertilionis 叶）**：CLMN 从叶提取物全局 MS/MS 谱中 putatively 鉴定 60 个代谢物（含 20 个黄酮）→ 定向分离两个未知 mono-C-glycosylflavone-O-pentoside → NMR 确证为 apigenin-6-C-β-glucoside-4′-O-α-apiofuranoside 与 apigenin-6-C-β-[(4″,6″-O-dimalonyl)-glucoside]-4′-O-α-apiofuranoside（apigenin-6-C-β-glucoside 的新衍生物）。

**意义**：MN 的价值不止于去重复化——它**理性化了分离流程**（不再盲目分离），把分离资源导向真正的新骨架，加速完整结构表征。

## 5. 定量能力边界

- **CLMN：无定量能力**（输入仅 MS/MS 谱）
- **FBMN：相对定量**（特征表含峰面积）——Vicia 案例即用 FBMN 对三个样品（花/果/干草药）的黄酮糖苷做相对丰度比较，识别主要循环代谢物
- 绝对定量仍需标准曲线（目标性定量不在 MN 能力内）

## 6. 与碎裂规则 skills 的衔接（本 skill 与下游的接口）

```
MN 输出：候选节点（含谱图、家族簇、注释级）
   │
   ▼ 对每个 L3 候选节点：
用化合物类碎裂规则 skill 逐条核对谱图证据：
  - 黄酮糖苷类 → flavonoid-glycoside-msn（O-糖苷位判别等）
  - 异黄酮 → isoflavone-msms
  - 多酚类 → polyphenol-class-scoring-ms2
  - 三萜皂苷 → glucuronide-saponin-msn / prenyl-saponin-msms
  - 精确质量归属 → calc_* / HRAM 工具
  符合 → 升级为 L2（多重证据候选）；冲突 → 降级或挂起
```

**纪律**：MN 的"家族簇归属"可以给化合物类 skill 提供**先验**（簇内已知节点是什么类 → 未知节点大概率同类），但**不能替代碎裂规则验证**——簇归属错误会传播（NAP 传播沿边走，一条错边传一片）。
