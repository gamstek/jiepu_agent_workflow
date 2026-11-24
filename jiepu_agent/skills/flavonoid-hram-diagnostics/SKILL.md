---
name: flavonoid-hram-diagnostics
description: "黄酮类 HRAM 精确质量诊断碎片规则库（27 特征碎片表 + C/O-糖苷精确中性丢失 + 同 m/z 跨类异构判别），蒸馏自 Jia et al., J. Chromatogr. A 1608 (2019) 460408（Q-Orbitrap 六类黄酮）。触发场景：HRAM/Orbitrap/Q-TOF 谱图中黄酮碎片精确质量归属与查询、[M+H-90/-120/-150] C-糖苷交叉环裂解丢失验证、[M+H-162/-146/-132/-174] 糖基丢失精确归属、同 m/z 跨类异构体判别（如 m/z 287.05501 花青素 vs 黄酮）、花青素 [M-Cl]+ 电离识别。与 flavonoid-glycoside-msms（名义质量层：环裂解命名/糖苷碎裂模式，m/z 为整数）边界：精确质量查询与验证 → 本 skill；与 flavonoid-msms（苷元 HRAM 判据 153/167/151、EBG）边界：苷元类别判定 → flavonoid-msms，碎片精确质量全表查询与糖苷层 → 本 skill；通用碎裂理论 → msms-decode。"
---

# Flavonoid HRAM Diagnostic Fragments（黄酮精确质量诊断碎片）

**Source**: Jia W, Shi L, Zhang F, Chang J, Chu X. *High-throughput mass spectrometry scheme
for screening and quantification of flavonoids in antioxidant nutraceuticals*.
J. Chromatogr. A 1608 (2019) 460408. DOI: 10.1016/j.chroma.2019.460408（Q-Orbitrap，正离子）
**Dataset**: 42 个黄酮标准品（6 类：flavanols 2 / flavones 3 / flavanones 4 / anthocyanidins 7
/ flavonols 11 / isoflavones 15）+ 27 个特征碎片精确质量 + 糖苷中性丢失精确质量
**Generated**: 2026-08-19（resource2skill 蒸馏，数值逐条验算校对）

## 质量声明（本库核心定位）

本库 m/z 全部为 **HRAM 精确质量**（5 位小数），与 flavonoid-glycoside-msms 的
**名义质量**（整数）层互补。查表结果一律用 `calc_exact_mass` 复核后再下结论。

## How to Use This Skill

- **碎片归属** — 实测碎片精确质量 → `calc_exact_mass` 验算 → 查 27 碎片表
  （`rules/fragment-table.md`）判黄酮特征性 → 结合中性丢失归属结构
- **糖苷判定** — 前体 [M+H]+ 与碎片差值 → `match_neutral_loss` 匹配精确丢失
  （C-糖苷 90.03114/120.04171/150.05227；O-糖苷 162.05227/146.05736/132.04171/174.05227，
  见 `rules/glycoside-neutral-losses.md`）
- **同 m/z 异构体** — 两个异构体候选共享前体 m/z 时 → 用各自专属碎片判别
  （`rules/isomer-discrimination.md`）
- **花青素** — 出现 [M-Cl]+ 电离（m/z = 分子式-35Cl+电子）→ 按花青素规则处理，
  警惕与同 m/z 黄酮 [M+H]+ 混淆

## 硬性规则

1. **所有 m/z 是精确质量**；名义质量只在 flavonoid-glycoside-msms 层使用
2. 与实测 m/z 比对用 **ppm 容差**（论文体系 <5 ppm；判据碎片建议 ≤2 ppm），
   用 `calc_ppm` 计算，不目测
3. 表中任一数值引用前先过 `calc_exact_mass`——本库已校对，但引用链应可复核
4. 中性丢失归属必须同时满足：精确质量（<2 ppm）+ 化学合理性（糖元组成）
5. 跨类异构判别不能只靠前体 m/z 相同下结论，必须有类专属碎片佐证

## 数值计算（优先用已注册的 calc_* 工具，不要手算）

与其余黄酮 skill 共用同一套 7 个已注册工具：`calc_exact_mass` / `calc_ppm` /
`enumerate_formulas` / `calc_isotope_pattern` / `match_neutral_loss` /
`find_complementary_ions` / `evaluate_structure_hypotheses`。

**典型调用链**：`calc_exact_mass`(验算候选碎片式) → `match_neutral_loss`(归属丢失) →
`enumerate_formulas`(确认元素组成) → 查本库表定性。

## 与既有 skill 的边界分工

| 场景 | 用哪个 |
|------|--------|
| 碎片精确质量查询（27 表）、精确中性丢失、同 m/z 异构判别、[M-Cl]+ | **本 skill** |
| 环裂解命名（1,3A+/0,2A+/0,4B+）、糖苷碎裂模式、花青素碎裂规律（名义质量） | flavonoid-glycoside-msms |
| 苷元类别判定（153/167/151、EBG 判据） | flavonoid-msms |
| 通用碎裂理论（EE 规则、互补离子） | msms-decode |
| 保留时间预测/校准 | flavonoid-qsrr-rt |

**第 0 步适配**：本库数值蒸馏自 Q-Orbitrap 正离子数据（NCE 15/30/45 阶梯）。若目标谱图为
其他 HRAM 平台/负离子模式，先用 `calc_exact_mass` 验证碎片质量守恒，再引用判据。
