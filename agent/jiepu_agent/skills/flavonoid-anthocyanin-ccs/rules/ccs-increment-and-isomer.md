# CCS 增量规则与异构体区分（TIMS，N2 漂移气）

## 1. CCS 增量规则（论文 §3.2.1，Fig. 2B）

五种 aglycone（Cy/Dp/Pt/Pn/Mv）的 CCS 随修饰基团**均匀叠加**（加性规则）。
用 inter-day 实测（n=3）核对论文均值，全部复现：

| 修饰 | CCS 增量 | 论文值 | 核对（calc/算术） |
|------|----------|--------|--------------------|
| 3-O-葡萄糖（aglycone → 单糖苷） | **+37.8 ± 0.5 Å²** | 37.8 ± 0.5 | 5 aglycone 逐差 37.2-38.6，均值 37.80 |
| 5-O-葡萄糖（单糖苷 → 3,5-双糖苷） | **+37.0 ± 0.5 Å²** | 37.0 ± 0.5 | 5 对逐差 36.9-37.3，均值 36.98 |
| 6″-香豆酰基（3-O-葡萄糖上） | **+38.1 ± 1.4 Å²** | 38.1 ± 1.4 | 6 对逐差 37.3-39.1，均值 38.25 |
| 6″-香豆酰基（3,5-双糖苷上） | **+25.0 ± 2.3 Å²** | 25.0 ± 2.3 | 5 对逐差 22.4-28.2，均值 25.04 |

**用法**：
- 正向：已知/推定 aglycone CCS → 预测候选结构 CCS（逐级叠加）
- 逆向：实测 CCS − aglycone CCS → 反推修饰组合（差值落在哪个增量带）
- 可加性示例：Cy aglycone 165.2 + 37.8 + 37.0 = 240.0 ≈ Cy-3,5-diglc 实测 239.9 ✓
- **3,5-diglc 上加 coumaroyl 只 +25.0**（分子已大、构象受限），不是 +38.1——
  同一个 6″-coumaroyl 基团在不同底物上增量不同，这是论文最反直觉的一条

## 2. aglycone CCS 序列（in-source 标准品，Table 1 底部）

| aglycone | [M]+ | CCS<sub>N2</sub> (Å²) |
|----------|------|------------------|
| Cyanidin (Cy) | 287.0550 | **165.2**（最小） |
| Peonidin (Pn) | 301.0707 | 168.5 |
| Delphinidin (Dp) | 303.0499 | 169.2 |
| Petunidin (Pt) | 317.0656 | 172.8 |
| Malvidin (Mv) | 331.0812 | **177.0**（最大） |

- 顺序 Cy < Pn ≈ Dp < Pt < Mv；**Pn 与 Dp 仅差 0.7 Å²，几乎不可分**
- B 环 4′-OH→OCH₃（Cy→Pn）与 5′ 加 OH（Cy→Dp）对 CCS 的增量相近 → 二者
  区分主要靠精确质量（301.0712 vs 303.0505，Δ1.9793），不靠 CCS
- Pg（271.0606）在本论文无独立 CCS 标准（未测），其 CCS 由 3-O-glc 系列
  反推约 162.5（200.3 − 37.8）[derived]
- RP 洗脱顺序（同糖基下）Dp < Cy < Pt < Pg < Pn < Mv [derived from Table 1 tR]

## 3. 异构体区分（论文 §3.2.2-3.2.4 + Table 1 对照）

### 3.1 糖苷 epimers：glc vs gal —— 可分

**gal < glc，ΔCCS 0.8-1.9 Å²**（论文 §3.2.4 明确 Δ = 0.9/0.8/1.9/1.7/1.9，
Cy/Dp/Pn/Pt/Mv，intra-day n=3）：

| 对 | ΔCCS (Å²) | 平台佐证 |
|----|-----------|----------|
| Cy-3-gal vs Cy-3-glc | 0.9 | DTIMS 0.7（Delgado-Povedano）、TIMS 0.9（Hopfstock） |
| Dp-3-gal vs Dp-3-glc | 0.8 | 文献 Dp epimers 有例外报道，慎用 |
| Pn-3-gal vs Pn-3-glc | 1.9 | — |
| Pt-3-gal vs Pt-3-glc | 1.7 | — |
| Mv-3-gal vs Mv-3-glc | 1.9 | — |

- 论文观测 5 个 aglycone 全部 gal<glc；**但 Delgado-Povedano (DTIMS) 报道 Dp
  是例外**——Dp 对判据强度弱于其余 4 对
- 色谱佐证：RP 中 gal 一律早于 glc 洗脱（蓝莓专属）
- **平台限制**：TWIMS 上（Corinti 2019）hexoside epimers 不可分；TIMS/DTIMS
  可分。跨平台对照时先确认离子淌度类型

### 3.2 糖苷 epimers：ara vs xyl —— 不可分

- Pt-3-ara 205.1 vs Pt-3-xyl 205.4：Δ0.3；Mv-3-ara 209.4 vs Mv-3-xyl 209.8：
  Δ0.4——统计不显著（t-test），TIMS 无法区分
- 判 ara/xyl 靠：标准品比对（本文 Cy-3-ara 标准确认）+ tR 文献（xyl 晚于 ara）+ 来源
- Cy-3-ara 197.5 为最小糖苷 CCS 参考点（pentoside 层）

### 3.3 几何异构：cis/trans coumaroyl —— 最大差异 + 信号数判据

| 对 | cis CCS | trans CCS | Δ |
|----|---------|-----------|-----|
| Dp-3-(6″-coumaroyl)glc | 231.0 | 244.2 | 13.2 |
| Mv-3-(6″-coumaroyl)glc | 238.0 | 252.3 | 14.3 |

- **cis CCS 恒小**（本研究内最大 ΔCCS；文献一致：cis 烯烃链更紧凑）
- **mobilogram 信号数**：trans 单信号；cis 双信号（电离/分析器中部分转 trans，
  两个峰之一与 trans 重合）——Fig. 3 现象，无需标准品即可分
- 反例警惕：theasinensin C 的 cis > trans（Yassin 2014）——CCS 与几何关系
  逐类验证，不能当普适规律

### 3.4 构造异构：3,5- vs 3,7-双糖位 —— 仅 CCS 可分

- Pn-3,7-diglc 250.6 vs Pn-3,5-diglc 244.0：**Δ6.6 Å²**
- UV/vis、MS、MS/MS **完全相同**（两处都只丢糖）——没有 CCS（或文献 tR）
  不得妄断糖位；这也是 60 表中唯一靠 CCS 定位的构造异构对

### 3.5 isobaric 对（同质量不同组成/结构）

| isobaric 对 | [M]+ | CCS 差异 | 结论 |
|-------------|------|----------|------|
| Pn-3-ara (201.6) vs Pg-3-glc (200.3) | 433.1129 | **Δ1.3** | 可分（[derived from Table 1]） |
| Cy-3,5-diglc (239.9) vs Cy-3-(6″-trans-coum)glc (241.6) | 611.1607 | Δ1.7 | 可分但边缘；质量越大越难（Mv 对仅 0.4） |
| Mv-3,5-diglc (251.9) vs Mv-3-(6″-trans-coum)glc (252.3) | 655.1869 | **Δ0.4** | 不可靠——此对要靠 MS/MS（[M-162] vs [M-308]） |
| Cy-3-sophoroside (234.9) vs Cy-3,5-diglc (239.9) | 611.1607 | Δ5.0 | 可分（三糖连接方式差异大） |

- 规律：3,5-diglc 与 3-(6″-trans-coum)glc 等质量对的 CCS 差**随质量增大缩小**
  （Cy 1.7 → Mv 0.4）——大分子对必须回到 MS/MS 判修饰（双糖丢失 vs 单糖苷
  酰化丢失），CCS 只是弱佐证
- 双糖苷/单糖苷酰化的 MS/MS 判据：3,5-diglc 出 [M-162]+/[M-162-162]+ 两级丢失；
  3-(6″-trans-coum)glc 出 [M-308]+ 单基峰——碎裂模式是硬判据

### 3.6 蓝莓 coumaroyl-hexoside 未知组（No. 41/47/55/57）

- CCS 比对应 trans-3-O-glc 低 3.1-4.3 Å²，且仅见蓝莓 → 论文推断为
  **3-O-(6″-p-coumaroyl)galactoside**（gal 族 CCS 低 + 蓝莓专属，双证据）
- 未定论（论文明确"needs to be further substantiated"）——入表作参考点，
  不作硬判据

## 4. 跨平台与精密度（判据可信度前提）

- 13 个参考标准品 intra/inter-day RSD ±0.2%；样品化合物 ±0.22%
- TIMS vs DTIMS（Delgado-Povedano 2021，20 化合物）：偏差 0.0-2.5 Å²
- TIMS vs TIMS（Hopfstock 2024）：Cy-3-gal/glc 201.0/201.9 vs 本文 201.7/202.6，
  偏差 0.4%
- **判据阈值**：ΔCCS ≥1 Å² 可信（>5×RSD）；0.5-1 Å² 需标准品；<0.5 Å² 无效
- 引文献 CCS 时注意漂移气（He vs N2 CCS 数值不同）与平台（TWIMS 用峰位校准，
  数值可系统偏移）

## 5. 判定决策表（快速查）

| 观测 | 判定 |
|------|------|
| [M]+ 433.1129，ΔCCS 1.3，gal/glc 糖基未知 | Pg-3-glc vs Pn-3-ara 两候选 → 由 aglycone 碎片 271 vs 301 一锤定音（CCS 辅助） |
| [M]+ 449.1078，CCS 205.1/205.4 | Pt-3-ara vs Pt-3-xyl：TIMS 分不了，用 tR/标准品 |
| coumaroyl 化合物 mobilogram 双信号 | cis 构型（转 trans 部分） |
| Pn-diglc 级，UV/MS 全同，CCS 250.6 或 244.0 | 3,7-（大）或 3,5-（小） |
| 实测 CCS 与"aglycone+增量"预测差 >2.5 Å² | 结构假设错误，换候选 |
| [M]+ 611.1607，CCS ~240 | 双糖苷与 coum-glc 之辨 → 看 [M-162] 还是 [M-308] 基峰 |
