---
name: polyphenol-class-scoring-ms2
description: "多酚类打分碎片判别库（Compound Discoverer 类打分体系：flavone/flavonol/flavanone/flavanonol/flavanol/isoflavone/anthocyanin/cannflavin/HBA/HCA 10 类 × 31 个代表苷元的特征碎片表，每条带精确质量 + 相对强度权重；异戊烯基 −Prenyl 68 u 丢失链；花青素 [M]⁺ 阳离子碎片；酚酸 −CO₂ 通道；C 环饱和类的脱水/1,4A⁻ 判别离子；45,567 条多酚数据库构建规则与 Compound Discoverer 5 ppm/0.2 min 工作流参数），蒸馏自 Cerrato et al., Talanta 209 (2020) 120573（Orbitrap HCD，工业大麻多酚谱）。触发场景：未知 MS² 谱的多酚类别判定（黄酮 vs 黄酮醇 vs 异黄酮 vs 花青素 vs 酚酸）、甲氧基黄酮 −15 系列归属、异戊烯基黄酮 −68 u 丢失、花青素阳离子 m/z 系列解读、饱和 C 环黄酮类（flavanone/flavanonol/flavanol）脱水与 1,4A⁻ 判别、酚酸脱羧通道、按相对强度权重给候选化合物打分排序、多酚数据库候选枚举（base units 组合）、软件辅助注释工作流参数（5 ppm 质量容差、类打分 0% 过滤）。与 flavonoid-hram-diagnostics（碎片→归属视角）边界：本库为类打分/判类视角（强度权重即打分系数）；与 flavonoid-cring-cleavage（C 环裂解命名）边界：本库收完整类表+权重，裂解命名不重复展开。"
---

# 多酚类打分碎片判别（Polyphenol Class Scoring MS²）

**Source**: Cerrato A, et al. *A new software-assisted analytical workflow based on high-resolution
mass spectrometry for the systematic study of phenolic compounds in complex matrices*.
Talanta 209 (2020) 120573（Orbitrap 70k FWHM，HCD stepped NCE，TOP-5 DDA，正/负离子；
应用矩阵：工业大麻 Cannabis sativa，147 个化合物）
**Source files**: `方法/黄酮类化合物裂解-A new software-assisted analytical workflow based on
high-resolution mass.docx`（补充材料 S1–S13）+ `.pdf`（正文）
**Generated**: 2026-08-19（resource2skill 蒸馏；全表结构化导出自 docx XML，数字已全量验算）

## 质量声明

- 本库数值 = Compound Discoverer 3.0 **Compound Class Scoring** 的碎片定义
  （精确质量 + 相对强度 %）——**打分权重**视角，与碎片归属视角互补
- 全部碎片已结构化验算：母离子 [M+H]⁺/[M−H]⁻/[M]⁺ 60/61 项 ±3 ppm 自洽；
  1 处文档错误已修正（Table S10 Peonidin 列，见 provenance）
- 本库为**精确质量层**（4 位小数，Orbitrap 实测定义值）；名义质量初筛用整数 u

## How to Use This Skill

- **未知谱判类** — 按 `rules/scoring-guide.md` 四步流程：母离子定候选类 →
  逐类匹配碎片通道 + 强度权重 → 判别性通道定类 → 权重校验
- **黄酮/黄酮醇**（flavone/flavonol 12 苷元全表）— `rules/flavone-flavonol-scoring.md`
- **C 环饱和类**（flavanone/flavanonol/flavanol，脱水 + 1,4A⁻ 判别）— `rules/saturated-c-ring-scoring.md`
- **异黄酮 / 花青素**（0,3B⁻；[M]⁺ 阳离子 m/z 系列）— `rules/isoflavone-anthocyanin-scoring.md`
- **异戊烯基黄酮 / 酚酸**（−Prenyl 68 链；−CO₂ 基峰）— `rules/cannflavin-phenolic-acids-scoring.md`
- **候选枚举 / 工作流参数**（base units 组合 45,567 条、5 ppm/0.2 min、加合离子清单）— `rules/database-workflow.md`

## 硬性规则

1. **强度权重是打分依据，不是可选的注释**——同通道相对强度偏差大时先复查类归属
2. 花青素只在正离子以 [M]⁺ 阳离子出现；负离子谱没有花青素母核通道
3. [M−Prenyl+H]⁺ 313.0711 是 cannflavin 专属——其他黄酮类无 68 u 丢失
4. 类打分只对**未糖基化/去糖后**的苷元谱有效：糖缀合物先走
   flavonoid-glycoside-msn / -isomers 去糖，再回来判类
5. 判别至少 2 个独立通道命中（如 1,3A⁻ 151.0036 + −CH₃ 系列），单通道不下结论
6. **候选穷举**——同 m/z 异构体必须按母核大类 × 取代模式穷举全（C15H10O5 =
   apigenin(flavone)/genistein(isoflavone)/galangin(flavonol 3,5,7)；C16H12O5 =
   genkwanin(flavone)/biochanin A(isoflavone)），禁止只列常见候选二选一
7. **专属通道是硬判据，不得普通化归因**——0,2A⁺ 165.0187 仅 flavonol（3-OH 存在，
   跨 kaempferol/quercetin/morin 等苷元通用，与 B 环取代无关）：谱中出现 165.019
   不得归为 1,3A⁺−CO，必须计入 flavonol 证据；[M−2CO+H]⁺ 199.0756(daidzein)/
   215.0705(genistein)/229.0861(biochanin A) 仅 isoflavone：不得归为普通 2CO 丢失；
   1,3B⁺ 119.0494 强峰 = flavone 且 B 环含 4'-OH；B 环无取代时 119 极弱 + 105 苯甲酰基强
7a. **105/119 反向约束**——105 苯甲酰基强 + 119 极弱只证明 B 环无取代（必要不充分，
   flavone 与 flavonol 的 B 环无取代型都给强 105），不能单独定 galangin 型；确证
   flavonol 必须 0,2A⁺ 165.0187 存在（3-OH）；165 缺失 = 无 3-OH → 指向 flavone
   （如 5,7-diOH-8-OMe），禁止用"3-OH 被甲氧基甲基化"来圆 165 缺失（3-OMe 需
   165 缺失 + [M−CH3]⁺ 系列 + 无 8-OMe 证据多重佐证才可考虑）
8. **跨表核对**——候选含黄酮/黄酮醇/异黄酮时，必须同时对照 S4/S5/S9 三张表逐候选核对，
   只查一张表就定案视为违反本规则（如 IS-4b 只覆盖 apigenin/genistein 二分，
   galangin 需查 S5 表 0,2A⁺ 通道才能发现）

## 数值计算（沿用已注册 calc_* 工具）

与其余黄酮 skill 共用：`calc_exact_mass` / `calc_ppm` / `enumerate_formulas` /
`calc_isotope_pattern` / `match_neutral_loss` / `find_complementary_ions` /
`evaluate_structure_hypotheses`。候选枚举思路见 database-workflow.md §2
（base units 组合 → enumerate_formulas 对拍）。

## 与既有 skill 的边界分工

| 场景 | 用哪个 |
|------|--------|
| 多酚类判定/打分（10 类 × 31 苷元全表 + 强度权重）、异戊烯基/花青素/酚酸/饱和 C 环类 | **本 skill** |
| 碎片→具体结构归属、HRAM 精确碎片表（27 条）、同 m/z 跨类异构 | flavonoid-hram-diagnostics |
| C 环裂解命名（RDA/1,3A 等符号的机制解释） | flavonoid-cring-cleavage |
| 糖缀合物（糖位置/糖间键/3,7-二-O/乙酰基） | flavonoid-glycoside-msn / -isomers |
| 异黄酮碎裂规律 | isoflavone-msms |
| 苷元类别判定（153/167/151、EBG） | flavonoid-msms |
| 通用碎裂理论（EE 规则、互补离子） | msms-decode |
| 保留时间预测/校准（Table S3 的 32 标准品 RT 可作校准点） | flavonoid-qsrr-rt |

**第 0 步适配**：本库权重蒸馏自 Orbitrap HCD（stepped NCE 三档）数据。
其他平台（Q-TOF/QTRAP）的碎片通道 m/z 不变，但**相对强度权重会偏移**——
跨平台打分前先用本地标准品标定各通道权重。
