# 甘草酚类综合规则与实测数据（Glycyrrhiza Phenolics）

**来源**：正文 §3.3（p43-44）、Table 2（p43）、SI Table 1S
**数据**：负离子模式；MSn 名义质量（LCQ）+ HRMS <3 ppm（IT-TOF，SI Table 1S）

## 规则 GP-1：双甲氧基判定——-15 连续两次

- **内容**：连续两次 CH₃· 丢失（-15，-30 累计）→ **两个甲氧基**
- **实测锚点**：a（kumatakenin，[M-H]⁻ 313）：313 → 298（-15）→ 283（-15）
- **判定用法**：-15×n 系列数甲氧基个数；与 flavonoid-pmf-msms FD-1 的 -15/-30/-45
  基峰系列对照——本库为负离子连续丢失（非基峰判据），PMF 为正离子基峰判据，
  场景互斥（正离子甲氧基黄酮走 PMF 库）
- **可执行化**：`match_neutral_loss(15.0235, CH3)` 逐级核对
- **来源**：正文 §3.3（p43）

## 规则 GP-2：-110 Da = 二羟基苯环丢失（diphenylethanone 类诊断）

- **内容**：**中性丢失 110 Da 归因于一个二羟基苯环（C₆H₆O₂）**——diphenylethanone
  （二苯乙酮）类化合物的特征丢失（原文 "The neutral loss of 110 Da ... could be
  attributed to a dihydroxylated benzene ring"）
- **实测锚点**（Table 2）：n（licoriphenone，[M-H]⁻ 371）：371 → 261（-110）；
  t（glicophenone，357）：357 → 247（-110）；p（licofuranone，355）：355 → 245（-110）；
  c（prenylated licoriphenone，439）：439 → 421、261（-110-68 组合，prenyl 在 A 环）
- **判定用法**：-110 丢失 → diphenylethanone 类候选（或含二羟基苯单元的化合物）；
  与 -68 组合（c）→ 额外 prenyl 且位置可指 A 环（原文判定逻辑）
- **可执行化**：`match_neutral_loss(110.0368, C6H6O2)`
- **来源**：正文 §3.3（p44）+ Table 2

## 规则 GP-3：未知物表征判定流程（21 个未知物的实际操作）

1. **HRMS 定分子式**（IT-TOF，<3 ppm；Table 1S 全转录见下节）
2. **负离子 MS2/MS3 丢失系列匹配**：-15（甲氧基，PL-6）→ -55/-69/-86（prenyl，PL）
   → -44/-28（香豆素，CM-1）→ -110（二羟基苯，GP-2）→ -176/-150/351（皂苷，SA）
3. **骨架判型**：C 环裂解（119/135/153，FC）→ flavanone/chalcone；无骨架碎片 →
   isoflavone（PL-4）；香豆素信号 → CM-1
4. **UV 辅助**：λmax 区分同分异构（35 371 nm vs 48 276/312，FC-3）
5. **输出**：按证据强度分级（标准品对照 > 文献比对 > 规律外推），同位异构
   输出并集
- **来源**：主文 §2.4-2.5 + §3.3 实际操作归纳（[derived] 流程层，各步依据原文）

## 规则 GP-4：香豆素/黄酮丢失的极性-保留时间辅助判据

- **内容**：甘草酚类的**极性分组**与保留时间相关：diphenylethanones（n/t/p）与
  3',4'-二-OH flavanones（o/q）极性较大（2D 10-20 min 出峰）；多一个 prenyl
  （c/d）极性下降（25-35 min 出峰）
- **判定用法**：2DLC/色谱保留时间辅助验证 prenyl 数量判断（prenyl 越多越晚出峰）；
  仅作辅助，不作为独立判据
- **来源**：正文 §3.3（p44）

## 规则 GP-5：实测数据参考（Table 2 全转录 + Table 1S HRMS）

**21 个未知物（a-u）的负离子 MS2/MS3 与 HRMS 分子式**：

| No. | [M-H]⁻ | 分子式 | MS2（m/z） | MS3（m/z） | 鉴定 |
|-----|--------|--------|-----------|-----------|------|
| a | 313 | C17H14O6 | 313→298 | 298→283, 255 | Kumatakenin |
| b | 351 | C20H16O6 | 351→323, 307 | 323→295 | Demethylated glycyrol* |
| c | 439 | C26H32O6 | 439→421, 261 | 421→379,352,335,309,297; 261→233,205,191 | Prenylated licoriphenone* |
| d | 423 | C25H28O6 | 423→229, 193, 174 | 229→174 | Gancaonin E |
| e | 423 | C25H28O6 | 423→229, 193, 174 | 229→174 | Gancaonin E isomer* |
| f | 407 | C25H28O5 | 407→233 | 233→179,177,149,136 | 3-Hydroxyglabrol / glyinflanin A |
| g | 819 | C42H60O16 | 819→801,758,643,351 | — | Uralsaponin O |
| h | 863 | C44H64O17 | 863→845,819,687,351 | — | 22β-Acetoxylglycyrrhaldehyde |
| i | 837 | C42H62O17 | 837→819,775,661,485,351 | — | Licorice-saponin G2 isomer* |
| j | 821 | C42H62O16 | 821→803,759,645,583,351 | — | Glycyrrhizin isomer* |
| k | 777 | C41H62O14 | 777→715,627,537,469 | — | Araboglycyrrhizin / apioglycyrrhizin |
| l | 807 | C42H64O15 | 807→789,745,631,351 | — | Licorice-saponin B2 |
| m | 269 | C16H14O4 | 269→237,175,149 | 237→209 | Echinatin |
| n | 371 | C21H24O6 | 371→303,261 | 303→285 | Licoriphenone |
| o | 369 | C21H22O6 | 369→229,139 | 229→174 | Methylated uralenin* |
| p | 355 | C20H20O6 | 355→327,286,245,230,109 | 245→230 | Licofuranone* |
| q | 355 | C20H20O6 | 355→229,125 | 229→174 | Uralenin |
| r | 437 | C25H26O7 | 437→379,365,301 | — | Kanzonol T |
| s | 351 | C20H16O6 | 351→307,283,265 | 283→257,239,227,175 | Licoisoflavone B isomer* |
| t | 357 | C20H22O6 | 357→247,109 | 247→232,219,189,177 | Glicophenone* |
| u | 353 | C20H18O6 | 353→228,227,125 | — | Dehydrogenated uralenin* |

\* 首次在 G. uralensis 发现。粗体 = 基峰。分子式来自 SI Table 1S（IT-TOF HRMS，<3 ppm）。

**7 个代表性标准品**（Table 2 加粗项，系统性规律来源）：14 isoangustone A（421）、
17 semilicoisoflavone B（351）、55 licoisoflavone B（351）、30 glycycoumarin（367）、
13 glycyrol（365）、35 isoliquiritigenin（255）、48 liquiritigenin（255）——
各自 MS2/MS3 见对应规则文件的实测锚点。

- **判定用法**：未知峰 [M-H]⁻ 与表内匹配（±整数/HRMS 内）→ 直接引用对应
  碎裂模式与鉴定候选；表内为甘草实测，其他来源植物需谨慎外推
- **来源**：Table 2（p43）+ SI Table 1S

## 已知限制

- 21 个未知物为"初步表征"（tentative），其中 8 个（b/c/e/f/o/p/r/u）首次报道；
  部分鉴定依赖文献比对（如 f 仅靠 C 环裂解 233）
- 表中 MS2/MS3 为离子阱名义质量；分子式以 Table 1S HRMS 为准
- 甘草其他酚类亚类（如紫檀素 51 等 56 标准品中未在 Table 2 的）规则未覆盖
