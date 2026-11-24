# Polymethoxyflavanone RDA 规则（多甲氧基二氢黄酮逆狄尔斯-阿尔德裂解）

**来源**：§3.1.2（p6）、Table 2 标准品 1/5（p4）、Figure 3
**数据**：2 个 polymethoxyflavanone 标准品 CID-MS/MS（HRAM <5 ppm）

## 规则 FR-1：核心判据——RDA 先于中性丢失

- **内容**：polymethoxyflavanone 的 [M+H]+ **先发生 RDA 裂解、后发生 CH3·/H2O/CO 中性
  丢失**——这与普通 flavanone（以及 polymethoxyflavone）先丢失取代基的行为
  **截然不同**，论文称其为快速区分 polymethoxyflavanone 与一般 flavone 的
  "shortcut"（捷径）
- **判定用法**：谱中 RDA 碎片（221/181 系）与甲基丢失系列并存时，看**谁先**：
  MS2 基峰为 RDA 碎片 → RDA 优先 → flavanone/chalcone；基峰为 -15/-30 系 →
  丢失优先 → flavone
- **来源**：p6（§3.1.2 末段，原文 "strikingly different from general flavanones"、
  "a shortcut to rapidly distinguish polymethoxyflavanones from general flavones"）

## 规则 FR-2：RDA 产物归属——1,4 位基峰 221、1,3 位 181

- **内容**：C 环 **1,4 位 RDA** 为主路径，产物为基峰 **m/z 221.0813（C12H13O4+，
  1,4B+）**；**1,3 位 RDA** 为次要路径，产物 **m/z 181.0501（C9H9O4+，1,3A+）**
- **实测锚点**（标准品 5，[M+H]+ 375.1442 C20H23O7+）：
  - 基峰 221.0813（100%）= 1,4B+（C12H13O4+，理论 221.0808，1.7 ppm）
  - 次要 181.0501（16.9%）= 1,3A+（C9H9O4+，理论 181.0495）
  - 另见 [M+H-18]+ 357.1343（H2O，8.1%）
  - 标准品 1 同型：基峰 211.0609（C10H11O5+，1,3A+，理论 211.0601）→ 其 1,4-RDA
    碎片与 1,3-RDA 对调为主（取代位置效应，两例均以 RDA 为基峰）
- **命名**：1,3A+/1,4B+ 为黄酮环裂解命名（与 flavonoid-glycoside-msms RC-1/RC-4 同一
  体系——区别在 PMF 的 RDA 碎片**携带甲氧基**且为基峰主导）
- **判定用法**：基峰 221.0808（±5 ppm）或 181.0495 → flavanone 型 RDA 候选；
  与 chalcone 的 xB+/yA+ 共享 221（见 CR-1 区分）
- **来源**：p6（§3.1.2）、Table 2（p4，标准品 1/5，表注 c）

## 规则 FR-3：基峰次级丢失系列

- **内容**：RDA 基峰（221）继续丢失 **15 (CH3·)、28 (CO)、30 (2CH3·)、31 (OCH3·)**，
  在 MS2/MS3 形成 flavanone 专属 DPI 系列
- **判定用法**：221 → 206（-15）/ 193（-28）/ 191（-30）/ 190（-31）系列；
  `match_neutral_loss` 精确匹配（15.0229 / 27.9949 / 30.0469 / 31.0184）
- **来源**：p6（§3.1.2 正文）

## 规则 FR-4：快速区分判据（互斥路径）

- **内容**：两条互斥路径——**RDA 优先**（flavanone/chalcone）vs **甲基丢失优先**
  （flavone）。不得用两条路径同时解释同一谱图
- **判定用法**：MS2 基峰：
  - RDA 碎片（221/211/181）→ flavanone 或 chalcone（FR-2 / CR-1 定位）
  - [M+H-15]/[M+H-30] 基峰且无 RDA 碎片 → flavone（FD-1）
  - 两系列同时以可观强度出现 → 检查是否为 6'-OH chalcone 平衡体系（CR-3）
- **来源**：p6-7（§3.1.2/§3.1.3 对比归纳）；路径归属为 [derived] 判定层

## 已知限制

- 仅 2 个 flavanone 标准品（1、5），覆盖有限；Table 3/4 实测 54 个
  flavanone/chalcone 全部按此规律鉴定（有独立验证面）
- 1,4-RDA 与 1,3-RDA 谁为基峰受取代位置影响（标准品 1 vs 5 相反），
  不用于判定取代位置（见 IL-1）
