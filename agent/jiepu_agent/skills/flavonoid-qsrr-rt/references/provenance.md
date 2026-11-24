# 溯源表（Provenance）

**资源 ID**：jchromb.2025.124491（Sun C, Xiao M, Cui B, Mu L, Zhang S, Zhang X*, Shen S*.
*Identification of flavonoid isomers in Scutellaria baicalensis using QSRR modeling*.
Journal of Chromatography B 1254 (2025) 124491. DOI: https://doi.org/10.1016/j.jchromb.2025.124491）
PDF 文件：`/root/gamstek/agent/方法/2025-JPB-Identification of flavonoid isomers in Scutellaria
baicalensis using QSRR modeling.pdf`（11 页，PDF 页码 = 期刊页码 1:1）
**蒸馏方式**：resource2skill 流程（本地 PDF 全文提取 → f_θ 蒸馏 → 五道质检门），2026-08-18。
**版权**：Elsevier 订阅期刊（非开放获取）；内部知识沉淀用途，公开分发需先确认授权。
**模型源头**：QSRR 方程本体（Eq.1）来自前序工作 ref [10]（Sun S, Cui B, Kong F, *J. Pharm.
Biomed. Anal.* 240 (2024) 115929），本文做标品校准（Eq.2）与双组应用——本 skill 蒸馏
对象是**本文的校准-验证-应用闭环**，不溯回 ref [10]。

## 规则 → 来源映射

页码 = 期刊页 = PDF 页。status: 原始 = 论文原文数值；[derived] = 蒸馏时归纳层。

| 规则 | 原文来源 | 页码 | 验证方式 |
|------|---------|------|---------|
| QR-1 核心方程 | §4.4.2 + 式 (1) | p6 | 原文明确（5.6163/0.0469/−0.0984）；k' 定义 p5 §4.4.2 段 |
| QR-1 t0 = 0.93 | Table 2 表头 | p5 | 原文表格逐行 t0/min = 0.93 |
| QR-2 描述符计算流程 | §4.4.1 | p2, p5 | 原文明确（GaussView5/Molclus/MOPAC PM7/Gaussian B3LYP 6-31G*） |
| QR-3 描述符合理性核查 | Table 4/5 对比 | p7-10 | LV1700000 XAH=0 → RE 75.96% 被排除；核查层 [derived] |
| CA-1 校准流程 | §4.4.3 + §5.2.1 | p6-7 | 5 标品 Solution I + 回归 |
| CA-1 校准方程 | 式 (2) | p7 | 原文明确（y = 0.958x + 0.4459, R² = 0.9996） |
| CA-2 验证流程 | §4.4.4 + §5.2.2 | p6-7 | Solution II 5 标品 |
| CA-2 验证判据 | §5.2.2 首段 | p7 | 原文明确（RE 均 <10% → 可靠） |
| CA-3 失败处置 | §5.2.2 + §5.3 | p7-10 | 处置层 [derived]，触发条件原文（F1 案例） |
| DC-1 RE 公式 | Table 4-1~5-4 注 * | p7-10 | 最小 |RE| 判归属原文明确；**符号方向 [derived]**（由 4-2/5-2 数值回算 ±0.2pp 内一致） |
| DC-2 归属判据 | Table 4-1~5-4 表注 | p7-10 | 原文明确（* 号） |
| DC-3 失败判据 | §5.2.2 + §5.3 F1 段 | p9-10 | 原文明确（全 >10% 判非异构体；糖苷水解物结论） |
| DC-4 确认度分级 | §5.2.2 RE 数值 | p7 | 阈值分级 [derived]（10% 门槛原文，<3% 分级为归纳） |
| WF-1 分析条件 | §4.1–4.3 | p2, p5 | 5 ppm 分子式拟合误差原文明确（§4.3） |
| WF-3 t0 测定 | Table 2 | p5 | 0.93 min 原文 |
| COND-1 色谱条件 | §4.1 | p2 | 原文明确（55:45 等度/30 °C/0.3 mL/min/5 μL/GOLD C18 1.9 μm） |
| COND-2 质谱条件 | §4.2 | p2 | 原文明确（350/320 °C、3.5/3.2 kV、20/40/60 eV、100–1000 m/z） |
| COND-3 样品制备 | §3.3 | p2 | 原文明确（0.5 g/11 mL 55% 甲醇/35 min/0.22 μm） |
| COND-4 标品溶液 | §3.2 | p2 | 原文明确（5.0 μg·mL⁻¹、≥98%） |
| COND-5 软件工具链 | §1, §4.3, §5.1 | p1-2, p5, p7 | CD 3.3/mzVault/mzCloud/ChemSpider/Mass Frontier 7.0/OTCML 原文明确 |
| CASE-1 T 组案例 | Table 4-1/4-2/4-3 | p7-8 | 全表转录；归属 Hispidulin/Tectorigenin/Hydroxygenkwanin 原文明确 |
| CASE-2 F 组案例 | Table 5-1~5-4 | p8-10 | 全表转录；F2/F3/F4 归属原文明确 |
| CASE-3 F1 失败溯源 | §5.2.2 末段 + Fig. 8 | p9-10 | 原文明确（493.13428 → 331.08081，aurantio-obtusin 6-O-葡萄糖苷） |
| CASE-4 校准/验证数值 | Table 2/3 | p5 | 全表转录 |
| 全部 [derived] 标注 | — | — | 派生值均未冒充原始值；数值全部出自原文表格 |

## 已知限制（诚实声明）

1. **ES/XAH 精确定义未在本文展开**（依赖 ref [10]），本 skill 只转述计算工具链与
   本文数值表；需要从零算描述符时须先读 ref [10]
2. RE 公式符号方向为 [derived]（论文只写"RE(Lnk)"无公式）；|RE| 判据不受影响
3. 模型系数只对本实验体系（等度 55:45/30 °C/GOLD C18）有效——这是论文方法本身的
   边界，本 skill 已把"换条件必重新校准"设为硬性规则
