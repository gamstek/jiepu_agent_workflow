---
name: flavonoid-glycoside-msms
description: "黄酮糖苷/花青素 MS/MS 碎裂规律规则库（环裂解离子命名体系 + 糖苷碎裂 + 花青素专属），蒸馏自 Perumal & Sabareesh, Chem. Biodiversity 2026, 23:e03379（LIPID MAPS 数据库 6100 黄酮分类分析综述）。触发场景：黄酮糖苷（O-苷/C-苷）谱图解读、-162 Da 糖丢失归属、二糖/三糖 interglycosidic 键裂解、花青素 [M]+ 碎裂、环裂解离子（1,3A+/0,2A+/0,4B+ 等）归属、按分子量快速分类苷元/单糖苷/二糖苷/三糖苷。与 flavonoid-msms（苷元 HRAM 精确质量规则）边界：苷元精确质量诊断离子（153/167/151）与 EBG 判据 → flavonoid-msms；糖苷/花青素/环裂解命名体系 → 本 skill；通用碎裂理论（EE 规则、互补离子）→ msms-decode。"
---

# Flavonoid Glycoside MS/MS Fragmentation Rules（黄酮糖苷碎裂规律）

**Source**: Perumal U, Sabareesh V. *Molecular Structural Features and Tandem Mass Spectral
Characteristics of Flavonoids From the Analysis of the LIPID MAPS Database*.
Chemistry & Biodiversity 2026, 23:e03379. DOI: 10.1002/cbdv.202503379（VIT 印度，综述）
**Dataset**: LIPID MAPS 数据库 ~6100 个黄酮（200-800 Da：~3400 苷元 + ~2700 糖苷）分类分析
+ 文献碎裂规律汇总（Ma & Claeys 1997、Justino 2009、Fabre 2001、Oliveira 2001 等）
**Generated**: 2026-08-18（resource2skill 蒸馏）
**⚠ 质量声明**: 本库 m/z 均为**名义质量**（整数），非 HRAM 精确质量；精确质量校验走
flavonoid-msms 或 calc_* 工具。

## How to Use This Skill

- **无参数** — 加载核心框架（环裂解离子命名体系 + 糖苷碎裂规则）
- **环裂解离子查询** — 出现 1,3A+/0,2A+/0,4B+ 等离子 → 查亚类归属与结构含义（`rules/ring-cleavage-nomenclature.md`）
- **m/z → 亚类判定** — 给出碎片 m/z → 查各亚类代表离子表（`rules/subclass-diagnostic-ions.md`）
- **糖苷谱图** — 分子量分类（苷元/MGF/DGF/TGF）+ 糖丢失归属 + interglycosidic 裂解（`rules/glycoside-fragmentation.md`）
- **花青素谱图** — [M]+ 前体离子、0,3A+ 等专属规则（`rules/anthocyanidin-rules.md`）
- **负离子谱图** — 负离子丢失清单与专属离子（`rules/negative-ion-rules.md`）

## 数值计算（优先用已注册的 calc_* 工具，不要手算）

与 flavonoid-msms 共用同一套 7 个已注册工具：`calc_exact_mass` / `calc_ppm` /
`enumerate_formulas` / `calc_isotope_pattern` / `match_neutral_loss` /
`find_complementary_ions` / `evaluate_structure_hypotheses`。

**糖苷典型调用链**：`calc_exact_mass`(验证糖丢失 -162 = C6H10O5) →
`match_neutral_loss`(归属每个丢失) → `enumerate_formulas`(苷元部分分子式候选)。
本库名义质量仅作初筛，精确归属一律以精确质量为准。

## 与既有 skill 的边界分工

| 场景 | 用哪个 |
|------|--------|
| 糖苷碎裂（-162、interglycosidic、cross-ring）、花青素、环裂解命名体系 | **本 skill** |
| 苷元 HRAM 精确质量规则（诊断离子 153/167/151、CH4 丢失、EBG 异构体判据） | flavonoid-msms |
| 通用碎裂理论（EE 规则、互补离子、RDA 机理、中性丢失枚举） | msms-decode |
| 药物/农药等非黄酮化合物谱图 | msms-decode |

**交叉对照**：本库 1,3A+（luteolin/kaempferol m/z 153）与 flavonoid-msms 的 m/z 153
诊断离子（rC1,4^A，C7H5O4+）描述同类裂解，可互相印证；精确质量以 flavonoid-msms 为准。

## 核心速查（详见 rules/）

**环裂解离子体系**（正离子 [M+H]+，C 环键断命名）：
| 离子 | 出现条件 | 结构含义 | 代表 m/z |
|------|---------|---------|---------|
| 1,3A+ | 所有亚类（花青素除外） | A 环取代基 | 153（luteolin/kaempferol）、139（catechin） |
| 0,2A+ | 仅 flavanonols/flavonols | C3-OH + C4 酮 | 165（quercetin/taxifolin） |
| 0,2B+/1,3B+ | 需 C2=C3 双键 | B 环保留 | 137/133（luteolin）、121/135（kaempferol） |
| 1,4B+ | 无 C2=C3 | B 环保留 | 165（catechin）、163（eriodictyol） |
| 0,4B+ | 仅 flavanones | 伴随失水 | 147（naringenin） |
| 0,3A+ | 仅 anthocyanidins | C1-C2 双键 | 121（cyanidin 等） |
| B 环裂解 | 无 C2=C3 + C4 酮 | flavanonols/flavanones | 179/195（taxifolin 等） |

**糖苷核心规则**：O-糖苷 MGF 主导丢失 -162 Da（己糖）；C-糖苷糖丢失弱；
DGF/TGF 二糖/三糖走 interglycosidic 键（C-O-C）裂解 + cross-ring 裂解（X/Y/Z、A/B/C 命名）；
糖碎裂占主导 → MS/MS 一般无法判定糖在哪个环；负离子模式对糖苷更有用。

## 关键纪律

- **名义质量初筛，精确质量裁决**：本库 m/z 来自文献汇总（整数名义质量），
  判别后必须用 calc_* 工具做精确质量核对
- 规则适用条件必须带离子模式（正/负）与亚类——同 m/z 在不同亚类可指不同结构
  （如 m/z 165：0,2A+ 是 flavanonol/flavonol，1,4B+ 是 catechin）
- 本库规则源自综述汇总；超出 LIPID MAPS 范围（>800 Da、多聚体）的结论属外推，
  需在报告中标注
- 版权：Wiley 订阅期刊（非开放获取），内部使用；公开分发需先确认素材授权
