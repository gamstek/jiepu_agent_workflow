# Polymethoxychalcone RDA 规则（多甲氧基查尔酮逆狄尔斯-阿尔德裂解）

**来源**：§3.1.3（p7-8）、Table 2 标准品 2/15/17/18（p4-5）、Figure 3
**数据**：4 个 polymethoxychalcone 标准品 CID-MS/MS（HRAM <5 ppm）

## 规则 CR-1：X/Y 键 RDA——xB+ 基峰 221、yA+ 211

- **内容**：chalcone（开环 C 链）RDA 裂解于两处 C-C 键：**X 键**（靠近 B 环侧）出基峰
  **xB+ m/z 221.0812（C12H13O4+）**；**Y 键**（靠近羰基侧）出次要峰
  **yA+ m/z 211.0608（C10H11O5+）**（Table 2 表注 d 命名）
- **实测锚点**（标准品 2，[M+H]+ 405.1543 C21H25O8+）：
  - 基峰 221.0812（100%）= xB+（C12H13O4+，理论 221.0808）
  - 次要 211.0608（37.9%）= yA+（C10H11O5+，理论 211.0601）
  - 另见 [M+H-18]+ 387.1447（H2O，32.1%）、206.0578（-15，CH3·，42.3%）、
    191.0344（-30，2CH3·，39.2%）
  - 标准品 17/18 同型（基峰 221.0815/221.0814）；标准品 15 基峰 181.0500 = yA+
    （C9H9O4+，取代位置效应，yA+ 成基峰——同 flavanone 的 221/181 互换现象）
- **判定用法**：基峰 221.0808 或 211.0601/181.0495（±5 ppm）→ chalcone 或 flavanone
  候选；221 + 211 同现 → chalcone 型 RDA（flavanone 不产 yA+ 211）
- **来源**：p7-8（§3.1.3）、Table 2（p4-5，表注 d）

## 规则 CR-2：丢失系列

- **内容**：[M+H]+ 的 DPI 丢失：**15 (CH3·)、16 (CH4)、18 (H2O)、28 (CO)、
  30 (2CH3·)、31 (OCH3·)**
- **判定用法**：chalcone 丢失清单比 flavone（FD-2 的 12 种）窄——无 43/44/46/48/59/61
  组合丢失；但该特征不足以单独判类，需结合 RDA 碎片
- **来源**：p7（§3.1.3 末段）

## 规则 CR-3：6'-OH chalcone ↔ flavanone 分子内平衡（不可分反例）

- **内容**：6'-hydroxychalcone 可环化为 flavanone，两者分子离子间存在**分子内平衡**，
  MS/MS 碎裂路径高度相似（chalcone 的 X 键 RDA 碎片 221 与 flavanone 的 1,4-RDA
  碎片 221 同质量）——论文明确：易区分 chalcone 与 flavone，**难区分 chalcone 与
  flavanone**
- **判定用法**：谱图只能给出 "flavanone **or** chalcone" 双候选时，**输出二选一并存**，
  不得硬判；除非有 UV 谱（两者 UV 不同）或高纯度标准品对照
- **来源**：p7-8（§3.1.3 + §3.3，原文 "easy to tell polymethoxychalcones from
  polymethoxyflavones, but difficult to distinguish polymethoxychalcones from
  polymethoxyflavanones"）

## 规则 CR-4：三类区分总览（判定矩阵）

| 特征 | flavone | flavanone | chalcone |
|------|---------|-----------|----------|
| 主导路径 | 甲基丢失（-15/-30/-45） | 1,4-RDA 基峰 | X 键 RDA 基峰 |
| 基峰 m/z | [M+H-15]/[M+H-30]/[M+H-45] | 221（1,4B+）；或 211/181 | 221（xB+）；或 181 |
| 专属碎片 | 无 RDA 碎片 | 1,3A+ 181（次要） | yA+ 211（X 键为主时） |
| 丢失系列 | 12 种（FD-2） | 15/28/30/31（自 221 继续） | 15/16/18/28/30/31 |
| 判类能力 | ✓ 明确 | 与 chalcone 不可分（CR-3） | 与 flavanone 不可分（CR-3） |

- **判定用法**：先分 flavone vs flavanone/chalcone（RDA 碎片有无 + 基峰型），
  再在 flavanone/chalcone 间输出并集
- **来源**：p6-8（§3.1.1-3.3 归纳）；矩阵为 [derived] 判定层，行内数值全部原文

## 已知限制

- 4 个 chalcone 标准品中 3 个（2/17/18）为 6 取代、1 个（15）为 4 取代；
  低取代 chalcone 的 yA+/xB+ 分配外推需谨慎
- 负离子模式 chalcone 规则未覆盖（论文仅正离子）
