# 溯源表（Provenance）

**资源 ID**：10.1038/s41598-017-01390-3（Akimoto N, Ara T, et al. *FlavonoidSearch:
A system for comprehensive flavonoid annotation by mass spectrometry*.
Sci. Rep. 7 (2017) 1243，**CC BY 4.0 开放获取**）
**源文件**（主文 + 12 个 SI，已归档 方法/FlavonoidSearch-SI/）：
- 主文：`/root/gamstek/agent/方法/FlavonoidSearch- A system for comprehensive
  flavonoid annotation by mass spectrometry.pdf`（p1-9，含引言 IHD 启发式 /
  MSMS-aglycone / 欧芹应用 / 性能评估）
- SI 主文档：`FlavonoidSearch-SI-Methods_Figs_TabS4-S15-S18.pdf`（33 页，
  Methods 详细方法 + Fig S1-S3 + 表 S4-S18 文本版）
- MOESM2-12 表格 xls：TableS1_standards（101 标准品）/ TableS2_fragment_assignments
  （1,080 碎片归属）/ TableS3_msms_category_rule（124 类别）/ TableS5_char_fragments
  / TableS6_prediction_rule（预测规则 94×86 + Readme 5 步流程与脚注）/
  TableS7_FsDatabase / TableS8_O_substituents（419 取代基）/ TableS9_eval_standards
  / TableS16_instruments / TableS17_parsley（36 峰）/ TableS19_peak_freq

**蒸馏方式**：resource2skill 流程（PDF pdftotext -layout + xls xlrd 程序化提取 →
f_θ 蒸馏 → 可执行件自检 → 五道质检门），2026-08-18。
**版权**：CC BY 4.0，可自由复用（保留出处即可）。

## 规则 → 来源映射

| 规则 | 原文来源 | 页码/位置 | 验证方式 |
|------|---------|----------|---------|
| IH-1 IHD 公式 (2a+2−b)/2 | 主文 §Heuristics + SI Methods eq. (2) | 主文 p2；SI p6 | 原文明确 |
| IH-2 IHD 分级表（11.5/10.5/9.5/8.5 四档） | 主文 Table 3（逐类 IHD） | 主文 p3；S6 xls IHD 列 | 原文表格 + 可执行件 6 例自检复算 |
| IH-3 四条启发式（低 IHD→C 环裂解等） | SI Methods "Heuristics" | SI p5-6 | 原文明确（4 条逐条转录） |
| IH-4 表 S4 强度矩阵 | SI 表 S4 | SI p12-15 | 15 类 × 取代基组合强度摘要；全表在 SI pdf |
| MA-1 MSMS-aglycone 变换 | 主文 §Development of MSMS-aglycone | 主文 p3 + SI p4 | 原文明确（O-苷→OH；OH/OMe/C-型保留） |
| MA-2 MS2(苷元)≈MS3(O-苷) | SI Methods | SI p4 | 原文明确（"Essentially the same fragmentation…"） |
| MA-3 半靶向采集参数 | SI Methods | SI p5-6 | 原文明确（FT 100k/12.5k、IT top5/top2、动态排除） |
| MA-4 pseudo-MS3 降级 | 由 MA-2 + 常见源内碎裂实践 | — | [derived]（流程归纳，非论文原文步骤） |
| MC-1 分类维度（C3 链/Cb/Cc 等） | 表 S3 | S3 xls | 原文表格（124 类） |
| MC-2 16 类 IHD/S6 覆盖 | 表 S6 + 表 S3 | S6 xls | 程序化提取 67 行核对 |
| MC-3 2'-OH 查尔酮碎裂像黄烷酮 | 主文 §MSMS-category + ref 14 | 主文 p3 | 原文明确 + S6 行 ++ 模式复现 |
| FP-1 五步流程（Readme） | 表 S6 Readme sheet | S6 xls Readme | 原文逐字转录（含 rhamnocitrin 算例） |
| FP-2 56 丢失表 + A/B 环碎片 | 表 S6 表头行 r4/r5 + 全表 | S6 xls | **程序化提取嵌入可执行件**（0 转录） |
| FP-3 条件脚注 b-s | 表 S6 脚注行 | S6 xls r76-93 | 原文逐条转录 |
| FP-4 +/++ 语义 | 表 S6 Readme Step 3 | S6 xls | 原文明确（++ = 每次测量必现） |
| OS-1 增量=[XOH]−H2O | 表 S8 双列 + 主文欧芹应用 | S8 xls；主文 p7 | 原文表格列 + 峰核算（433.1135 等） |
| OS-2 novel 按全 [XOH]（C10H16O5=216.0998 等 5 例） | 表 S17 母离子−苷元核算 | S17 xls；主文 p7 | **基于 S17 逐峰验算的 [derived] 归纳**（论文未明写该规律句；735.2127 = 271.0601+162.0528+86.0004+216.0998 精确闭合） |
| OS-3 未知取代基推导流程 | 主文 §Detection of novel substituents | 主文 p7 | 原文明确（SciFinder 新颖性核查） |
| SC-1 Jaccard 打分公式 | 主文 eq. (1) | 主文 p3 | 原文明确 |
| SC-2 阈值 0.3/0 | 主文 §应用 + 表 S10 | 主文 p6-7 | 原文明确（>0.3 注释；>0 判别苷元） |
| SC-3 容差 FT 0.01 / IT 0.2 | 表 S10 | SI pdf | 原文表格 |
| SC-4 性能基准（70%/AUC 84%/对比） | 主文 §Performance | 主文 p4-5 | 原文明确（CFM-ID 74/MetFrag 66/FingerID 55） |
| SC-5 已知失败模式 | 主文 §讨论（O-苷误判 C-苷等） | 主文 p8 | 原文明确（主要假阳性来源） |
| 案例 36 峰/16 新黄酮/5 苷元/2 未知苷元 | 主文 §Application + 表 S17 | 主文 p6-7；S17 xls | 原文表格 + 可执行件峰复算（433.1135/565.1553/697.1614/735.2127 全命中） |

**可执行件数据纪律**：LOSSES56（56 项）、A_RING（10 项）、B_RING（13 项）、
S6_LOOKUP（67 行）全部由 S6 xls **程序化提取**（repr 转义、'•'→rad 标记），
未手工转录；S8_COMMON 33 项由 S8 xls 常用行提取 + [derived] 标注项除外。

## 已知限制（诚实声明）

1. **表 S2（1,080 碎片归属）未转录**——逐条证据查 xls 原件（见 cases.md 案例三）
2. **表 S7 FsDatabase（10,422 黄酮分子式库）未嵌入**：体积过大；需要库检索时
   读 xls（10,422 行 × 分子式/质量列）
3. **表 S4 强度矩阵只摘要了 9 类的 OH/OH,OMe 趋势**，未逐格转录（15 类 × 4 组合
   全格在 SI pdf 表 S4）
4. **OS-2 novel 取代基增量规律是 [derived] 归纳**（论文未写该句），5 例验算
   闭合但样本有限；新数据集上命中 [novel] 后须按 OS-3 走验证
5. **Aurone / 4-Phenylcoumarin 无 S6 预测行**（表 S6 只覆盖 14 类），这两类
   只能对照标准品谱，可执行件 predict 会返回 None——不是缺失 bug
6. **2'-OH 查尔酮↔黄烷酮不可谱学区分**（MC-3/SC-5-2），Jaccard 高不代表
   结构唯一
7. 论文性能基准（SC-4）基于其 LTQ-FT 本机谱；其他仪器（Q-TOF 等）数值
   需自行评估（HCD 已知更差，AUC 0.67）
