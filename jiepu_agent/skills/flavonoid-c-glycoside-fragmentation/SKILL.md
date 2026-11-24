---
name: flavonoid-c-glycoside-fragmentation
description: "黄酮 C-糖苷（含稀有 C-糖）负离子 MS/MS 交叉环裂解规则库（6 类 C-糖丢失系列精确质量 + C,O-双糖苷系统拆解 + 8 个 NMR 标准品验证碎片表），蒸馏自 Yuan et al., Acta Chromatogr. 33 (2021) 281-294（UPLC-ESI-Q-TOF，负离子，CE 25/35/45）。触发场景：负离子谱中 C-糖苷交叉环裂解丢失归属（己糖 -90/-120/-150、戊糖 -60/-90/-120、鼠李糖 -74/-104/-134、波伊糖 -44/-74/-104、脱氢戊糖 -102）、C,O-双糖苷/二-C-糖苷拆解（Y₁ 端基糖丢失 → Y₁-H₂O → 内糖交叉环 → Y₀ → 1,3B⁻）、糖间键 1→2/1→6 判别、luteolin(285)/apigenin(269) 苷元 16 Da 系列。与 flavonoid-hram-diagnostics（正离子层，Jia 2019：常见己糖/戊糖 C-糖苷 -90/-120/-150 与 O-糖苷丢失）边界：常见糖丢失正负离子两库互补；稀有 C-糖（鼠李糖/波伊糖/脱氢戊糖）丢失系列、C,O-双糖苷系统拆解步骤、NMR 验证碎片表 → 本 skill；糖苷位置异构（Y₀-H•/Y₀ 比值）→ flavonoid-glycoside-isomers；环裂解命名体系（名义质量）→ flavonoid-glycoside-msms；C-糖苷 6-C vs 8-C 位置比值判别本库无数据（Abad-García 2008 RCM 付费墙，未蒸馏）。"
---

# Flavonoid C-Glycoside Fragmentation（黄酮 C-糖苷负离子碎裂规则库）

**Source**: Yuan T, Guo XF, Shao SY, An RM, Wang J, Sun J. *Characterization and identification of
flavonoids from Bambusa chungii leaves extract by UPLC-ESI-Q-TOF-MS/MS*.
Acta Chromatogr. 33 (2021) 3, 281-294. DOI: 10.1556/1326.2020.00777（CC BY-NC 4.0，负离子 QTOF）
**Dataset**: 22 个黄酮糖苷（4 C-糖苷 / 2 O-糖苷 / 1 二-C-糖苷 / 3 二-C,O-糖苷 / 12 C,O-二糖苷），
其中 8 个经 NMR + 标品确证（isoorientin、isovitexin、化合物 2/4/5/7/10/14）
**Generated**: 2026-08-26（resource2skill 蒸馏，数值逐条 calc_exact_mass 验算校对）

## 质量声明（本库核心定位）

本库为 **C-糖苷专属**规则库，m/z 为 **HRAM 精确质量**（负离子 [M−H]⁻ 层）。
论文 Table 1 碎片实测值存在 ±2~5 mDa 噪声，**本库所有数值已用 calc_exact_mass
规范化**——引用时一律以本库表值为准，不要再取论文原值。

## How to Use This Skill

- **C-糖苷判定与糖类型归属** — 负离子谱出现完整交叉环裂解系列（无主导苷元丢失）→
  实测丢失用 `match_neutral_loss` 匹配 `rules/c-glycoside-crossring-losses.md` 六类系列
  → 判糖类型（己糖/戊糖/鼠李糖/波伊糖/脱氢戊糖）
- **C,O-双糖苷拆解** — 按 `rules/c-o-diglycoside-fragmentation.md` 五步拆解：
  Y₁ 端基糖丢失 → Y₁−H₂O → 内 C-糖交叉环系列 → Y₀ 苷元（285 luteolin / 269 apigenin，
  相差 16 Da 系列互证）→ 1,3B⁻ 判 B 环羟化
- **糖间键判别** — 出现 0,2X₁ 内部裂解（内糖 −120）→ 该 O-糖连在糖的 2″ 位
  （rhamnosyl(1→2)glucoside 案例）
- **NMR 验证数据点** — 需要可交叉验证的标准品碎片（Y₀−H•/Y₀ 丰度、0,2X 基峰等）→
  `rules/verified-fragment-table.md`

## 硬性规则

1. **所有 m/z 为精确质量**（本库 calc 规范化值）；名义质量层在
   flavonoid-glycoside-msms
2. 丢失归属必须匹配**完整系列**，不只看单个丢失——120 Da 同时是己糖 0,2X 和戊糖 0,1X，
   单峰无法区分，须系列整体匹配（-90/-120 同时出现 → 戊糖；-90/-120/-150 → 己糖）
3. 与实测 m/z 比对用 `calc_ppm`（判据碎片建议 ≤5 ppm；本论文碎片噪声 ±2~5 mDa ≈
   4~10 ppm，超出时以化学合理性 + 系列完整性裁决）
4. **本库不判 6-C vs 8-C 位置**：源论文 8-C 化合物全部为文献推断（无标品），
   且化合物 17 正文(6-C)/表格(8-C)自相矛盾——位置判别留白，勿硬编规则
5. C-糖苷碎裂需较高碰撞能（本论文 CE 25 eV 起，二糖苷 35 eV）；低 CE 下不出系列峰
   不代表非 C-糖苷，先升 CE 复测

## 数值计算（优先用已注册的 calc_* 工具，不要手算）

与其余黄酮 skill 共用同一套 7 个已注册工具：`calc_exact_mass` / `calc_ppm` /
`enumerate_formulas` / `calc_isotope_pattern` / `match_neutral_loss` /
`find_complementary_ions` / `evaluate_structure_hypotheses`。

**典型调用链**：实测 [M−H]⁻ → `calc_exact_mass`(验算前体式) → 系列丢失 →
`match_neutral_loss`(归属糖类型) → `evaluate_structure_hypotheses`(候选结构裁决)。

## 与既有 skill 的边界分工

| 场景 | 用哪个 |
|------|--------|
| 稀有 C-糖丢失系列（鼠李糖 -74/-104/-134、波伊糖 -44/-74/-104、脱氢戊糖 -102）、C,O-双糖苷拆解步骤、NMR 验证碎片表 | **本 skill** |
| 常见己糖/戊糖 C-糖苷 -90/-120/-150、O-糖苷 -162/-146/-132/-174 精确丢失（正离子层） | flavonoid-hram-diagnostics |
| 糖苷位置异构判别（Y₀−H•/Y₀ 比值、糖基位置、1→2 vs 1→6 强度阈值） | flavonoid-glycoside-isomers |
| 环裂解命名体系（1,3A⁻/0,2X 等，名义质量）、糖苷碎裂模式、花青素 | flavonoid-glycoside-msms |
| 苷元类别判定（153/167/151、EBG） | flavonoid-msms |
| 通用碎裂理论 | msms-decode |

**第 0 步适配**：本库数值蒸馏自 Agilent QTOF 负离子数据（formic acid 流动相，
CE 25/35/45 eV，8 标品 NMR 确证）。若目标谱图平台/碰撞能不同，先用
`calc_exact_mass` 验证丢失质量守恒，再引用系列判据（丢失系列本身与平台无关，
丰度阈值会变）。
