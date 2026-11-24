# 各亚类关键碎片离子 m/z 表与判定流程

**来源**：Table 3（p11）、Table 2（p10-11）、§3.1.1（p8-11）
**模式**：正离子 [M+H]+（花青素为 [M]+）
**⚠ 本表 m/z 为名义质量；精确质量核对走 flavonoid-msms / calc_* 工具**

## 规则 SD-1：Table 3 各亚类代表性碎片离子（正离子）

| 亚类 | 代表化合物 | PI m/z | 1,3A+ | 0,2A+ | 0,3A+ | 0,2B+ | 0,4B+ | 1,2B+ | 1,3B+ | 1,4B+ | B 环裂解 |
|------|-----------|--------|-------|-------|-------|-------|-------|-------|-------|-------|---------|
| Flavanols | catechin | 291 | 139 | — | — | — | — | 123 | — | 165 | — |
| Flavanonols | taxifolin | 305 | 153 | 165 | — | — | — | — | — | 179 | 195 |
| Flavanones | eriodictyol | 289 | 153 | — | — | — | 163 | — | — | 163 | 179 |
| Flavones | luteolin | 287 | 153 | — | — | 137 | — | — | 135 | — | — |
| Flavonols | kaempferol | 287 | 153 | 165 | — | 121 | — | — | 133 | — | — |
| Anthocyanidins | cyanidin | 287 | — | 149 | 121 | 137 | — | — | — | — | — |

> 注意：1,2B+ 各亚类均无观测值；m/z 165 在 catechin（1,4B+）与 taxifolin（0,2A+）
> 中同值不同构。来源：Table 3（p11）。

## 规则 SD-2：m/z → 亚类判定流程

1. **先查 153**（1,3A+，A 环通用）：
   - 出 153 → flavone/flavonol/flavanone/flavanonol/isoflavonoid 候选（A 环有二取代）
   - 不出 153 而是 139（catechin 型 1,3A+）→ flavanol 候选
   - 完全无 1,3A+ 系离子 → 优先考虑 anthocyanidin（[M]+ 前体，见 AC 规则）
2. **再看亚类专属离子**（互斥判定）：
   - 0,2A+（165）→ flavanonol 或 flavonol（C3-OH+C4 酮）
   - 0,4B+（147）→ flavanone
   - 0,3A+（121）→ anthocyanidin
   - 0,2B+/1,3B+（137/133、121/135）→ flavone/flavonol（C2=C3 双键）
   - 1,4B+ 且亚类为 flavanol → catechin 型（165）；为 flavanone → eriodictyol 型（163）
3. **同 m/z 二义性裁决**（关键陷阱）：
   - m/z 165：0,2A+（quercetin/taxifolin）vs 1,4B+（catechin）——用是否出 0,2B+/1,3B+
     等双键依赖离子区分（flavonol 出、flavanol 不出）
   - m/z 121：0,2B+（kaempferol，flavonol）vs 0,3A+（cyanidin，anthocyanidin）——
     用前体离子类型区分（[M+H]+ vs [M]+）
4. **收尾**：Isoflavonoid 看 CO/2×CO 中性丢失与 [1,3A-4]+/[1,3A-30]+ 修饰峰（见 NI-5）

## 规则 SD-3：中性丢失强度参考（辅助亚类判定）

- flavanonols、flavones、flavonols、isoflavones：中性丢失峰强度好
- flavanonols/flavonols：H2O 与 CO 丢失峰均强
- flavones：**CO 丢失峰强度 > H2O 丢失峰强度**（可作 flavone vs flavonol 辅助判据）
- isoflavonoids：CO（甚至 2×CO）丢失是其突出特征，黄酮本体不明显
- **来源**：p10-11

## 判定纪律

- 单峰不裁决：用"1,3A+ 必现 + 亚类专属离子"组合判定，避免同 m/z 陷阱
- 名义质量初筛后，关键离子必须过 `calc_exact_mass`/`calc_ppm` 精确质量核对
- 与 flavonoid-msms 交叉：luteolin 153 ↔ 其 DI-1（C7H5O4+，0.7-2.6 ppm）同源，
  精确质量以 flavonoid-msms 的表为准
