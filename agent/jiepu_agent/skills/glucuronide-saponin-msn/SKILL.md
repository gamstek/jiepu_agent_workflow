---
name: glucuronide-saponin-msn
description: "含葡萄糖醛酸（GlcA）及其衍生化三萜皂苷的 (+/-)ESI-MSⁿ 专属规则库：按 GlcA 羧基酯化（butyl/methyl）与 C-3″位羟基衍生化（游离/OAc）分 I–IV 型，各型主导碎裂通道不同（I/II 型 C₂₀ 糖链离子基峰 + 0,²A₂₀ 交叉环可定糖基连接位；III 型游离 COOH 亲核 → B₂₀/Y₀ 苷元通道；IV 型 escin 交叉环恢复）、负离子酯化类型判别（−C₄H₉OH 74/−CH₃OH 32 醇分子丢失、−CH₂CO 42 乙酰、4-氧-4H-吡喃-2-羧酸骨架离子 139/195）、苷元 21/22-O 酰基判定（[MT−O]⁻ 167/[MB−O]⁻ 101 羧酸阴离子、正离子 −102/−168 羧酸分子丢失、tigloyl/angeloyl 几何异构体谱不可分），蒸馏自李斌博士论文（2005，再帕尔·阿不力孜课题组，QTRAP 低分辨名义质量层）。触发场景：GlcA 皂苷谱图解读（华山矾/七叶皂苷/含糖醛酸糖链的齐墩果烷型皂苷）、判别 GlcA 酯化与 3″-OAc 衍生化、糖链糖基连接顺序与连接位置判定、苷元酰基类型归属、未知三萜皂苷的型分类。与 prenyl-saponin-msms（甘草 GluA-GluA 负离子 351/193、prenyl 黄酮）边界：本库为 GlcA+Glc+Ara 三糖链 + 衍生化判别体系，规则不重复；与 licorice-ddtk-profiling 边界：本库非甘草专属；与 flavonoid-glycoside-msn 边界：该库黄酮醇 O-糖苷（3-O/7-O 判别），本库三萜皂苷 GlcA 体系。"
---

# GlcA 三萜皂苷 (+/-)ESI-MSⁿ 判别（Glucuronide Triterpenoid Saponin MSⁿ）

**Source**: 李斌博士论文《三萜皂苷及黄酮苷类天然产物的质谱分析方法研究》
（中国医学科学院药物研究所，2005，指导教师再帕尔·阿不力孜）
**Source files**: `方法/三萜皂苷及黄酮苷类天然产物的质谱分析方法研究_李斌.pdf`（300 MB 损坏 PDF，
JPEG 条带全量恢复 1091 条 + tesseract OCR chi_sim+eng；第二章 p20-59，条带 143-342）
**Generated**: 2026-08-19（resource2skill 蒸馏）

## 质量声明

- 本库数值全部来自论文第二章（p20-59）：**9 个华山矾 GlcA 三萜皂苷单体（化合物 1-9）
  + 类似物七叶皂苷 escin Ia/Ib**，I–IV 型按 GlcA 结构差异分类
- 全部关键 m/z 链已逐条验算自洽（见 provenance；B/C 糖链离子氧计数规则为蒸馏时归纳）
- 本库为**低分辨 QTRAP 名义质量层**（整数 u）；精确归属需走 calc_* 工具或
  flavonoid-hram-diagnostics 类精确质量库
- OCR 恢复文本：个别数字/字符可能误读，凡影响判别的存疑点已在规则文件标注

## How to Use This Skill

- **型分类（第一步）** — 由 [M±Na/H] 母离子质量与 GlcA 衍生化特征离子 → `rules/type-classification.md`
- **正离子谱解读** — C₂₀/B₂₀/Y₀ 糖链离子、交叉环、糖序 → `rules/positive-msn.md`
- **负离子谱解读** — 糖丢失链、酯化类型判别、骨架离子 → `rules/negative-msn.md`
- **苷元酰基判定** — MT/MB/苯甲酰/肉桂酰、几何异构体 → `rules/aglycone-acyls.md`
- **能定/不能定边界** — 糖序/分支/连接位的能力清单 → `rules/capabilities.md`
- **完整案例** — 化合物 1（I 型）/5（II 型）/7（III 型）/escin（IV 型）→ `rules/cases.md`

## 硬性规则

1. **先判型，再解谱**：I–IV 型的母离子通道完全不同（I/II: C₂₀ 基峰；III: B₂₀+Y₀；
   IV: B₂₀+交叉环）——谱形不符即型判断有误
2. **C-3″位羟基是交叉环的开关**：游离 → 0,²A₂₀ 交叉环强离子 → 可定糖基连接位置；
   3″-OAc → 交叉环消失（氢重排被阻断）→ 只能定糖序，不能定连接位
3. **羧基酯化与否决定 B/Y vs C 通道**：游离 COOH → 羧基亲核进攻 → B₂₀+Y₀（苷元通道）；
   酯化 → 亲核受抑 → C₂₀ 通道（无 B₀/Y₀）
4. **负离子判别酯化类型**：butyl ester → −C₄H₉OH 74；methyl ester → −CH₃OH 32（基峰）；
   3″-OAc → 优先 −CH₂CO 42（乙烯酮）
5. **几何异构体（tigloyl/angeloyl）ESI-MSⁿ 不可区分**——需 NMR 或保留行为
6. 苷元酰基信息：负离子看**羧酸阴离子**（167/101），正离子看 [M+Na]⁺ 丢羧酸分子（102/168）——
   正负互补，单侧确认

## 数值计算（沿用已注册 calc_* 工具）

`calc_exact_mass` / `calc_ppm` / `enumerate_formulas` / `calc_isotope_pattern` /
`match_neutral_loss`。**C₂₀/B₂₀ 糖链离子公式**（蒸馏时归纳）：
- C₂₀ = Σ(三糖单体分子量) − 2×18.0106 + Na（C 离子保留 C1-OH，糖间 2 键脱水）
- B₂₀ = Σ(三糖单体分子量) − 3×18.0106 + Na（B 离子苷键亦脱水）
- 单体：GlcA 194.0427 / GlcA-but 250.1052 / GlcA-Me 208.0583 / GlcA-Me-Ac 250.0689 /
  GlcA-Ac 236.0532 / Glc 180.0634 / Ara 150.0528

## 与既有 skill 的边界分工

| 场景 | 用哪个 |
|------|--------|
| GlcA 三萜皂苷（I-IV 型判别、糖序/连接位、酯化类型、苷元酰基） | **本 skill** |
| 甘草皂苷 GluA-GluA 负离子 351/193、prenyl 黄酮 -55/-69 | prenyl-saponin-msms |
| 甘草专属（DDTK 方法学、亚硫酸盐加合物、黄酮糖苷生物碱） | licorice-ddtk-profiling |
| 黄酮醇 O-糖苷（3-O/7-O 判别、[Y₀−H]•⁻ 自由基） | flavonoid-glycoside-msn |
| 皂苷通用糖链装配（497/339/321 系列） | licorice-ddtk-profiling（saponin-assembly） |
| 通用碎裂理论（EE 规则、Domon-Costello 命名） | msms-decode |

**第 0 步适配**：本库条件为 QTRAP（AB Sciex）TurboIonspray——正离子 DP 180 V/CE 100 eV/
AF2 90-120 eV；负离子 DP −130 V/CE −40 eV/AF2 80-100 eV；Q1/Q3 unit。皂苷类
[M+Na]⁺ 需要高 CE（≥80 eV）才碎裂；其他平台需重新优化碰撞能。
