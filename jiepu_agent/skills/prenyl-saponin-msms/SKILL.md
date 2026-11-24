---
name: prenyl-saponin-msms
description: "异戊烯基黄酮/香豆素 + 三萜皂苷的负离子 MS/MS 专属规则库（prenyl 丢失系列 -55/-69/-86、香豆素 CO2/CO 诊断、甘草皂苷 m/z 351 特征碎片），蒸馏自 Qiao X et al., J. Chromatogr. A 1402 (2015) 36-45 + 补充材料（LCQ 离子阱 MSn + IT-TOF HRMS <3 ppm）。触发场景：甘草/豆科植物酚类谱图解读、prenyl（异戊烯基）取代黄酮的 -55/-69/-86 Da 丢失归属、香豆素 -44(CO2)/-28(CO) 诊断丢失、三萜皂苷 [M-H-176] 葡糖醛酸丢失与 m/z 351 特征碎片、负离子 flavanone/chalcone 的 C 环裂解（119/135/153）、双甲氧基 -15 系列。与 flavonoid-msms（苷元正离子 HRAM）边界：正离子黄酮规则 → flavonoid-msms/flavonoid-pmf-msms；prenyl/香豆素/皂苷负离子专属 → 本 skill；糖苷/花青素 → flavonoid-glycoside-msms；通用理论 → msms-decode。"
---

# Prenyl / Coumarin / Triterpenoid Saponin MS/MS Rules（异戊烯基黄酮·香豆素·三萜皂苷碎裂规律）

**Source**: Qiao X et al. *Separation and characterization of phenolic compounds and triterpenoid
saponins in licorice (Glycyrrhiza uralensis) using mobile phase-dependent RP×RP comprehensive
two-dimensional liquid chromatography coupled with mass spectrometry*. J. Chromatogr. A 1402 (2015)
36-45. DOI: 10.1016/j.chroma.2015.05.006（北大 Min Ye 团队）+ **补充材料 SI**（含正文没有的
MS/MS 碎裂规律段落、Table 1S HRMS 21 化合物 <3 ppm、Figure 6S 标准品负离子谱图）
**Generated**: 2026-08-18（resource2skill 蒸馏，主文 + SI 双文件）
**⚠ 质量声明**: 全部为**负离子模式**（ESI）。MSn 数据来自 LCQ 离子阱（**低分辨**，m/z 为整数
名义值）；HRMS 数据来自 IT-TOF（SI Table 1S，质量误差 <3 ppm）。精确归属以 Table 1S 的
HRMS 为准，其余名义值须过 calc_* 工具复核。

## How to Use This Skill

- **prenyl 取代黄酮谱图** — -55/-69 主丢失、-56/-68 重排变体、-86 环化（`rules/prenyl-loss.md`，PL-1~6）
- **香豆素谱图** — -44(CO2)/-28(CO) 诊断丢失（`rules/coumarin-dpi.md`，CM-1~3）
- **三萜皂苷谱图** — m/z 351 特征碎片、-176 葡糖醛酸、-150 Ara/Api（`rules/triterpenoid-saponin.md`，SA-1~4）
- **负离子 flavanone/chalcone** — C 环裂解 119/135/153（`rules/negative-flavanone-chalcone.md`，FC-1~4）
- **甘草酚类综合** — 双甲氧基 -15×2、-110 二羟基苯、判定流程 + Table 2/1S 实测数据
  （`rules/glycyrrhiza-phenolic.md`，GP-1~5）

## 数值计算（优先用已注册的 calc_* 工具，不要手算）

与其余 skill 共用 7 个已注册工具。典型调用链：`calc_exact_mass`（Table 1S 分子式复核）→
`match_neutral_loss`（prenyl 系列：55.0548 C4H7 / 69.0704 C5H9 / 68.0626 C5H8 / 86.0732 C5H10O；
香豆素：43.9898 CO2 / 27.9949 CO；皂苷：176.0321 GluA / 150.0528 Ara/Api）→
`enumerate_formulas`（低分辨整数 m/z 的分子式候选）。

**丢失精确质量速查**（本 skill 负离子专属）：-55 C4H7·、-56 C4H8、-68 C5H8、-69 C5H9·、
-86 C5H10O、-110 C6H6O2（二羟基苯）、-150 C5H10O5（Ara/Api 残基）、-176 C6H8O6（GluA 残基）、
-44 CO2、-28 CO、-15 CH3·。

## 与既有 skill 的边界分工

| 场景 | 用哪个 |
|------|--------|
| prenyl 取代黄酮（-55/-69/-86）、香豆素（-44/-28）、三萜皂苷（351/-176/-150）、负离子 flavanone/chalcone C 环裂解 | **本 skill** |
| 苷元正离子 HRAM 规则（诊断离子 153/167/151、CH4 丢失、EBG 判据）；isoflavonoid 正离子 CO 丢失（NI-5 体系） | flavonoid-msms |
| 多甲氧基黄酮（2-7 OCH3）正离子 RDA/-15 系列 | flavonoid-pmf-msms |
| 糖苷碎裂、花青素 [M]+、环裂解命名体系 | flavonoid-glycoside-msms |
| 通用碎裂理论（EE 规则、互补离子、中性丢失枚举） | msms-decode |

**交叉对照**：本库负离子 flavanone/chalcone 的 C 环裂解（119/135）与 flavonoid-glycoside-msms
NI 系（1,3A- 等）同为负离子黄酮裂解，机制互补（本篇为无取代苷元 255 骨架）；prenyl 规则
与 flavonoid-msms 的 isoflavonoid 正离子规则同族，可互证（甘草 isoflavone 多数带 prenyl）。

## 核心速查（详见 rules/）

**五类负离子诊断信号**：

| 类别 | 诊断信号 | 判定 |
|------|---------|------|
| Prenyl 取代 | [M-H-55]⁻/-69⁻ 主丢失；-56/-68 重排变体；-86（环化） | isoflavone/chalcone/flavanone 带异戊烯基 |
| 香豆素 | -44 (CO₂) / -28 (CO) | 香豆素母核诊断（MS3 中清晰） |
| 三萜皂苷 | **m/z 351** [GluA-GluA−H]⁻；-176（GluA）；-150（Ara/Api） | 甘草型双糖醛酸皂苷 |
| flavanone/chalcone | [M-H]⁻ 255 → 119/135/153（C 环裂解） | 苷元级 flavanone/chalcone |
| 甲氧基 | -15 (CH₃·) 系列（如 -15×2 = 双甲氧基） | 先于 prenyl 裂解 |

**isoflavone 骨架判据**：40% 碰撞能下 isoflavone 骨架几乎不裂解——碎片全来自取代基
（prenyl/甲氧基）丢失，骨架碎片缺失本身是 isoflavone 的阳性信号（与 flavanone/chalcone
的 C 环裂解行为相反）。

## 关键纪律

1. **低分辨与 HRMS 分层**：Table 2 与 MSn 为离子阱整数 m/z（名义值）；分子式必须用
   Table 1S 类 HRMS（<3 ppm）确认，不得凭整数 m/z 断言分子式
2. **禁止凭 MS 区分同分异构**：35/48（liquiritigenin vs isoliquiritigenin）同 [M-H]⁻ 255、
   同 119/135/153 碎片——MS 不可分，必须靠 UV（λmax 371 vs 276/312）或标准品/保留时间
3. **-55/-69 与 -56/-68 并存是正常现象**：prenyl 自由基型与重排型丢失同时出现，
   不能因为两套系列都在就误判"有两个 prenyl"——只有 -55 与 -69 **同时**成对出现
   （同一 prenyl 的两种断裂）时仍可能只有一个 prenyl；多 prenyl 判据见 PL-5
4. **皂苷 m/z 351 是双 GluA 链证据**，单 GluA（-176）出现时不代表链长——[M-176] 后
   继续丢第二个 -176 才支持双糖醛酸链；351 本身即双链产物
5. **未收录 2DLC 方法学**（正交性/峰容量/shifted gradient 属色谱参数，非解谱规则）；
   如需复现采集条件可查主文 §2.3-2.6

## 已知限制

- 单一来源植物（G. uralensis）；7 个标准品系统规律 + 21 个未知物应用（Table 2）
- 全负离子模式；正离子皂苷/香豆素规则未覆盖（可后续补）
- 皂苷部分 -61/-62 丢失（819→758 等）原文未解释机制，本库仅作观察特征收录
  （SA-4），不作判定依据
- 56 个标准品结构（Figure 1）与 2DLC 色谱条件不入本库（参考主文）
