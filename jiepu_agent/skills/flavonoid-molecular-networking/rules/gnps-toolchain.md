# GNPS 平台与注释工具链

## 1. GNPS 平台（Global Natural Products Social Molecular Networking）

- 全球跨实验室协作建立的**分子网络与数据共享 web 平台**（免费在线工作流）
- 核心功能：在线生成分子网络 + **自动去重复化**——实验 MS/MS 谱与 GNPS 谱库中积累的全部参考谱自动匹配
- 标准化工作流 + 数据库共享 → 数据可比较、可复现，促进跨实验室透明协作

## 2. 四注释工具定位（GNPS 生态）

| 工具 | 定位 | 作用 |
|------|------|------|
| **NAP**（Network Annotation Propagation） | 网络内注释传播 | 把已知节点的注释沿着网络边传播到未知节点——网络相似度即结构相似度，已知→未知推理 |
| **MolNetEnhancer** | 分子家族层次化 | 将分子网络按化学类别/结构层次组织，扩展注释覆盖面（案例：Equisetum 中黄酮成为主要代谢物即靠它揭示） |
| **DEREPLICATOR** | 肽类快速去重复 | 对已知化合物类别（尤其非环肽类）自动化快速去重复化，排除已知干扰 |
| **MS2LDA** | 亚结构挖掘 | 从 MS/MS 谱中无监督挖掘"亚结构主题"（fragment motifs）——同一类化合物共享的碎片模式，支持子结构推断 |

**关键认知**：四工具解决不同问题——NAP 解决"网络里没匹配库的节点怎么注释"（传播），MolNetEnhancer 解决"网络太乱怎么分层"（组织），DEREPLICATOR 解决"已知类怎么快速排除"（去重），MS2LDA 解决"新化合物的亚结构从哪来"（挖掘）。**按网络瓶颈选工具，不是四个全上**。

## 3. 组合策略（案例验证过的搭配模式）

| 组合 | 适用 | 案例 |
|------|------|------|
| CLMN + MolNetEnhancer | 扩大植物化学谱覆盖 | Equisetum arvense（黄酮成为主要代谢物） |
| CLMN + NAP + DEREPLICATOR + MS2LDA + MolNetEnhancer | 全面注释 + 亚结构推理 | Moringa oleifera（多样黄酮指纹亚结构揭示） |
| FBMN + NAP | 去重复化 + 半定量 + 传播注释 | Vicia tenuifolia（花/果/干草药用部位黄酮糖苷半定量） |
| FBMN + 双离子化模式 MS/MS | 异构体区分精度提升 | Ginkgo biloba（p-香豆酰化黄酮醇糖苷构型异构体区分，70 化合物注释） |
| CLMN + NMR | 新结构确证 | Christia vespertilionis / litchi / Casearia arborea |
| FBMN + BMN | 活性导向化合物预测 | Morinda lucida（16 个潜在活性化合物） |
| FBMN + MS2LDA + 标准品比对 | 大规模快速表征 + NMR 确认 | Glycyrrhiza uralensis（1301 化合物快速表征，3 个 C-糖苷 NMR 确认） |

## 4. 前置增强技术

- **双离子化模式 MS/MS**（dual ionization mode）：正负离子模式谱联合进 FBMN——增强注释覆盖与准确性，**特别用于构型异构体区分**（Ginkgo 案例）
- **质量亏损过滤**（mass defect filtering）前置 FBMN：按质量亏损窗口筛选目标类化合物特征后再建网络——复杂富黄酮提取物中提升注释覆盖与准确性（综述明确提出"newly proposed strategies"）

## 5. 平台使用纪律

- 上传文件约定：FBMN 用 .csv（特征表）+ .mgf（谱摘要）；BMN 的 .csv 供活性评分、.mgf 供 FBMN
- 谱库匹配只在覆盖范围内有效——匹配率现实只有 2-5%（见 annotation-guidance.md 第 1 节），工具链的价值在于把"未匹配节点"也利用起来（传播/亚结构/层次化）
- GNPS 具体参数默认值（cosine 阈值、质量容差等）综述未给出——按平台当前版本默认 + 参考文献校准，标 `[derived]` 记录
