# 多酚数据库构建规则 + Compound Discoverer 工作流参数

来源：Cerrato et al., Talanta 209 (2020) 120573 正文（§2.4 数据库构建 / §2.5 数据处理）
+ 补充材料 Table S1/S2。这是"软件辅助注释"的方法学——**base units 组合生成候选结构，
类打分碎片过滤候选**。

## 1. Table S1：数据库基础单元（base units）精确质量

Flavonoids and related compounds| Resveratrol | 228.0786 | Catechol, resorcinol | 110.0368 |
| Daidzein, chrysin | 254.0579 | Hydroxybenzoic aldehyde | 122.0368 |
| Apigenin, pelargonidin, genistein | 270.0528 | Furaneol | 128.0474 |
| Narigenin | 272.0685 | Dihydroxybenzaldehyde | 138.0317 |
| Phloretin, afzelechin, epiafzelechin | 274.0841 | Vanillin | 152.0474 |
| Glycitein, biochanin A | 284.0685 | Gallic aldehyde | 154.0266 |
| Kaempferol, luteolin, aurantinidin, cyanidin | 286.0477 | Caffeic aldehyde | 164.0474 |
| Aromadendrin, eriodyctiol | 288.0634 | Coniferyl aldehyde | 178.0630 |
| Catechin, epicatechin | 290.0790 | Syringaldehyde | 182.0579 |
| Brevifolin carboxylic acid | 292.0219 | Sinapaldehyde | 208.0736 |
| Diosmetin, peonidin | 300.0634 | | |
| Salidroside | 300.1209 | Deoxypentose | 134.0579 |
| Quercetin, morin, delphinidin | 302.0427 | Pentose | 150.0528 |
| Hesperetin | 302.0790 | Deoxyhexose | 164.0685 |
| Taxifolin | 304.0583 | Hexose | 180.0634 |
| Gallocatechin, epigallocatechin | 306.0740 | Glucuronic acid | 194.0427 |
| Isorhamnetin, petunidin | 316.0583 | | |
| Myricetin | 318.0376 | Formic acid | 46.0055 |
| Malvidin | 330.0740 | Acetic acid | 60.0211 |
| Laricitrin | 332.0532 | Butyric acid | 88.0524 |
| Syringetin | 346.0689 | Oxalic acid | 89.9953 |
| Cannflavin B | 368.1262 | Malonic acid | 104.0110 |
| Trans-Piceid, polydatin | 390.1315 | Succinic acid | 118.0266 |
| Cannflavin A, Cannflavin C | 436.1886 | Benzoic acid | 122.0368 |
| p-Hydroxybenzoic acid, Salicylic acid | 138.0317 | Tartaric acid | 150.0164 |
| Cinnamic acid | 148.0524 | Dehydroascorbic acid | 174.0164 |
| Protocatechuic acid, Gentisic acid | 154.0266 | Ascorbic acid | 176.0321 |
| Coumaric acid | 164.0473 | Citric acid | 192.0270 |
| Gallic acid | 170.0215 | Glucaric acid | 210.0376 |
| Shikimic acid | 174.0528 | Oleic acid | 282.2559 |
| Caffeic acid | 180.0423 | | |
| Ferulic acid | 194.0579 | | |
| Hydroxyferulyc acid | 210.0528 | | |
| Sinapic acid | 224.0685 | | |
| Quinic acid | 302.0063 | | |
| Luteic acid | 320.0168 | | |
| Galloylquinic acid, Theogallin | 344.0744 | | |
| Chlorogenic acid, Caffeoylquinic acid | 354.0951 | | |

（表列：黄酮/酚酸等母核 | 精确质量 MW；醛/糖/酸等 | 精确质量 MW）

## 2. 数据库构建规则（正文 §2.4 → 45,567 条）

| 骨架类型 | 组合规则 |
|----------|----------|
| 黄酮/酚酸类 | 母核 × 1–3 糖（pentose/hexose/deoxypentose/deoxyhexose/glucuronic acid）+ 酚酸等酸（酯键直连母核或糖） |
| 鞣花单宁（ellagitannin） | 核心糖（pentose/hexose/deoxyhexose/quinic acid）× ≤5 个没食子酰/鞣花酰/甲基鞣花酰/HHDP（HHDP 按双单位计） |
| 原花青素（proanthocyanidin） | 2–5 个 afzelechin/catechin/gallocatechin 聚合 + 没食子酸酯（gallate） |
| 已知鞣花单宁 | pedunculagin/punicalagin/casuarictin/casuarinin/corilagin/geraniin/nupharin A/sanguiin H-6/H-10/stenophyllanin/strictinin/terflavin B/potentillin/sanguisorbic acid dilactone/valoneic acid/castalagin/castalin 单独收录 |

用途：候选**分子式/精确质量枚举**（先算 exact mass 再在数据中找前体离子）——
与 calc_* 工具的 enumerate_formulas 同思路，这里是论文的完整枚举参数。

## 3. 采集参数（Orbitrap，正文 §2.3）

| 参数 | 值 |
|------|-----|
| 模式 | TOP 5 DDA（full-scan 前 5 强离子），加 inclusion/exclusion list |
| 扫描范围 | 低分子量 150–1000 m/z；高分子量（鞣花单宁）300–2000 m/z |
| 分辨率 | full-scan 70,000 FWHM @200；MS² 35,000 FWHM @200 |
| AGC / IT | full-scan 200,000 / 100 ms；MS² 100,000 |
| 隔离窗口 | 2 m/z；动态排除 3 s |
| 碎裂 | HCD，**stepped NCE 三档**（20/40/60 eV 类阶梯，见 §4） |
| 离子源 | ESI 正负双模式，温度 350/300 °C，S-lens 50% |

## 4. Compound Discoverer 处理参数（Table S2 节选，可操作数值）

| 步骤 | 关键参数 |
|------|----------|
| Select spectra | RT 0–33 min；MS Order Any；极性 ±；S/N ≥1.5 |
| Align RT | **Adaptive curve，最大偏移 0.2 min** |
| Detect compounds | **质量容差 5 ppm**；元素上限 C₁₀₀H₁₅₀O₅₀ClNNa；加合离子正 [M+H]⁺/[M+Na]⁺/[M+NH₄]⁺/[M−H₂O+H]⁺/…、负 [M−H]⁻/[M+FA−H]⁻/[M+Cl]⁻/[M−2H]²⁻/…；S/N ≥3；峰宽 ≤0.5 min；≥5 scans/峰 |
| Group compounds | 5 ppm + 0.2 min |
| Predict composition | 5 ppm；RDBE 0–60；H/C 0.1–4；同位素谱拟合 ≥30%、覆盖率 ≥90% |
| 过滤 | blank 背景扣除（样品/空白比 ≤5）；类打分 0% 的化合物剔除 |
| 人工验证 | MS² 与标准品/文献谱比对；缺数据时按特征碎裂**tentative** 定级 |

## 5. 可迁移的操作要点（去软件化的规则）

1. **5 ppm + 0.2 min 是 CD 默认配对**——自建流程可用同容差初筛
2. **元素上限 C₁₀₀H₁₅₀O₅₀ClNNa** 覆盖多酚 + Na/NH₄/Cl 加合——多酚域枚举参数
3. **加合离子清单**（正 13 种/负 8 种）可直接复用为前体筛选条件
4. **同位素拟合 ≥90% 覆盖率**是 HRMS 候选过滤的硬阈值
5. 类打分（S4–S13）= 候选列表的**排序/过滤层**：0% 直接剔除
