---
name: flavonoid-anthocyanin-ccs
description: "花青素（anthocyanin）正离子 [M]+ TIMS-CCS 解谱库（CCS 增量规则 3-O-glc +37.8±0.5 Å² / 5-glc +37.0±0.5 / 6″-coumaroyl on 3-glc +38.1±1.4 / on 3,5-diglc +25.0±2.3 + 异构体区分：glc vs gal Δ0.8-1.9 Å² 可分、ara vs xyl 不可分、cis/trans coumaroyl Δ13-14 且 trans 单信号/cis 双信号、3,5 vs 3,7 diglc Δ6.6、isobaric Pn-3-ara vs Pg-3-glc Δ1.3 + 六种 aglycone [M]+ 精确质量 271.0606/287.0556/301.0712/303.0505/317.0661/331.0818 + 8 种糖丢失 162.0528/132.0423/146.0579/204.0634/308.0896/324.0845/294.0951/366.1162 + 60 化合物 CCS 参考表），蒸馏自 Schnitker et al., Food Chemistry 459 (2024) 140200（UHPLC-ESI(+)-TIMS-QTOF-HR-MS/MS，葡萄汁/蓝莓汁 5 种葡萄品种 + 蓝莓，60 化合物）。触发场景：花青素正离子谱（含 CCS/离子淌度数据）——aglycone [M]+ 判类后需分辨糖苷异构体（glc/gal/ara/xyl）、酰化修饰（acetyl/coumaroyl/caffeoyl）与 cis/trans、3,5 与 3,7 双糖位、isobaric 对（433.1129/611.1607 等）、CCS 值反推修饰组合、跨平台（DTIMS/TIMS）CCS 对照。与 polyphenol-class-scoring-ms2 边界：判类打分（anthocyanin 通道名义层 [M]+ 判 aglycone 类）→ scoring 库，本库为 [M]+ 之上的**异构体/修饰层 + CCS 维度**；与 flavonoid-glycoside-msms 边界：黄酮 O-糖苷一般碎裂命名 → 该库，本库只收花青素专属数值与 CCS；与 flavonoid-hram-diagnostics 边界：HRAM 正离子通用判式 → 该库；原花青素（无糖负离子）→ proanthocyanidin 两库，无关。"
---

# Anthocyanin TIMS-CCS（花青素离子淌度/CCS 解谱库）

**Source**: Schnitker FA, et al. *Analytical characterization of anthocyanins
in juices from grape cultivars and blueberry using trapped ion mobility
spectrometry (TIMS) and UHPLC-ESI(+)-TIMS-QTOF-HR-MS/MS*.
Food Chemistry 459 (2024) 140200. DOI: 10.1016/j.foodchem.2024.140200
（UHPLC-DAD-ESI(+)-TIMS-QTOF-HR-MS/MS，正离子，葡萄汁 5 品种 + 蓝莓汁）
**Dataset**: 60 个花青素化合物（13 参考标准品 + 样品化合物）+ 5 个 in-source
aglycone 标准；每化合物双日（intra/inter-day n=3）CCS<sub>N2</sub> 值 + CV%
**Generated**: 2026-08-26（resource2skill 蒸馏，数值逐条 calc_exact_mass 验算校对）

## 质量声明（本库核心定位）

本库是**花青素正离子谱的异构体/修饰层 + CCS 维度**补充库：判类（aglycone 是谁）
归 scoring 库名义层，但**判类之后的糖苷异构体、酰化修饰、双糖位置、几何异构、
isobaric 对**由本库裁决——这些全靠 CCS 值 + 精确质量 + 碎裂模式，是现有黄酮
skill 家族唯一覆盖离子淌度维度的库。CCS 值全部为论文双日测定（RSD ±0.2%），
跨平台（DTIMS）验证 0.0-2.5 Å² 一致。m/z 为 calc 规范化值（论文 calc 列用旧
原子量表，与 calc_exact_mass 差 −0.6 mDa 常量偏移，规则一律用 calc 值）。

## How to Use This Skill

- **aglycone 判类** — [M]+ 精确质量对 6 个 aglycone（271.0606 Pg / 287.0556 Cy /
  301.0712 Pn / 303.0505 Dp / 317.0661 Pt / 331.0818 Mv）；再套 scoring 库
  → `rules/anthocyanin-msms-exact.md`
- **糖丢失辨认** — 162.0528 (hex) / 132.0423 (pent) / 146.0579 (rha) / 204.0634
  (acetyl-hex) / 308.0896 (coumaroyl-hex) / 324.0845 (caffeoyl-hex) /
  294.0951 (sambubiose) / 366.1162 (acetyl-hex+hex)
- **CCS 增量反推修饰** — 已知 aglycone CCS → 逐级加 37.8/37.0/38.1/25.0 Å² 预测
  候选结构 CCS；实测 CCS 与预测差 >2.5 Å² 即否定候选
- **异构体区分（核心）** — glc vs gal Δ0.8-1.9 可分（gal 恒小）；ara vs xyl
  不可分；cis/trans coumaroyl Δ13-14 且看 mobilogram 信号数；3,5 vs 3,7 diglc
  Δ6.6（UV/MS 相同仅 CCS 可分）→ `rules/ccs-increment-and-isomer.md`
- **CCS 参考查表** — 60 化合物实测 CCS<sub>N2</sub> 全表
  → `rules/ccs-reference-table.md`

## 硬性规则

1. **花青素一律单电荷 [M]+ flavylium 阳离子**（本论文 ESI(+) 中无 z=2、无
   [M+H]+/加合物谱峰混淆；与 PA 库 z=2 处理不同，勿套用）
2. **aglycone 精确质量以 calc 值为准**：论文 calc 列有 −0.6 mDa 常量偏移
   （旧原子量表）；实测值只作 ±0.6 mDa 内印证
3. **CCS 判异构体有分辨率下限**：仪器 RSD ±0.2%（≈±0.4-0.5 Å² @ 200-250 Å²），
   ΔCCS <0.5 Å² 不可信（ara vs xyl 0.3-0.4 即统计不显著）；1 Å² 以上才作判据
4. **glc vs gal 判别**：gal < glc（Δ0.8-1.9 Å²，跨平台可复现）——但文献有
   Dp 例外报道，Dp 对要谨慎；pentoside epimers (ara/xyl) 一律不可分
5. **cis/trans coumaroyl**：trans 单信号 / cis 双信号（电离/TIMS 中部分异构化）；
   cis CCS 恒小（Δ13-14 Å²，本研究内最大差异）
6. **3,5 vs 3,7 diglc**：MS/MS、UV 完全相同，只有 CCS（250.6 vs 244.0，Δ6.6）
   和 tR 可分辨——没有 CCS 数据不得妄断双糖位
7. **CCS 增量是加性可叠加的**（论文 Fig. 2B）：aglycone CCS + 37.8 (3-O-glc)
   + 37.0 (5-glc) ≈ 3,5-diglc 实测（例：Cy 165.2+37.8+37.0 = 240.0 vs 实测 239.9）；
   3,5-diglc 上加 coumaroyl 只 +25.0（不是 38.1）

## 数值计算（优先用已注册的 calc_* 工具，不要手算）

与其余黄酮 skill 共用同一套 7 个已注册工具：`calc_exact_mass` / `calc_ppm` /
`enumerate_formulas` / `calc_isotope_pattern` / `match_neutral_loss` /
`find_complementary_ions` / `evaluate_structure_hypotheses`。

**典型调用链**：实测 [M]+ → `calc_exact_mass`(6 个 aglycone 式核对判类) → 糖丢失
做差核对（前体 − 碎片 vs calc 162.0528/132.0423/146.0579/204.0634/308.0896/
324.0845/294.0951；注意通配 `match_neutral_loss` 表上限仅 93 Da，162/308 类
超出返回空，勿依赖）→ 有 CCS 数据时：aglycone CCS + 增量组合预测 → 与实测
比对（>2.5 Å² 否定）→ 异构体对查 `rules/ccs-reference-table.md` 参考值 →
`evaluate_structure_hypotheses`(候选裁决)。

## 与既有 skill 的边界分工

| 场景 | 用哪个 |
|------|--------|
| 花青素 aglycone 判类（名义层 [M]+ 通道打分）、多酚类判类 | polyphenol-class-scoring-ms2（anthocyanin 通道；本库不重复判类） |
| **aglycone 之上的一切**：糖苷异构体（glc/gal/ara/xyl）、cis/trans、3,5 vs 3,7、酰化修饰、isobaric 对、CCS 增量/参考值 | **本 skill** |
| 黄酮 O-糖苷一般碎裂命名（[M-162]/[M-120]/[M-90] 等通用规律） | flavonoid-glycoside-msms（本库只收花青素专属数值 + CCS，通用规律不重复） |
| HRAM 正离子通用判式（C 环裂解、1,3-A/B 等） | flavonoid-hram-diagnostics |
| 花青素类精确质量工具：Dp 303.0502 等仅 nominal 层 | msms-decode（工具层） |
| 原花青素（负离子无糖，QM/HRF/RDA、gallate） | flavonoid-proanthocyanidin-* 两库（花青素与此无关） |

**第 0 步适配**：本库 CCS 值蒸馏自 Bruker TIMS（N2，TIMS<sub>CCSN2</sub>），
与 drift-tube IMS（DTIMS）对照 20 化合物偏差 0.0-2.5 Å²、与另一 TIMS 平台
（Hopfstock 2024）偏差 0.4%——CCS 判据可跨 TIMS/DTIMS 平台使用；TWIMS 平台
（Corinti 2019 报道 hexoside epimers 不可分）不适用 glc/gal 判别。m/z 与碎裂
模式与平台无关。
