# Cannflavin / 酚酸类打分碎片表（Table S11–S13）

来源：Cerrato et al., Talanta 209 (2020) 120573 补充材料 Table S11（cannflavin）/
S12（hydroxybenzoic acid）/ S13（hydroxycinnamic acid）。
数值 = Compound Discoverer 3.0 类打分碎片（精确质量 + 相对强度 %）。

## Table S11. Cannflavin 类（异戊烯基黄酮，2 化合物）

| 碎片通道 | Cannflavin B | Cannflavin A |
|----------|---|---|
| [M+H]+ | 369.1338 | 437.1958 |
| [M-Prenyl+H]+ | 313.0711 | 313.0711 |
| [M-Prenyl-CH3+H]+ | 298.0476 | 298.0476 |
| [M-Prenyl-CH3-CO+H]+ | 270.0525 | 270.0525 |

**异戊烯基（Prenyl, C₅H₈, 68 u）丢失是 cannflavin 类判别核心**：
- **[M−Prenyl+H]⁺ = 313.0711**（两种 cannflavin 相同——去异戊烯基后同母核）
- 级联链：313.0711 → 298.0476（−CH₃ 15.0235）→ 270.0525（−CO 28.0101）
  ——**异戊烯基黄酮诊断链：−Prenyl (68 u) → −CH₃ → −CO**
- 验算：cannflavin B C₂₁H₂₀O₆（368.1260）[M+H]⁺ = 369.1338 ✓；
  cannflavin A C₂₆H₂₈O₆（436.1886）[M+H]⁺ = 437.1958 ✓

## Table S12. Hydroxybenzoic acid 类（3 化合物）

| 碎片通道 | Hydroxybenzoic acid | Dihydroxybenzoic acid | Gallic Acid |
|----------|---|---|---|
| [M-H]- | 137.0244 | 153.0193 (39) | 169.0136 |
| [M-H2O-H]- | - | - | 149.9958 |
| [M-CO2-H]- | 93.0344 | 109.0295 (100) | 125.0245 |
| [M-CO2-CO-H]- | - | 81.0346 (5) | - |

## Table S13. Hydroxycinnamic acid 类（6 化合物）

| 碎片通道 | Cinnamic Acid | p-Coumaric Acid | Caffeic Acid |
|----------|---|---|---|
| [M-H]- | 147.0451 | 163.0401 (22) | 179.0350 (18) |
| [M-CH3-H]- | - | - | - |
| [M-CO2-H]- | 103.0553 | 119.0502 (100) | 135.0452 (100) |
| [M-CH3-CO-H]- | - | - | - |
| [M-CO2-CO-H]- | - | 91.0550 (6) | 107.0502 (4) |
| 碎片通道 | Ferulic Acid | Hydroxyferulic acid | Sinapinic Acid |
|----------|---|---|---|
| [M-H]- | 193.0506 (18) | 209.0455 | 223.0611 |
| [M-CH3-H]- | 178.0272 (45) | 194.0221 | 208.0378 |
| [M-CO2-H]- | 149.0608 (15) | 165.0557 | 179.0714 |
| [M-CH3-CO-H]- | 134.0374 (100) | 150.0323 | 164.0480 |
| [M-CH3-CO2-CO-H]- | 106.0424 (5) | 122.0373 | 136.0530 |

## 判别要点（酚酸）

1. **−CO₂ (44 u) 是酚酸共性最强通道**：[M−CO₂−H]⁻ 基峰级
   （DHBA 109.0295 (100)、coumaric 119.0502 (100)、caffeic 135.0452 (100)、
   ferulic [M−CH₃−CO−H]⁻ 134.0374 (100)）——COOH 直接脱羧
2. **HBA vs HCA 判别**：HCA 有 [M−CO₂−CO−H]⁻（−CO 来自侧链烯醇）且骨架
   m/z 高 28/30 u 系列（147/163/179 vs 137/153/169）；HBA 无此通道
3. **甲氧基肉桂酸（ferulic/sinapic）**：[M−CH₃−H]⁻ 专属
   （178.0272 (45)/208.0378）+ [M−CH₃−CO−H]⁻ 基峰链
4. **gallic acid**：[M−H]⁻ 169.0136 + [M−H₂O−H]⁻ 149.9958（三羟基脱水）——
   鞣花单宁结构单元（见 database-workflow.md）
