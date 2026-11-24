---
name: flavonoid-comprehensive-annotation
description: "黄酮 UHPLC-DAD-HRAM-MS 全面注释计算工作流（FlavonQ-2.0v：四超类逐步分类 + 负离子 [M-H]- 特征碎片三态裁决 + UV-vis 分类算法层 + 加标/蓝莓验证数据集与失败盲区）。蒸馏自 Zhang M, Sun J, Chen P, Anal. Chem. 2017（美国农业部 Beltsville，FlavonQ-2.0v：主论文正文 + 支撑材料 SI 21 页）。触发场景：负离子模式黄酮注释/自动识别管线设计；'把每个峰按超类分类再找候选'的类优先工作流；花色苷/黄酮/黄烷酮/异黄酮四超类判别顺序；同 m/z 异构候选裁决（Y0- 苷元负离子 Match/No Match）；DAD+MS 联合注释与紫外特征带判类（305-390/450-550 nm）；黄酮 UV-vis 定量（代表物外标法）；FlavonQ 工具相关复现与结果解读；蓝莓等花色苷富集样本的注释。与既有 skill 边界：本 skill 只覆盖负离子 [M-H]- 模式的类优先注释工作流与验证数据；正离子 [M+H]+ RDA 诊断离子（153/167/151 等）见 flavonoid-msms、flavonoid-glycoside-msms（亚类判定流程 SD 组）；MS3 剥糖定苷元见 flavonoid-ms3-annotation；保留时间异构体判别见 flavonoid-qsrr-rt；多甲氧基黄酮正离子规则见 flavonoid-pmf-msms。本 skill 的数值全部来自主论文正文（Table 1/2、算法层）与 SI 加标（表 S2/S3）和蓝莓（表 S4）实测验证，是现有 skill 库中唯一的负离子苷元 [M-H]- 特征碎片数据集。"
---

# Flavonoid Comprehensive Annotation Workflow（黄酮全面注释计算工作流）

**Source**: Zhang M, Sun J, Chen P. *Development of a Comprehensive Flavonoid Analysis
Computational Tool for UHPLC-DAD-HRAM-MS Data*。USDA-ARS Beltsville, Anal. Chem. 2017,
89:7388-7397。工具名 FlavonQ-2.0v。蒸馏范围：**主论文正文**（算法层：UV-vis 分类、
PDR 波长优化、定量、基准；本文档）+ **SI 21 页**（表 S1 分类顺序 / 表 S2-S3 加标验证 /
表 S4 蓝莓验证）。
**Generated**: 2026-08-19（resource2skill 蒸馏：先 SI，后主论文增量补齐；f_θ 无视觉
模式：图像页仅登记不提取）

## 核心思想

FlavonQ-2.0v 的注释策略是**类优先（class-first）**：先把每个峰分到 4 个超类之一
（A flavone/flavonol/HAD、B flavan/flavanol/flavanone/flavanonol、C anthocyanin、D
isoflavone），再在类内用「精确质量 → 分子式 → 候选生成（每个候选带预期特征碎片
离子）→ MS2/MSn 特征碎片三态裁决」确定候选归属。**类归属可走两条通道**：纯 MS
数据按 CO 组 PDR 决策表（SI 表 S1）先验排序；DAD+MS 联合数据用 UV 特征带直接判类
（UV 组）。本 skill 提供：可复现的仪器方法与前处理（AC 组）、四超类分类顺序决策
数据（CO 组）、紫外分类算法层（UV/CL 组：特征带、PDR 波长优化、SIMCA/FOAM 行为）、
负离子 [M-H]- 特征碎片离子验证表（NQ 组）、识别管线与候选排序（FW 组）、UV-vis
定量代表物法（QT 组）、工具基准与库规模（BM 组）、蓝莓/多植物验证与失败盲区（CS 组）。

## 使用方式（第 0 步：确认适用条件）

1. **确认数据形态**：负离子模式 HRAM-MS + 数据依赖 MSn（MS2/MS3/MS4）；m/z 100-1500。
   正离子谱 → 本 skill 的 NQ 表不适用，转 flavonoid-msms / flavonoid-glycoside-msms。
2. **确认任务形态**：峰注释/候选裁决/管线设计/定量方案。若任务只是单个已知化合物的
   碎裂机理 → 用 msms-decode / flavonoid-msms 的规则，不走本工作流。
3. **DAD 数据在不在手**：有 UV-vis 谱 → 类归属用 UV 组特征带 + CL 组分类器逻辑
   （跨类异构、肩峰警告按 UV-5 处理）；纯 MS → 直接按 CO 组顺序 + NQ 组裁决。
   定量（QT 组）只在有 DAD 数据时可用。
4. 流程：先 `rules/classification-order.md`（类归属）→ `rules/diagnostic-ions-neg.md`
   （苷元离子裁决）→ `rules/workflow.md`（管线）→ `rules/cases.md`（已知盲区对照）；
   涉及紫外分类读 `rules/uv-classification.md`，定量读 `rules/quantitation.md`，
   工具对比/选型读 `rules/benchmark.md`。数值查表用 `references/char_fragment_lookup.py`
   （或 calc_* 工具核对精确质量）。

## 硬性规则（摘要，细则在各 rules/ 文件）

- **CO-3 分类顺序**：四超类按 C→D→A/B 逐步分类（花色苷最先、黄酮/黄烷酮最难最后分）；
  表 S1 给出 12 种顺序的 PDR 值，最优序的最小 PDR = 0.35
- **UV-1 特征带判类**：305-390 nm 肉桂酰带 → flavone/flavonol/HAD；450-550 nm 可见带
  → 花青素；同 m/z 跨类异构（pelargonidin-3-O-glc / genistein-4'-O-glc /
  apigenin-7-O-glc 型）MS 分不出时靠 UV 带
- **UV-3/4 波长优化**：只优化起始 WL（≥250 nm 为特征区），200→500 nm 逐 1 nm 扫
  301 组；取 min PDR 最大者（PDR 越大类间分离越好）
- **CL-2 逐步分类优势**：常规 SIMCA 99.3%/FOAM 95.6% → 逐步策略 100%/100%
- **NQ-1 三态裁决**：特征碎片列 = 候选的**预期**特征离子；(Match) = MS2/MSn 谱中观测到；
  (No Match) = 未观测到（候选拒绝）；(No MSn) = 无 MSn 数据（保留但不可验证）
- **NQ-2 苷元表**：O-糖苷 Y0- 苷元负离子是裁决主键（如 609.1456→301 quercetin、
  447.0927→285 kaempferol、595.1663→287 eriodictyol、255.0657→135 liquiritigenin）
- **NQ-10 判别对**：269.0450 峰查 151（apigenin 型）与 169（baicalein 型）两个 1,3A−
  子离子区分异构
- **NQ-7 花色苷负模式**：[M-H]- = flavylium 阳离子式 − 2H；奇数 H 公式提示花色苷
- **NQ-9 质量门槛**：本数据集分子式匹配全部 |error| ≤ 5.2 ppm（观测 -5.2 ~ +3.6 ppm）
- **FW-6 候选排序**：前体+碎片双匹配优先 → 其余按质量误差升序
- **QT-1 定量代表物**：rutin→HAD/黄酮/黄酮醇苷、catechin→flavan-3-ols/原花青素、
  hesperetin→黄烷酮、cyanidin-3-O-glc→花青素、genistein→异黄酮（外标+摩尔响应因子）
- **BM-1 基准**：25 黄酮 top-1 正确 18/25（UV+MS）vs METLIN 2-3、MetFrag 5-6；
  top-5 25/25；平均候选 4.5 vs 26.5——类优先+双匹配显著收窄候选
- **CS-2 头号盲区**：花色苷可被偶 H 中性公式解释截胡（447.0927/477.1033 两峰判错）；
  偶 H/奇 H 双解释并存时，先证伪非花色苷解释；其上游根因是肩峰 UV 畸变（UV-5）
- **CS-3 盲区**：复杂酰化/丙二酰化花色苷识别不稳定（3 例中 2 例无法识别）
- **CS-7 验证**：五植物准确率 88.9-100%（uncertain 峰单列，不计入分母）
- 数值来源：主论文正文（Table 1/2、算法层，status: 原始）与 SI（表 S1-S4）；归纳层
  标 [derived]（见 provenance.md）

## 文件地图

- `rules/acquisition.md` —— AC 组：UHPLC-PDA-HRAM-MS 完整方法参数（复现级）+ 前处理/数据转换
- `rules/classification-order.md` —— CO 组：四超类定义 + PDR 矩阵 + 最优顺序
- `rules/uv-classification.md` —— UV/CL 组：紫外特征带判类 + PDR 波长优化 + 分类器行为（主论文算法层）
- `rules/diagnostic-ions-neg.md` —— NQ 组：负离子特征碎片离子验证表（加标实测）+ 判别对
- `rules/workflow.md` —— FW 组：识别管线 6 步 + 候选排序 + 输出语义 + 未知峰处理
- `rules/quantitation.md` —— QT 组：UV-vis 定量代表物法
- `rules/benchmark.md` —— BM 组：METLIN/MetFrag 基准对比 + 库规模 + 局限
- `rules/cases.md` —— CS 组：蓝莓 37 峰验证统计 + 失败案例 + 盲区 + 五植物准确率
- `references/char_fragment_lookup.py` —— 可执行查表（[M-H]- → 候选苷元/特征碎片）
- `references/provenance.md` —— 溯源表（规则 → 页码 → 状态）
