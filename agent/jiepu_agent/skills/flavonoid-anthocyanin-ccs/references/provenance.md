# 溯源表 — flavonoid-anthocyanin-ccs

## 资源信息

| 字段 | 值 |
|------|----|
| resource_id | schnitker2024-foodchem-459-140200 |
| 标题 | Analytical characterization of anthocyanins in juices from grape cultivars and blueberry using trapped ion mobility spectrometry (TIMS) and UHPLC-ESI(+)-TIMS-QTOF-HR-MS/MS |
| 作者 | Schnitker FA, et al.（Bruker Daltonik 合作组） |
| 期刊 | Food Chemistry 459 (2024) 140200，DOI: 10.1016/j.foodchem.2024.140200（Elsevier，订阅制；资源已在用户 方法/ 目录） |
| 源文件 | `/root/gamstek/agent/方法/Analytical characterization of anthocyanins using trapped ion mobility .pdf` |
| 蒸馏日期 | 2026-08-26（resource2skill，停点①已确认） |
| 文本抽取 | `pdftotext`（`/tmp/tims_antho.txt`，非 layout）+ `pdftotext -layout`（`/tmp/tims_layout.txt`，Table 1 列序正确） |

## 范围声明

本 skill 只蒸馏**花青素正离子解谱/异构体区分/CCS 规则部分**：六种 aglycone
[M]+ 与糖丢失精确质量（§3.1 + Table 1）、碎裂模式（§3.1.2-3.1.6）、CCS 增量
规则（§3.2.1 + Fig. 2B）、aglycone CCS 序列、异构体区分（§3.2.2-3.2.4：
构造异构/几何异构/epimers/isobaric）、跨平台 CCS 一致性（§3.2.1 vs
Delgado-Povedano 2021）、Table 1 全表 60 化合物 CCS 参考值。论文其余内容
（样品前处理、定量分析、葡萄品种比较的农学细节）**未蒸馏**。

## 规则 → 来源映射（行号 = /tmp/tims_antho.txt；Table 1 专用行号 = /tmp/tims_layout.txt）

| 规则/条目 | 来源位置 | 状态 |
|-----------|----------|------|
| TIMS 可辨 glc/gal epimers、pentoside epimers 不可辨（摘要） | 行 31-33 | 原始 |
| 单电荷 M+ flavylium 物种（无 z=2/加合物） | 行 272-274（§2.4） | 原始 |
| 13 标准品 + 56 样品化合物、RSD ±0.2%（标准品）、±0.22%（样品） | 行 1863-1872（§3.2.1） | 原始 |
| 六 aglycone [M]+ 与 3-O-glc 标准品确认 | 行 306-316（§3.1.1） | 原始（calc 验算 6/6，见下） |
| 3,5-diglc 两级丢失 [M-162]+/[M-162-162]+、Pn-3,7 vs 3,5 同质谱不同 tR/CCS | 行 246-266（§3.1.2） | 原始 |
| 单糖苷单碎片 [M-162]+、glc 全样品/gal 仅蓝莓、gal 先于 glc 洗脱 | 行 278-291（§3.1.3） | 原始 |
| pentosides [M-132]+、7 个 pentosides、Cy-3-ara 标准确认 | 行 331-349（§3.1.4） | 原始 |
| acetyl：+42.0106 (C₂H₂O)、[M-204]+ 单基峰、acetyl-dihexosides 三通道丢失 366.1162 | 行 1758-1797（§3.1.5） | 原始（42.0106/204.0634/366.1162 calc 验证） |
| coumaroyl/caffeoyl：308.0896/324.0845、三组 coumaroyl-hexosides（cis 早小 / 蓝莓 gal 组 / trans 全样品） | 行 1785-1833（§3.1.6） | 原始（calc 验证） |
| [M-190]+ 未知组 = 甲酸酯 artifact 候选 | 行 1834-1851（§3.1.7）+ Table 1 注释 c | 原始 |
| CCS 增量：+37.8±0.5（3-glc）、+37.0±0.5（5-glc）、+38.1±1.4（6″-coum on 3-glc）、+25.0±2.3（6″-coum on 3,5-diglc） | 行 1883-1894（§3.2.1） | 原始（算术核对复现，见下） |
| Cy 系 CCS 恒最小、Pn≈Dp 几乎不可分、OH→OCH₃ 与 +OH 增量相似 | 行 1894-1912（§3.2.1） | 原始 |
| 跨平台 DTIMS vs TIMS 偏差 0.0-2.5 Å²（20 化合物，例：Cy-3-gal/glc/sambu/ara/rutin 差 0.9/0.7/1.0/1.7/0.7） | 行 1914-1934（§3.2.1） | 原始 |
| 3,5-diglc vs 3-(6″-trans-coum)glc：CCS 差随质量缩小（Cy 1.7 → Mv 0.4） | 行 1936-1948 | 原始 |
| 构造异构 Pn-3,7 vs 3,5 diglc：CCS 250.6 vs 244.0（Δ6.6），UV/MS 不可分 | 行 1952-1956（§3.2.3） | 原始 |
| cis/trans coumaroyl：cis 恒小（231.0 vs 244.2；238.0 vs 252.3）、trans 单信号/cis 双信号（源内部分异构化） | 行 1956-2019（§3.2.3） | 原始 |
| epimers：gal 恒 < glc（ΔCCS 0.9/0.8/1.9/1.7/1.9，Cy/Dp/Pn/Pt/Mv intra-day）、ara vs xyl 统计不显著 | 行 2049-2065（§3.2.4） | 原始（Table 1 复核对，见下） |
| DTIMS 文献 Dp epimers 例外、TWIMS 平台 hexosides 不可分（Corinti） | 行 2060-2075（§3.2.4） | 原始 |
| Table 1 全表 60 化合物 + 5 aglycone in-source CCS | /tmp/tims_layout.txt 行 217-395（Table 1 三页）+ aglycone 块行 388-395 | 原始（inter-day CCS 全表入 ccs-reference-table.md） |
| isobaric Pn-3-ara vs Pg-3-glc Δ1.3 Å² | Table 1 No. 23 vs No. 16 | [derived]（论文只给 boxplot 图 Fig. 4，数值由 Table 1 核对） |
| aglycone RP 洗脱顺序 Dp<Cy<Pt<Pg<Pn<Mv | Table 1 tR 列（3-O-glc 系列 7.9/9.6/10.9/11.3/12.8/13.9 min） | [derived]（论文未直接陈述，tR 归纳） |
| Pg aglycone CCS ≈ 162.5 反推 | No. 16 200.3 − 37.8 | [derived]（论文未测 Pg 标准） |

## 验算记录（calc_exact_mass / 算术，2026-08-26）

1. **aglycone [M]+ 6/6 通过**：271.0606/287.0556/301.0712/303.0505/317.0661/
   331.0818（论文 calc 列 −0.5~−0.6 mDa 常量偏移，6 个全部同向——旧原子量表
   系统性偏移，规则用 calc 值）
2. **糖丢失 8/8 通过**（组成 calc 差 ≤0.04 mDa）：162.0528、132.0423、
   146.0579、204.0634、308.0896、324.0845、294.0951、42.0106；
   366.1162 = 204.0634+162.0528、294.0951 = 162.0528+132.0423 组合验证 ✓
3. **CCS 增量 4/4 复现**（inter-day 值逐差）：
   - 3-O-glc：37.2/37.4/37.8/38.6/38.0 → 37.80 ± 0.49（论文 37.8±0.5 ✓）
   - 5-glc：36.9/37.3/36.9/36.9/36.9 → 36.98 ± 0.16（论文 37.0±0.5 ✓）
   - 6″-coum on 3-glc：37.8/39.0/37.7/38.6/37.3/39.1 → 38.25 ± 0.68（论文 38.1±1.4 ✓）
   - 6″-coum on 3,5-diglc：26.9/28.2/23.3/24.4/22.4 → 25.04 ± 2.18（论文 25.0±2.3 ✓）
4. **异构体对核对**（inter-day）：glc−gal = 0.8/0.9/1.7/1.6/1.7（Dp/Cy/Pt/Pn/Mv；
   论文 intra-day 0.8/0.9/1.7/1.9/1.9，一致）；xyl−ara = 0.3/0.4（Pt/Mv 不可分）；
   Pn-3-ara vs Pg-3-glc = 1.3（isobaric 433）；3,5-diglc vs 3-coum-glc = 1.7/0.4
   （Cy/Mv，随质量缩小）；cis/trans = 13.2/14.3；蓝莓 coum-hex vs trans = 3.1-4.3
5. **加性示例**：Cy 165.2 + 37.8 + 37.0 = 240.0 ≈ Cy-3,5-diglc 239.9（Δ0.1 ✓）
6. **跨平台复算**：论文例举 5 化合物 DTIMS vs TIMS 差 0.7-1.7 Å²，范围 0.0-2.5 ✓

## 论文数据错误/噪声记录（蒸馏时发现并处理）

| 位置 | 论文值 | 处理 |
|------|--------|------|
| Table 1 calc 列全表 | 全部 −0.5~−0.6 mDa 于 calc_exact_mass | **常量偏移订正**：规则/参考表一律用 calc 值，论文值注明作 ±0.6 mDa 印证（与 Jia 2019/Bambusa/两 PA 库同型偏移） |
| No. 22/29/31/33/40/43 未知化合物 [M-190]+ | 组成归属不明 | 不入规则；论文注释 c（甲酸酯 artifact）已记入规则 |
| 正文 3.2.2 节文本在非 layout 抽取中段落错位 | isobaric 节与 Fig. 3 说明交错 | 行号映射以 layout 抽取（/tmp/tims_layout.txt）为准；正文规则内容已交叉核对 |
| No. 2 键位（Pn-3,7 vs 3,5） | 论文文本对两者 MS 描述相同 | 正确传达：仅 CCS/tR 可分（Δ6.6 Å²）——不是错误，是判别要点 |

## 边界声明（去重）

| 相邻 skill | 边界 |
|------------|------|
| polyphenol-class-scoring-ms2（Cerrato 2020 + S10 文档） | 判类打分（anthocyanin 通道名义层 [M]+ 271.0606/287.0553/303.0502/317.0663/331.0812/301.0707 → 判 aglycone 类）→ 该库；**本库在判类之后**：精确质量表、糖丢失、碎裂模式、CCS 维度、异构体区分——不重复判类通道 |
| flavonoid-glycoside-msms | 黄酮 O-糖苷一般碎裂命名（[M-162]/[M-120]/[M-90] 交叉环系列）→ 该库；本库只收花青素专属数值（162/132/146/204/308/324/294/366 + 花青素碎裂模式），通用规律引用该库 |
| flavonoid-hram-diagnostics | HRAM 正离子通用判式（C 环裂解等）→ 该库 |
| flavonoid-proanthocyanidin-msms / -gallate-esi | 原花青素负离子（无糖）→ 两 PA 库；花青素与之无交集（正离子/有糖/单电荷） |
| msms-decode | 通用碎裂理论/工具层 |
| 缺口提示 | 花青素 CID 碰撞能依赖/低分辨层、TWIMS CCS 参考（Corinti 2019 报道 epimers 不可分，与本库互补）——本库未覆盖 |
