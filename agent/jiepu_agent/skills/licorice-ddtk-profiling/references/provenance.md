# 溯源表（Provenance）

**资源 ID**：jpba.2015.06.020（Jiang ZZ, Wang YF*, Zhu Y, Zhang L, Chai X, Jiang MM*, Shan LH.
*Dose-dependent targeted knockout methodology combined with deep structure elucidation
strategies for Chinese licorice chemical profiling*. J. Pharm. Biomed. Anal. 115 (2015)
130-137. DOI: https://doi.org/10.1016/j.jpba.2015.06.020）
**PDF 文件**（三件一体，页码 = PDF 打印页 = 期刊页）：
- 主文：`/root/gamstek/agent/方法/Dose-dependent targeted knockout methodology combined with
  deep structure elucidation strategies for Chinese licorice chemical profiling.pdf`（p1-8）
- SI-01：`...-SI01.pdf`（p1-45，Table S1 化合物 1-232 全表 + 缩写表 p36-38 + Fig S1-S5）
- SI-02：`...-SI-02.pdf`（p1-91，232 化合物碎裂途径图）
**蒸馏方式**：resource2skill 流程（本地 PDF 全文提取 → f_θ 蒸馏 → 五道质检门），2026-08-18。
**版权**：Elsevier 订阅期刊（2015，非开放获取）；内部知识沉淀用途，公开分发需先确认授权。

## 规则 → 来源映射

页码 = 期刊页 = PDF 页。status: 原始 = 论文原文数值；[derived] = 蒸馏时归纳层。

| 规则 | 原文来源 | 页码 | 验证方式 |
|------|---------|------|---------|
| DDTK-1 三浓度 3/9 倍稀释 | §2.2.1 | p2 | 原文明确（serial three and nine fold） |
| DDTK-2 ≥50% BPI 阈值 | §2.3 | p2 | 原文明确（abundance ≥50% base peak intensity） |
| DDTK-3 heart-cutting 流程 | §2.3.3 | p2 | 原文明确（六通阀 + 阀切换时间 = BPI 峰保留时间） |
| DDTK-4 排废时间窗 | §2.3.3 | p2 | 原文逐窗转录（负 11 + 正 7 窗） |
| DDTK-5 效果 50→232 | §1 + §3.1 | p1, p4 | 原文明确 |
| SES-1 六策略 a-f + 数量 | §3.2.1-3.2.6 + Table S1 表注 | p4-7, SI-01 p36 | 原文明确（27/29/27/31/53/51） |
| SES-2 MS-NMR COSY 流程 | §2.2.2 + §2.4 + 化合物 6 例 | p2-4 | 原文明确（fraction 0 前 5 min；5 mg/10 mL；30 mg/0.5 mL） |
| SES-2 化合物 6 解析数值 | §3.2.2 + Fig 3 | p4 | δ 6.99/6.64/3.39/2.92、m/z 209.0477/165.0576/121.0673/93.0349 |
| SES-3 三条洗脱规律 | §3.2.3 | p4 | 原文明确（三条规律逐条转录） |
| SES-4 数学策略（84.0808/98.0964/250.1433/204.1370） | §3.2.4 + Fig 5 | p4-5 | 原文明确（化合物 4 例） |
| SES-5 缩写表 | Table S1 表注 | SI-01 p36-38 | 全表摘要；完整表在 SI-01 |
| SKL-1 骨架特征碎片 137.0233/135.0088/119.0502 | §3.2.3 | p4 | 原文明确 |
| SKL-1 苷元 257.0814/255.0667 | Table S1 化合物 45/86/87/88 | SI-01 p8, p15-16 | 原文表格 |
| SKL-2 洗脱规律（同 SES-3） | §3.2.3 | p4 | 原文明确 |
| SKL-3 糖基丢失质量 | Table S1 全表 | SI-01 p2-35 | 原文大量碎片；质量值为 [derived] 换算（162.05/132.04/176.03/146.06） |
| SKL-4 核对清单 | 全规则归纳 | — | [derived]（每步数值原文） |
| SF-1 亚硫酸盐 −H2SO3 系列 | Table S1 化合物 7/8/10-12/15-18/26/28/31/33/59 | SI-01 p3-10 | 原文碎片转录（499/631/661/793/337 系列） |
| SF-2 甘草碱 144.1015/84.0809/70.0648 | Table S1 化合物 20-27/35-37/46/48-49/61/65-67/69/71/73/75-78 等 | SI-01 p4-15 | 原文碎片转录；84.0808 calc 值 §3.2.4 原文 |
| SF-3 反例（有机酸生物碱早期 tR） | Table S1 化合物 1-6 | SI-01 p2 | 原文表格（tR < 5 min） |
| SAP-1 三类糖链特征碎片 | §3.2.5 + Table S1 | p5, SI-01 p11-28 | 351.0564/193.0348 原文明确；497.1143/339.0927/321.0822/175.0243 原文明确（化合物 186 等） |
| SAP-2 皂苷元回推 | 由 SAP-1 + Table S1 | p5 | 流程 [derived]；29 皂苷元 Fig S4（SI-01 p42）；示例数值原文 |
| SAP-4 与 prenyl-saponin-msms 边界 | — | — | [derived] 分工声明 |
| OTH-1 C-苷 HOD/OD 系列 | Table S1 化合物 19/32/34/44 | SI-01 p4, p6, p8 | 原文碎片转录（595.1673/593.1552/563.1397） |
| OTH-2 香豆素/异黄酮/查尔酮 | Table S1 化合物 196/191/94/199 等 | SI-01 p23, p25, p31-32 | 原文碎片转录 |
| OTH-3 prenyl 正离子 −IB/−IP/−MBE | Table S1 化合物 181-183/195/208 等 | SI-01 p28-33 | 原文碎片转录（−56/−68/−70 为 [derived] 换算） |
| OTH-4 对照品 27 个 | §2.1 + §3.2.1 | p2, p4 | 原文明确（14 购买 + 13 分离） |
| COND-1~5 全套条件 | §2.3.1-2.4.2 | p2-3 | 原文明确（梯度/电压/温度/锁质谱/p-HPLC/NMR 参数） |

## 已知限制（诚实声明）

1. **Table S1 232 化合物全表未转录进本 skill**（体积与版式解析风险）；需要查具体
   化合物时直接读 `方法/...-SI01.pdf` 第 2-35 页（表头每页重复，按 No. 号定位），
   SI-02 是其碎裂途径图集
2. **prenyl 正离子 −56/−68/−70 与 prenyl-saponin-msms 负离子 −55/−69/−86 不同**，
   两个体系并存（极性差异），引用时注意极性上下文——这是文献间真实差异，
   不是转录错误
3. 皂苷元 29 个结构图在 SI-01 Fig S4（p42，图片模态），本 skill 未内嵌结构图，
   只给回推流程
4. DDTK 排废时间窗为本文体系皮肤值；跨仪器/梯度必须重测（DDTK-2 已立为硬规则）
