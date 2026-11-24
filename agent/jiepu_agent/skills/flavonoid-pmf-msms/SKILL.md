---
name: flavonoid-pmf-msms
description: "多甲氧基黄酮（PMF，2-7 个 OCH3/OH 取代）MS/MS 专属规则库（分子量筛表 + 三类 DPI 丢失系列 + RDA 优先判据），蒸馏自 Zhang JY et al., Talanta 124 (2014) 111-122（LTQ-Orbitrap HRAM <5 ppm，18 标准品 CID-MS/MS + 柑橘叶 135 PMF 实测）。触发场景：多甲氧基黄酮谱图解读、[M+H-15]/[M+H-30]/[M+H-45] 基峰系列归属、甲氧基黄酮分子式筛选（222/224 母核 +30/+16 枚举）、flavanone/chalcone 的 RDA 优先判定、x/y 键 RDA 碎片（221/211）归属。与 flavonoid-msms（苷元通用 HRAM 规则，≤2 取代基）边界：≤2 个甲氧基的苷元（rhamnetin/isorhamnetin 等）→ flavonoid-msms；2-7 个取代的 PMF 专属规则 → 本 skill；糖苷/花青素/环裂解命名体系 → flavonoid-glycoside-msms；通用碎裂理论 → msms-decode。"
---

# Flavonoid PMF MS/MS Fragmentation Rules（多甲氧基黄酮碎裂规律）

**Source**: Zhang JY et al. *Rapid screening and identification of target constituents using full
scan-parent ions list-dynamic exclusion acquisition coupled to diagnostic product ions analysis on
a hybrid LTQ-Orbitrap mass spectrometer*. Talanta 124 (2014) 111-122. DOI: 10.1016/j.talanta.2013.11.025
（北京中医药大学；18 个 PMF 标准品 CID-MS/MS + Citrus reticulata 叶 135 PMF 实测）
**Generated**: 2026-08-18（resource2skill 蒸馏）
**⚠ 质量声明**: 本库为 **HRAM 精确质量**（LTQ-Orbitrap，外部校准 <5 ppm，CID 35%，隔离宽度
2.0 Da）；所有 m/z 为实测精确值（表内列出分子式），可放心用 calc_* 工具互验。
**范围**: 多甲氧基黄酮 PMF = flavone/flavanone/chalcone 骨架上 2-7 个 OCH3/OH 取代（含
OH-PMF 羟基化多甲氧基黄酮）。单一甲氧基（≤2 取代）苷元规则见 flavonoid-msms。

## How to Use This Skill

- **分子式初筛** — 给出 [M+H]+ → 反推取代基组合（`rules/screening-table.md`，SM-1~3）
- **flavone 谱图** — 基峰 -15/-30/-45 系列 + 12 种丢失清单（`rules/pmf-flavone-dpi.md`，FD-1~4）
- **flavanone 谱图** — RDA 优先判据 + 221/181 归属（`rules/pmf-flavanone-rda.md`，FR-1~4）
- **chalcone 谱图** — x/y 键 RDA + 221/211 归属（`rules/pmf-chalcone-rda.md`，CR-1~4）
- **判定边界** — 取代位置异构体/ flavanone vs chalcone 不可分（`rules/identification-limits.md`，IL-1~3）

## 数值计算（优先用已注册的 calc_* 工具，不要手算）

与其余 skill 共用同一套 7 个已注册工具。PMF 典型调用链：
`calc_exact_mass`(核对 [M+H]+ 与碎片精确质量) → `enumerate_formulas`(分子式候选，参照
SM-2 的 C15H11O2 母核枚举逻辑) → `match_neutral_loss`(归属丢失系列)。

**30 Da 二义性（关键精确质量分辨）**：名义质量 -30 可能是 2CH3·（30.0469）或 CH2O（30.0106）。
PMF 场景 -30 优先判 2CH3·，但须用 `match_neutral_loss` 精确区分——两值差 36 mDa（~120 ppm
@m/z 300），在 HRAM <5 ppm 下完全可分。

## 与既有 skill 的边界分工

| 场景 | 用哪个 |
|------|--------|
| 2-7 取代的 PMF（全甲氧基 + OH-PMF）分子式筛选、三类 DPI、RDA 优先判据 | **本 skill** |
| ≤2 取代的苷元 HRAM 规则（rhamnetin/isorhamnetin 等 1-2 甲氧基，诊断离子 153/167/151） | flavonoid-msms |
| 糖苷碎裂、花青素 [M]+、环裂解离子命名体系（1,3A+/1,4B+） | flavonoid-glycoside-msms |
| 通用碎裂理论（EE 规则、互补离子、RDA 机理、中性丢失枚举） | msms-decode |

**交叉对照**：本库 flavanone 的 1,3A+（181）与 1,4B+（221）与 flavonoid-glycoside-msms
RC-1/RC-4 的 RDA 命名一致（LIPID MAPS 综述 flavanone 亦出 1,4B+ 165/163 系）——区别在
**取代基载荷**：PMF 场景 RDA 碎片携带甲氧基（221 = 含 2 OCH3 的 B 环+部分 C 环），且
RDA 是**先于**中性丢失的主导路径。CH3·/CH4 丢失规则与 flavonoid-msms radical-loss.md 同类，
本库扩展为多甲氧基的 -15/-30/-45 序列。

## 核心速查（详见 rules/）

**三类 PMF 的判定入口**（[M+H]+ 正离子 CID）：

| 亚类 | 主导路径 | 基峰/特征离子 | 关键区分点 |
|------|---------|--------------|-----------|
| Polymethoxyflavone | 甲基自由基丢失 | [M+H-15]+、[M+H-30]+、[M+H-45]+（丢 1/2/3 个 CH3·） | 无 RDA 碎片 |
| Polymethoxyflavanone | **RDA 先于中性丢失** | m/z 221.0813（C12H13O4+，1,4 位 RDA）；次要 181.0501（C9H9O4+，1,3 位 RDA） | 先见 RDA 碎片再丢失系列 |
| Polymethoxychalcone | X/Y 键 RDA | xB+ m/z 221.0812（C12H13O4+）；yA+ m/z 211.0608（C10H11O5+） | 与 flavanone 共享 221，MS 不可分 |

**flavone 完整丢失清单**（MS2/MS3 检出，名义值）：15 (CH3·)、16 (CH4)、18 (H2O)、28 (CO)、
29 (HCO·)、30 (2CH3·)、31 (OCH3·)、33 (H2O+CH3)、43 (CH3·+CO)、44 (HCO·+CH3·)、46 (H2O+CO)、
48 (2CH3·+H2O)、59 (2CH3·+HCO·)、61 (H2O+CO+CH3·)。（59 的精确归属见 pmf-flavone-dpi.md FD-2
注意项：原文标注 2CH3·，精确质量上 59 = 2CH3·+HCO·。）

**分子式筛表入口**：母核分子量 flavone 222 / flavanone 224 / chalcone 224；
每个 OCH3 +30、每个 OH +16；2-7 个取代位 → 42 个分子量（32 个唯一值），
[M+H]+ 从 283 到 435（完整表见 rules/screening-table.md）。

## 关键纪律

1. **禁止声称取代位置**：PMF 取代异构体无法由 MS/MS 判定（论文 181 实测均只能到
   "M-羟基-N-甲氧基"级别，Table 4 33 类）——输出必须留到该粒度，不得臆测具体位点
2. **flavanone/chalcone 二选一并存**：两者共享 221/181 RDA 碎片 + 6'-OH 环化平衡，
   低丰度样品不可区分——判定写 "flavanone or chalcone"，禁止硬判
3. **先 RDA 后丢失 vs 先丢 CH3· 是互斥路径**：基峰是 221/181 系 → flavanone/chalcone；
   基峰是 [M+H-15]/[M+H-30] 系 → flavone。不得混用两条路径同时解释
4. **OH-PMF 例外**：含 OH 的 PMF flavone 基峰可为 [M+H-33]+（H2O+CH3）或 [M+H-61]+
   （H2O+CO+CH3）——基峰非 -15/-30 系列不排除 PMF（标准品 4/6/10 实测）
5. **精确质量为纲**：本库数据来自 HRAM 实测（<5 ppm），与名义质量 skill 混用时以
   精确质量为准；-30 丢失先分辨 2CH3· vs CH2O（见上文 30 Da 二义性）
6. **DBE/分子式纪律**：PMF 分子式枚举用完整母核 C15H11O2（对应分子量 222 母核）+
   取代基整体枚举（msi.m 逻辑），**不要**拆"核心+侧链"分别算 DBE（项目 REFLECTION
   教训：拆分法会把 PMF 误判出错误分子式族）

## 已知限制

- 单一植物来源（Citrus reticulata Blanco 叶）；18 个标准品（12 flavone + 2 flavanone + 4 chalcone）
- 仪器参数为 LTQ-Orbitrap 正离子 ESI；负离子模式 PMF 规则本库未覆盖
- 181 个实测候选仅 135 个确认为 PMF（28 个无 MS/MS、18 个碎裂路径不符）——
  无 MS/MS 时只能报候选分子式，不得判定结构
