# MSMS-category 分类体系（MC 组）—— 类别决定碎片语法

> 来源：主文 §"Development of MSMS-category"（101 标准品建 16 类）+
> SI 表 S3（124 个 MSMS-category 全表，xls）。
> 意义：同一骨架的传统类名（如"黄酮"）不足以预测碎片——A/B 环取代基组合、
> 异构位置都会改碎裂行为。MSMS-category 把**碎裂行为相同**的结构归一类，
> 是 S6 预测规则的索引键。

## MC-1 分类维度（表 S3 结构规则）

MSMS-category 由 5 个结构维度复合而成（xls 表头列）：
- C3 链类型：Cy(5 元)/Cy(6 元)/Ch(查尔酮开链)
- B 环结合位点：Cb(Benzyl 苄基型)/Cc(Phenyl 苯基型)
- C3 链双键位置/数量（含 2,3-脱氢等）
- A 环取代（如 C-苷、C-prenyl）
- 2'-OH 等 B 环特异性取代

124 个类别全表在 方法/FlavonoidSearch-SI/FlavonoidSearch-SI-TableS3_msms_category_rule.xls；
其中 **14 类在表 S6 有预测规则**（67 行），另 2 类（Aurone、4-Phenylcoumarin）
只有 IHD 归属无预测行。

## MC-2 16 个主类的 S6 覆盖与 IHD（见 ihd-heuristics.md IH-2 表）

| 类别 | IHD | S6 预测行 |
|------|-----|-----------|
| Coumestan | 11.5 | OH / OH,OMe / OMe 等组合 |
| Flavone / Flavonol / Anthocyanidin / Isoflavone | 10.5 | 有 |
| Chalcone / 2'-OH Chalcone / Flavanone / Dihydroflavonol / Isoflavanone / Pterocarpan | 9.5 | 有 |
| Flavan-3-ol / Isoflavan / Dihydrochalcone | 8.5 | 有 |
| Aurone / 4-Phenylcoumarin | 10.5 | **无**（IHD 定位后须对照标准品谱而非 S6） |

## MC-3 2'-OH 查尔酮跨类陷阱（本 skill 最重要的一条分类经验）

**2'-OH 查尔酮的碎裂行为与黄烷酮相同**（其 2'-OH 与 C3 链发生分子内亲核加成，
生成与异构黄烷酮一致的中间体后再裂解）。S6 验证（OH 行）：

- Chalcone：C 环裂解只见 A:C7H5O-A(105.033) ++，碎片少
- 2'-OH Chalcone：A:C9H7O(131.049) / A:C7H5O(105.033) / B:C9H7O(131.049) ++，
  与 Flavanone 的 C 环碎片集高度重叠
- **实务**：查到"查尔酮结构但黄烷酮碎片"不要判定矛盾——先查 2'-OH 取代；
  反过来黄烷酮候选在 MS3 中出现 131.049 系碎片，也提示可能实为 2'-OH 查尔酮，
  须用标准品/保留行为裁决（论文 ref 14 同此结论）

## MC-4 强度矩阵与类别行为（表 S4，详见 ihd-heuristics.md IH-4）

- 8.5 档三类（Flavan-3-ol/Isoflavan/Dihydrochalcone）：C 环裂解 ++、小丢失 −
- 11.5 Coumestan：只出小丢失（CO/CO2/C2O2/C2O3），无 C 环裂解——S6 表把它
  的 C 环裂解列为 −，别指望 1,3A+ 离子
- Flavone 类：OH 行无 ++ 碎片（全弱 +）——flavone 本身难碎裂，注释依赖
  MSMS-aglycone 的取代基丢失与小丢失，必要时用标准品比对补证据

## 使用流程

1. IHD 定档（IH-2）→ 得到候选类别集
2. 逐候选类别查 S6（fragment-prediction.md FP-1 四步）算期望碎片
3. 实测谱与各候选期望做 Jaccard（scoring.md SC-1）→ 得分最高者注释
4. 陷阱自查：候选含查尔酮 → 核对 2'-OH（MC-3）；候选含 Coumestan → 核对
   是否只见小丢失（MC-4）
