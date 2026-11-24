---
name: msms-decode
description: "Knowledge base from \"Interpretation of MS-MS Mass Spectra of Drugs and Pesticides\" by Niessen & Correa (Wiley, 2017). Use when interpreting ESI-MS/MS spectra of small molecules — de novo structure elucidation, fragment ion assignment, neutral loss identification, adduct ion recognition, complementary-ion bond-cleavage attribution, or identification strategy (HRAM-MS, library search, metabolite/impurity elucidation)."
---

<!-- argument-hint: [topic, framework name, or chapter number] -->

# Interpretation of MS-MS Mass Spectra of Drugs and Pesticides
**Author**: Niessen WMA, Correa RC | **Pages**: 全书 Ch2-5 | **Source**: Ch2(质谱基础), Ch3(偶电子碎裂), Ch4(药物与农药碎裂, 全 11 节), Ch5(鉴定策略), 附录A(中性丢失表), 附录B(特征碎片表) | **Fold-in**: `MSMS解谱方法整理_Ch2-Ch3-Ch5.md` 中文详细版已并入 ch02/ch03/ch05/app-a/app-b (2026-08-11) | **Figure DB**: 210 张图的裂解证据库(正文文字优先裁决, 仅保留质谱解谱相关图) | **Generated**: 2026-08-11

## How to Use This Skill

- **Without arguments** — load core frameworks (complementary ions, EE rule, three rules)
- **With a topic** — ask about `complementary ions`, `adduct`, `RDA`, or any drug class (`β-阻断剂`, `三嗪`, `氨基甲酸酯`, `头孢`, `甾体`, ...)
- **With chapter** — ask for `ch02`–`ch05`, `ch04-01`–`ch04-11`, `app-a`, `app-b` (ch02/ch03/ch05 为中文详细版, 直接对应原书章节)
- **With figure** — ask for a figure's cleavage evidence (`Fig 3.17`, `Figure 4.8`, 任意 `Fig <n>.<m>`); load the matching `fig-chXX.md` file below
- **Drug class fragmentation** — ask `ch04-<n>` for the class table (e.g. `ch04-08` 抗菌药, `ch04-11` 农药)
- **Neutral loss lookup** — give a mass difference, get possible compositions + source functional groups
- **Feature ion lookup** — give an m/z, get possible ion formula + compound class

## 数值计算（优先用已注册的 calc_* 工具，不要用 execute 手算）

每个 agent 已注册 6 个直接可调用的工具，与下列脚本逻辑一致，**数值计算一律调用工具**，工具返回的 JSON 即为最终数值：

| 场景 | 工具 | 等价脚本 |
|------|------|---------|
| 分子式精确质量 / DBE | `calc_exact_mass(formula)` | calc_formula.py |
| 实测 m/z 与理论 m/z 的 ppm 偏差 | `calc_ppm(measured_mz, formula, adduct)` | calc_formula.py |
| 中性质量枚举候选分子式 | `enumerate_formulas(neutral_mass, ...)` | calc_formula.py |
| 理论同位素峰型 | `calc_isotope_pattern(formula)` | calc_isotope.py |
| 互补离子对 / 直接裂解检测 | `find_complementary_ions(precursor_mz, fragments)` | find_complementary_ions.py |
| 质量差匹配中性丢失 | `match_neutral_loss(delta_mass)` | match_neutral_loss.py |

**调用顺序建议**: 先 `enumerate_formulas`(枚举)→挑候选→`calc_isotope_pattern`(验证同位素)→`calc_ppm`(核对 ppm)→`find_complementary_ions`(找离子对)→`match_neutral_loss`(归属每个丢失)

脚本本身仅在需要批量处理本地数据时通过 execute 运行：`python scripts/<name>.py <args>`（如 `python scripts/calc_formula.py 322.0227 --ppm 5 --elements CHNOPS`）。

## Core Frameworks & Mental Models

**互补碎片离子(Complementary Ions) — 全书最重要的框架**: C–杂原子键断裂→两个竞争H⁺的碎片分子。两种途径竞争:诱导裂解(电荷迁移)vs四中心H重排(电荷保留)。**m/z之和 = m/z([M+H])+1**(+1来自H重排中同时进入两碎片的那个H)。Field规则:电荷留在PA高的片段上,PA相近时两碎片均可见。用PA表判断哪一方带电荷→归属键断裂位点。例:溴己新m/z 264+114=378=[M+H]+1✓,m/z 295缺失说明m/z 83是次级碎片。

**偶电子规则(Even-Electron Rule)**: EE⁺→EE⁺+中性分子优先于EE⁺→OE⁺•+自由基。默认假设,例外需证据。统计仅~7% ESI碎片为OE⁺•。违规条件:能丢稳定自由基(Cl•/Br•/•CH₃/•NO₂)+共轭体系。陷阱:硝基热还原为氨基也是30Da,不是真丢•NO。

**三大规则联合约束**: 氮规则(N原子奇偶数)+RDBE(不饱和度,OE=整数/EE⁺=半整数)+氢规则(H+卤素≤C+N/2+1)。三者联用可将候选分子式从数百降至个位数。

**直接裂解 vs H重排**: 互补离子m/z和=[M+H]+1(H重排)vs m/z和=[M+H]−1(直接裂解)。结构阻碍H重排时走直接裂解。

**连续小分子丢失法**: 从[M+H]⁺开始→找最近碎片→算中性丢失→匹配常见丢失表→递推。实操价值高,第4章大量应用。掩盖机理细节但对快速解析有效。

**未知物三分层**: known knowns(确认身份)→known unknowns(数据库检索)→real unknowns(亚结构拼装+NMR)。确认≠鉴定:前者验证假设,后者排除所有其他可能。

**HRAM-MS策略**: 分辨率>30k,≤5ppm→精确质量→分子式→数据库(先减质子!)→碎片行为过滤。比SRM假阴性更少,数据可事后再检索。

**代谢物/杂质定位法(轮廓组+m/z位移)**: 母药按特征碎片/中性丢失分成若干"轮廓组"亚结构→代谢物相对母药的 m/z 位移(查 Phase I/II 位移表)落在哪个组碎片上→转化定位到对应亚结构。配合 MDF 过滤(Phase I ±40 mDa / Phase II ±70 mDa 窄窗)与 PIA/NLA(特征碎片/丢失筛查)在复杂基质中筛结构相关物。

**Prefer**: 互补离子对验证 over 单峰碎片归属;精确质量 over 名义质量;Field规则(PA)判断电荷归属;RDBE半整数判EE⁺;碎片系列(+C₂H₄/+H₂O递进)over 孤立单峰
**Avoid**: EI库搜ESI谱;常见中性丢失产物做SRM transition(17/18/28/44);以单一中性丢失定官能团;忽略加合离子类型就解谱;DBE<0直接排除

## Rules Database（硬性规律规则库，2026-08-13 从全书提取）

确定性、数值化的可编码规则（m/z、中性丢失、同位素峰型、骨架约束、类别判定表、鉴定阈值）。自动解谱工具/判定表直接引用；与章节知识互补——章节讲机理与方法，规则库给数值与判据。
见 [rules/INDEX.md](rules/INDEX.md)，按文件名访问（ch2-basic-rules / ch3-fragmentation-rules / ch4-01-03 / ch4-04-05 / ch4-06-08 / ch4-09-11-ch5）。

## Chapter Index

| # | Title | Key Frameworks |
|---|-------|----------------|
| [ch02](chapters/ch02-mass-spec-basics.md) | 质谱解析基础 (中文详细版) | 三大规则+结合用法、五种质量概念、同位素分型表、分辨率定义、加合离子全表(正/负/多电荷/二聚体)、OE/EE判别 |
| [ch03](chapters/ch03-ee-fragmentation.md) | 偶电子离子碎裂规律 (中文详细版) | 互补碎片离子+PA表、偶电子规则及例外、直接裂解、连续小分子丢失、骨架重排、官能团特征碎裂全节(3.6)、负离子碎裂(3.7)、金属离子加合(3.8)、OE产生(3.9) |
| [ch05](chapters/ch05-identification-strategies.md) | 鉴定策略 (中文整理版) | 未知物三分层、SRM策略+鉴定点数、HRAM-MS策略、谱库检索、天然产物去重复、代谢物/杂质鉴定(位移表+轮廓组+MDF)、已知未知物六步流程 |
| [ch04-01](chapters/ch04-01-cardiovascular.md) | 心血管药物碎裂 | β-阻断剂(−57 异丙胺)、钙拮抗剂、血管紧张素/ACEI、利尿剂(磺酰胺 −64) |
| [ch04-02](chapters/ch04-02-psychotropic.md) | 精神药物碎裂 | 吩噻嗪 m/z 58/86、三环抗抑郁药、SSRI、苯二氮䓬类 |
| [ch04-03](chapters/ch04-03-analgesics.md) | 镇痛药碎裂 | 吗啡/美沙酮/芬太尼、NSAIDs(水杨酸/布洛芬/对乙酰氨基酚) |
| [ch04-04](chapters/ch04-04-gastrointestinal.md) | 胃肠药物碎裂 | 质子泵抑制剂、H2拮抗剂、止吐药、泻药 |
| [ch04-05](chapters/ch04-05-other-classes.md) | 其他药物类碎裂 | 抗组胺药(pheniramine 241)、抗疟药、支气管扩张剂(fenoterol 304)、甾体杂项 |
| [ch04-06](chapters/ch04-06-steroids.md) | 甾体类碎裂 | 3-酮-Δ4 A环三件套(97/109/123)、11-OH丰度开关、氘标记黄金标准 |
| [ch04-07](chapters/ch04-07-drugs-of-abuse.md) | 滥用药物碎裂 | 苯丙胺 136→119→91(䓬鎓)、MDMA 亚胺离子 58/72/86、NPS外推 |
| [ch04-08](chapters/ch04-08-antimicrobials.md) | 抗菌药物碎裂 | 磺胺 F1–F6(92/156)、头孢 C7侧链(396/241/156→126)、季铵头孢 M⁺ |
| [ch04-09](chapters/ch04-09-antimycotics.md) | 抗真菌药碎裂 | 咪唑唑药 m/z 69/−68、氯苄基阳离子 125/159、重排 193/199/227 |
| [ch04-10](chapters/ch04-10-other-antibiotics.md) | 其他抗菌/抗寄生虫药碎裂 | 硝基咪唑 −30/−46、halofuginone正负离子互补、苯并咪唑 |
| [ch04-11](chapters/ch04-11-pesticides.md) | 农药碎裂 | 三嗪最大烷基优先(−42/−56)、N-甲基氨基甲酸酯 −57、有机磷 127/155/109/125/153、季铵 M²⁺ |
| [app-a](chapters/app-a-neutral-losses.md) | 正离子中性丢失表(全表) | ~100条:名义质量+精确质量+元素组成+来源官能团 |
| [app-b](chapters/app-b-feature-ions.md) | 正离子特征碎片离子表 | ~26条:精确质量+组成+来源化合物类别(其余回查原书3.10) |

## Figure Database (210 图裂解证据)

逐图证据库, 由全书图提取 pipeline 生成 (Docling 裁剪 + MolScribe + VLM + 正文文字优先裁决; 文字层为最高真值, 与正文矛盾的 VLM 信息已剔除)。每图一行: 图号 · 页码 · 类型 · 正文丢失 · m/z · 机制词 · 断裂标记 · SMILES(conf) · 裁决状态。完整 JSON 见 `jiepu_agent/result/extract_pipeline/final_database.json`。

| 文件 | 覆盖 | 图数 |
|------|------|------|
| [fig-ch2.md](figures/fig-ch2.md) | Ch2 质谱基础 (图 2.x) | 1 |
| [fig-ch3.md](figures/fig-ch3.md) | Ch3 偶电子碎裂 (图 3.x) | 38 |
| [fig-ch4-1.md](figures/fig-ch4-1.md) | Ch4.1–4.5 药物碎裂 I | 86 |
| [fig-ch4-2.md](figures/fig-ch4-2.md) | Ch4.6–4.11 药物碎裂 II | 85 |

**用法**: 解谱遇到具体图/未知碎裂 → 问 "Fig 3.17 的裂解证据" → 读对应文件该行 → 正文丢失/机制词即为答案, m/z 与 SMILES 供交叉引用。⚠ 注意: 同一图号可能跨页多次出现; 无正文证据的图以 `VLM补充` 标记 (低可信, 仅参考)。

## Topic Index

- **A环三件套(97/109/123)** → ch04-06
- **加合离子(adduct ion)** → ch02
- **苯丙胺/䓬鎓离子(m/z 91)** → ch04-07
- **β-阻断剂(−57 异丙胺)** → ch04-01
- **补充离子(complementary ions)** → ch03
- **CH₃N=C=O 丢失(−57, 氨基甲酸酯)** → ch04-11
- **CRF(电荷远距碎裂, 双键定位)** → ch03
- **DDA/DIA/SWATH(数据采集)** → ch05
- **氘标记交叉验证** → ch04-06
- **代谢位移表(Phase I/II)** → ch05
- **代谢物/杂质鉴定(轮廓组+位移+MDF)** → ch05
- **去重复(dereplication)** → ch05
- **最大烷基优先丢失(三嗪)** → ch04-11
- **F1–F6 磺胺类特征碎片** → ch04-08
- **正负离子互补重构** → ch04-10
- **鉴定点数(IP, EU法规)** → ch05
- **MDF(质量亏损过滤)** → ch05
- **NPS(新型精神活性物质)外推** → ch04-07
- **硝基咪唑 −30/−46 指纹** → ch04-10
- **邻位效应(ortho-effect)** → ch03
- **有机磷类特异碎片(127/155/109/125/153)** → ch04-11
- **PIA/NLA(前体离子/中性丢失分析)** → ch05
- **谱库检索(EI库≠ESI库)** → ch05
- **质子化亚胺离子(N-取代基密码)** → ch04-07
- **唑类 m/z 69/−68 + 氯苄基 125/159** → ch04-09
- **SRM 策略(transition 选择/时间分段)** → ch05
- **直接裂解(direct cleavage)** → ch03
- **EE规则/偶电子规则** → ch03
- **元素组成推定** → ch02
- **Field规则(PA)** → ch03
- **碎裂树(fragmentation tree)** → ch03, ch05
- **H重排** → ch03
- **可动质子假设/肽碎裂(b/y/a离子)** → ch03
- **同位素峰型** → ch02
- **多电荷去卷积** → ch02
- **中性丢失** → app-a, ch03
- **氮规则** → ch02
- **OE vs EE** → ch02, ch03
- **RDA碎裂** → ch03
- **RDBE** → ch02
- **骨架重排** → ch03
- **特征碎片离子** → app-b, ch03
- **自由基丢失(EE例外)** → ch03
- **负离子[M−H]⁻碎裂** → ch03
- **金属离子加合碎裂(CRF/Ag⁺)** → ch03
- **图数据库/逐图裂解证据** → `figures/` (问 Fig <n>.<m>, 按图号查对应 fig-chXX.md)

## Supporting Files

- [glossary.md](glossary.md) — all key terms with definitions
- [patterns.md](patterns.md) — techniques and step-by-step methods
- [cheatsheet.md](cheatsheet.md) — decision rules, thresholds, tells & smells

---

## Scope & Limits

This skill covers the 质谱解谱 core of the book: Ch2(质谱基础), Ch3(偶电子碎裂规律), Ch4(药物与农药碎裂, 4.1–4.11 全部 11 节), Ch5(鉴定策略, 以中文整理版恢复: SRM/HRAM/谱库检索/去重复/代谢物杂质鉴定/未知物流程), Appendix A/B(全表), and 210 张图的逐图裂解证据库 (figures/, 文字优先裁决)。LC-MS 技术(Ch1)与无关图(封面/无证据图)已剔除; 若 Ch5 需原书逐页细节, 回原书第5章查询。章节文件按需加载, 不常驻上下文。具体化合物类别的碎裂数据查对应 ch04-<n> 章节; 逐图证据查 figures/; 若需更完整的碎片表(如 Table 4.11.3 有机磷全表), 回原书对应页查询。
