# 溯源表（Provenance）

**资源 ID①（SI）**：ac-si.flavonq2.0.2017（Zhang M, Sun J, Chen P. *Development of a
Comprehensive Flavonoid Analysis Computational Tool for Ultrahigh-Performance Liquid
Chromatography-Diode Array Detection-High Resolution Accurate Mass-Mass Spectrometry Data*
— Supporting Information. Food Composition and Methods Development Lab, USDA-ARS,
Beltsville, MD. Anal. Chem. 2017, 21 页）

PDF 文件：`/root/gamstek/agent/方法/SI-Development of a Comprehensive Flavonoid Analysis
Computational Tool for Ultrahigh-Performance Liqui.pdf`（21 页，PDF 页码 = 正文页码）

**资源 ID②（主论文，2026-08-19 增量补齐）**：ac-main.flavonq2.0.2017（同上作者与
篇名正文，Anal. Chem. 2017, 89:7388-7397，10 页）

PDF 文件：`/root/gamstek/agent/方法/黄酮-Development of a Comprehensive Flavonoid Analysis
Computational Tool for Ultrahigh-Performance Liquid Chromatography-Diode Array
Detection-High-Resolution Accurate Mass-Mass Spectrometry Data.pdf`（10 页正文；下载时
xref 损坏，经 Ghostscript 修复后提取文本）
**蒸馏方式**：resource2skill 流程（本地 PDF 文本层提取 → f_θ 蒸馏 → 五道质检门），
2026-08-19（先 SI，后主论文增量）。f_θ 无视觉能力：图 S1（METLIN 碎裂谱）、图 S2
（蓝莓色谱图）、图 S3（GUI）、主论文图 1-6 仅登记未提取内容。
**版权**：ACS（Anal. Chem.）订阅制期刊（主论文）+ 通常可公开下载的 SI；内部知识
沉淀用途，公开分发需先确认。
**主论文补齐记录**：初版 skill 蒸馏对象仅为 SI，SKILL.md 曾声明"主论文算法层缺失、
本地无、不臆造"。2026-08-19 获得主论文全文后增量蒸馏补齐：新增 UV/CL 组（紫外特征
带、PDR 波长优化、SIMCA/FOAM 行为、逐步分类策略）、QT 组（定量）、BM 组（基准对比、
库规模）、FW-6/7、NQ-10、CS-7、AC-5；原 SI 规则全部保留。SIMCA/FOAM 方法概述
（SI p3-4）为概念性背景，未入可执行规则。

## 表号不一致说明（重要）

SI 目录（Contents）与正文表格编号错位一位：目录称 Table S1/S2/S3（加标 #1/加标 #2/
蓝莓），正文页眉为 Table S2/S3/S4（同一批表）。本 skill 按**正文页眉**编号引用：
表 S2 = 加标混合物 #1（p6-11），表 S3 = 加标混合物 #2（p12-15），表 S4 = 蓝莓（p17-18）。

## 规则 → 来源映射

页码 = PDF 页。status: 原始 = SI 原文数值/结构；[derived] = 蒸馏时归纳层。

| 规则 | 原文来源 | 页码 | 验证方式 |
|------|---------|------|---------|
| AC-1 色谱条件 | §UHPLC-PDA-MS instrument | p2 | 原文逐项（柱/流速/梯度 4→20→35→100% B） |
| AC-2 质谱条件 | 同上 | p3 | 原文逐项（负 ESI 全套参数） |
| AC-3 数据依赖 MSn | 同上 | p3 | 原文（最强离子 MS2/MS3/MS4，NCE 35%） |
| AC-4 方法适配纪律 | — | — | [derived] 归纳层（跨 skill 纪律一致） |
| CO-1 超类定义 | 表 S1 脚注 1 + 表 S2 脚注 1 | p4, p11 | 原文（A/B/C/D 文字定义） |
| CO-2 PDR 矩阵 | 表 S1 | p4 | 原文 12 序列 × 3 步数值完整转录 |
| CO-3 最优顺序 | 表 S1 脚注 3 | p4 | 原文（"Optimum sequence used in FlavonQ-2.0v program" = C→D→A/B） |
| CO-4 分离难度解读 | 表 S1 数值 + 脚注 2 | p4 | 原文判据（min PDR 越大越好）+ 数值比较 |
| CO-5 类优先策略 | — | — | [derived]（CO-2/3 的应用层归纳） |
| NQ-1 三态裁决 | 表 S2/S3 输出结构 | p6-15 | 原文 Match/No Match/No MSn 原文字样 |
| NQ-2 苷元总表 | 表 S2/S3 | p6-15 | 原文逐行（公式/质量/误差/前体/碎片+状态） |
| NQ-3 同前体判别对 | 表 S2 同式候选行 | p6-11 | 原文 Match/No Match 对照 |
| NQ-7 花色苷 [M−2H]− | 表 S4 Type C 行 | p17-18 | 原文公式（C21H21O12 等奇 H）+ m/z 回算 [derived 算术] |
| NQ-8 质量门槛 ±5 ppm | 表 S2/S3/S4 Error 列 | p6-18 | 全表统计（−5.7~+3.57） |
| NQ-9 查表纪律 | — | — | [derived] 归纳层 |
| FW-1 六步管线 | 表 S2/S3/S4 结构 | p6-18 | [derived] 管线层（工具输出反推） |
| FW-2 裁决位置 | 表 S2 例（hesperidin 块 285 Match） | p14 | [derived] 解释 + 原文行佐证 |
| FW-3 RT 顺序辅助 | 表 S4 峰 25/26/27/38 等 | p17-18 | 原文 RT 与人工核验对照 |
| FW-4 输出语义 | 表 S2 脚注 2、表 S4 全表 | p11, p17-18 | 原文（"and N isomers"/绿色/Unknown compound/-） |
| FW-5 落地建议 | — | — | [derived] 归纳层 |
| CS-1 37 峰统计 | 表 S4 | p17-18 | 全表转录（32 Y/2 N/3 -） |
| CS-2 失败模式（偶 H 截胡） | 表 S4 峰 9/10 + 对照 8/11 | p17 | 原文 N 判定 + 同 m/z 对照 |
| CS-3 酰化花色苷盲区 | 表 S4 峰 21/24/34 | p17-18 | 原文 "-"/Y 对照 |
| CS-4 游离苷元峰 | 表 S4 峰 37 | p18 | 原文 "-" 判定 |
| CS-5 同式不同组合 | 表 S4 峰 2/19/28 | p17-18 | 原文工具名 vs 人工核验对照 |
| CS-6 成功案例速查 | 表 S4 | p17-18 | 原文 Y 行归纳 |

## 主论文规则 → 来源映射（资源 ID②，2026-08-19 增量）

页码 = Anal. Chem. 2017 期刊页码（7388-7397），文本提取于修复后的本地 PDF。
status: 原始 = 主论文原文数值/叙述；[derived] = 蒸馏时归纳层。

| 规则 | 原文来源 | 页码 | 验证方式 |
|------|---------|------|---------|
| UV-1 特征带判类 | §Results and Discussion 首段 | p7390 | 原文数值（305-390 / 450-550 nm）+ 图 5C/D 实例 525 nm（p7392） |
| UV-2 弃用 200-220 nm | §PDR 波长优化 | p7391 | 原文（"dropping off the wavelength range between 200 and 220 nm…common practice"） |
| UV-3 起始 WL 优化 | §PDR 波长优化 | p7391 | 原文（Test-set-1…301 逐 1 nm；≥250 nm 特征区；小时 vs 秒） |
| UV-4 PDR 判据 | §PDR 波长优化 | p7391 | 原文（"larger PDR…better separation"；min PDR；关键对） |
| UV-5 肩峰 UV 畸变 | §Performance 段 | p7395 | 原文（peak 9/10 "UV−vis spectra were distorted by the close major peaks"） |
| CL-1 winner-takes-all | §SIMCA/FOAM 分类段 | p7391 | 原文三情形 (a)(b)(c) + 分类模式选择 |
| CL-2 逐步 vs 常规分类率 | §Step-wise 策略段 | p7392 | 原文数值（99.3%/95.6% → 100%/100%，留一法） |
| CL-3 部分类建模 | §PDR 波长优化段 | p7391 | 原文（purple broccoli 例） |
| CL-4 顺序选择依据 | §Step-wise 策略段 | p7392 | 原文叙述（C 首步 PDR 1.94 依据；数值见 CO-2） |
| QT-1 定量代表物 | §Quantitation | p7395 | 原文五类代表物逐一（rutin/catechin/hesperetin/cyanidin-3-O-glc/genistein） |
| QT-2 峰面积定量 | §Quantitation | p7395 | 原文（外部校准曲线 + 摩尔响应因子 + 自动输出） |
| BM-1 Table 1 基准 | Table 1 | p7393-7394 | 原文全表数值转录（top-1/top-5/候选数） |
| BM-2 puerarin 实例 | Table 1 讨论段 | p7394 | 原文（415.1029；METLIN 39 候选 28 位 / MetFrag 7 候选 5 位→3 位 / FlavonQ 19→5） |
| BM-3 库规模 | §In-House Database 段 | p7393 | 原文（5686 化合物、4283 有产物离子、弃 150 万虚拟库） |
| BM-4 MS 库局限 | §Table 1 讨论 + 库扩充段 | p7394 | 原文（单碎片谱无法区分异构；双模式多碰撞能理想库不可行） |
| FW-6 候选排序 | §In-House Database 段 | p7393 | 原文（双匹配优先 → 质量误差升序） |
| FW-7 未知峰标记/库扩充 | §In-House Database 段 | p7393 | 原文（flagged + manually identified and added） |
| NQ-10 apigenin/baicalein | §Performance 段 | p7395 | 原文（269.0450 -1.59 ppm；151 vs 169, 1,3A−） |
| CS-7 五植物准确率 | Table 2 | p7395 | 原文全表数值转录（89.7/97.9/88.9/100.0/92.0 + 脚注 a/b/c 语义） |
| AC-5 前处理/数据格式 | §Materials and Methods | p7389 | 原文逐项（250 mg/5.00 mL/60:40/60 min/5000g/0.45 μm/2 μL；MSGet/ProteoWizard） |

## 派生值清单（[derived]，不得冒充原始值）

1. AC-4 / CO-5 / FW-1 / FW-5 / NQ-9：流程纪律类归纳
2. NQ-7 的 "m/z = 阳离子式 − 2H" 算术关系（463.0877 ↔ C21H21O12 由 m/z 回算）
3. FW-2 的 285-Match 机制解释（"谱中存在即 Match"由 hesperidin 块多 Match 现象归纳）
4. CO-4 的"难度排序"解读（由 PDR 数值比较归纳；原文只给判据）
5. CS-2 的"先证伪奇 H 解释"建议（由失败案例归纳的应用层纪律）
6. 主论文增量（UV/CL/QT/BM 组 + FW-6/7 + NQ-10 + CS-7 + AC-5）全部为主论文原文数值
   或叙述，无新增 [derived] 归纳层

## 未提取内容登记

- 图 S1（p19）：三种黄酮的 METLIN Q-TOF MS2 碎裂谱（f_θ 无视觉，未提取）
- 图 S2（p20）：FlavonQ-2.0v 生成的蓝莓色谱图（分类与识别标注）
- 图 S3（p21）：FlavonQ-2.0v 图形界面截图
- 主论文图 1（p7389，黄酮类结构分类概览）、图 2（p7390，146 标准 UV 谱 + PCA 得分图）、
  图 3（p7392，逐步/常规分类流程图）、图 4（p7392，优化后 UV 谱 + 树状图）、图 5
  （p7392，PCA 得分图 + 峰 12 案例谱）、图 6（p7395，quercetin/morin/hieracin/
  pentahydroxyflavone 结构）——f_θ 无视觉，未提取；图 5C/D 的 525 nm 数值已入 UV-1
- SIMCA/FOAM 方法概述（SI p3-4）：概念性背景（分类器为闭源算法层；主论文已补齐
  行为语义 CL-1，但模型实现细节仍不在蒸馏范围）
