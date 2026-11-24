# 表 S6 碎片预测（FP 组）—— 期望碎片从查表来，不许拍脑袋

> 来源：SI 表 S6（预测规则 94×86 表）+ 同表 Readme sheet（5 步流程 +
> 全部脚注 a-s）。S6 共 67 行规则：14 个 MSMS-category × A/B 环取代基组合
> （OH / OH,OMe / OMe / OH,Prenyl / OH,OMe,Prenyl / OH,Pyran / OH,OMe,Pyran 等）。

## FP-1 S6 五步流程（Readme 原文流程，逐字执行）

**Step 1** 由结构定 MSMS-category（表 S3），查清 MSMS-aglycone 上 A/B 环取代基；
Flavan-3-ol 额外查 3-C 位酯化有机酸种类。
**Step 2** 取对应"Substituents on A-/B-ring"行；A/B 环都无取代基 → 用本类别
'OH' 行（该行代表骨架母核）。注意行键是组合（如 `OH, OMe`），可执行件里
Isoflavanone/Pterocarpan/Isoflavan/Flavan-3-ol/Dihydrochalcone 传 `"OH / OH, OMe"`。
**Step 3** 该行标 + 或 ++ 的碎片 = 该黄酮期望观测到的碎片（− 表示不期望）。
**Step 4** 按碎片类型算带正电荷碎片公式：
- **4-1 中性丢失**：从带正电荷原结构公式中**减去**表中丢失公式
  （CH3• 等自由基丢失同样适用）
- **4-2 C 环裂解**：先算"原结构公式 − 该类无取代基结构公式"的差（A 环差、
  B 环差分别算，按表 S4 定义的骨架）；再把该差**加到**表中对应环（A 或 B）
  的碎片公式上
**Step 5** 按加和精确质量算出各带正电荷碎片的质量值。

**rhamnocitrin 完整算例（Readme 自带）**：C16H12O6 → Flavonol / 'OH, OMe' 行
- 中性丢失：CH3• 15.0235、CHO• 29.0027、CH4O 32.0262、C2H3O• 43.0184、
  CH2O2 46.0055、C2O2 55.9898、C2H4O2 60.0211、C2H2O3 74.0004、C3H4O3 88.0160
  （CH5O•、C2H5O2• 被脚注 k 省略）
- A 环差 = CH2O2（+46.0055），B 环差 = O（+15.9949）：
  C7H7O-A 107.049 → C8H9O3+ 153.055；C7H5O2-A 121.028 → C8H7O4+ 167.034；
  C8H5O2-A 133.028 → C9H7O4+ 179.034；C7H5O-B 105.033 → C7H5O2+ 121.028；
  C6H5-B 77.039 → C6H5O+ 93.033

## FP-2 三类碎片表（全部精确质量，与可执行件嵌入值一致）

### 中性丢失 56 项（表 S6 第 4 行公式 × 第 5 行质量，已程序化提取）

| 丢失 | m/z | 丢失 | m/z | 丢失 | m/z |
|------|-----|------|-----|------|-----|
| CH3• | 15.0235 | C2H4O | 44.0262 | C2H5O2• | 61.0290 |
| CH4 | 16.0313 | CH2O2 | 46.0055 | CH4O3 | 64.0160 |
| H2O | 18.0106 | H6O3 | 54.0317 | CH6O3 g | 66.0317 |
| CO | 27.9949 | C2O2 | 55.9898 | C5H8 f | 68.0626 |
| CHO• | 29.0027 | C4H8 f | 56.0626 | C5H9• f | 69.0704 |
| CH2O | 30.0106 | C2H3O2• | 59.0133 | C3H2O2 | 70.0055 |
| C2H6 | 30.0469 | C2H4O2 | 60.0211 | C5H10 f | 70.0782 |
| CH3O• | 31.0184 | | | | |
| CH4O | 32.0262 | C2O3 | 71.9847 | C4H6O3 | 102.0317 |
| CH5O• | 33.0340 | C2H2O3 | 74.0004 | C7H4O h | 104.0262 |
| H4O2 | 36.0211 | C3H6O2 | 74.0368 | C4H4O4 | 116.0110 |
| C2H2O | 42.0106 | C3O3 | 83.9847 | C7H4O2 h | 120.0211 |
| C3H6 e | 42.0470 | C4H4O2 | 84.0211 | C4H8O4 g | 120.0423 |
| C2H3O• | 43.0184 | C3H4O3 | 88.0160 | C7H6O2 i | 122.0368 |
| CO2 | 43.9898 | C3H5O3• | 89.0239 | C7H6O3 i | 138.0317 |
| | | C2H2O4 | 89.9953 | C8H6O3 h | 150.0317 |
| C2H8O4 g | 96.0423 | C7H4O4 h | 152.0110 | C8H6O4 h | 166.0266 |
| C4H2O3 | 98.0004 | C8H8O4 i | 168.0423 | C7H6O5 i | 170.0215 |
| C5H6O2 | 98.0368 | C9H8O4 h | 180.0423 | C8H8O5 i | 184.0372 |
| C3H2O4 | 101.9953 | C9H10O5 i | 198.0528 | | |

（完整 56 项与程序化提取核对以 `references/flavonoid_ms3.py` 的 LOSSES56 为准）

### A 环 C 环裂解碎片 10 个公式（表中为无取代基骨架值，脚注 d）

C7H7O-A 107.049、C8H9O-A 121.065、C9H7O2-A 147.044、C9H7O3-A 163.039、
C8H7O-A 119.049、C7H5O2-A 121.028、C9H7O-A 131.049、C6H7-A 79.054、
C7H5O-A 105.033、C8H5O2-A 133.028

### B 环 C 环裂解碎片 13 个公式

C9H9-B 117.070、C7H7O-B 107.049、C8H9-B 105.070、C7H7-B 91.054、
C6H7-B 79.054、C9H7O-B 131.049、C8H7O-B 119.049、C9H9O-B 133.065、
C8H7-B 103.054、C7H5O-B 105.033、C8H5O-B 117.033、C9H5O-B 129.033、
C6H5-B 77.039

## FP-3 条件脚注（表 S6 脚注 b-s，命中条件不满足时该碎片不期望）

| 脚注 | 语义 |
|------|------|
| c | 中性丢失项给出公式与精确质量 |
| d | '[公式]-[环名]'：碎片离子及其来源环；**公式按 A/B 环无取代基骨架计算**（表 S4 定义）；+ 与 • 省略；数字 = 带正电荷碎片精确质量 |
| e | 丢失源自 prenyl 或 6,6-dimethylpyrano 基团解离 |
| f | 丢失源自 prenyl 基团解离 |
| g | 丢失源自 C-Glucosyl 基团解离 |
| h | 丢失 = 羧酸盐以 [(有机酸)−H2O] 形式丢失 |
| i | 丢失 = 羧酸盐以 [(有机酸)] 形式丢失 |
| j | MSMS-aglycone 含 ≥3 个 OMe 才期望 |
| k / m / n | 含 ≥2 个 OMe 才期望 |
| l | B 环 4'-OH 存在才期望 |
| o | 恰 1 个 OMe 才期望 |
| p | ≥2 个 6,6-dimethylpyrano 基团 → 该碎片强度 + |
| q | ≥2 个 prenyl 基团 → 该碎片强度 + |
| r | MSMS-aglycone 含 6'-H 才期望 |
| s | 含 5-H 才期望 |

**FP-2 例外**：带 q/p 标记的 A/B 环碎片（prenyl/pyrano 取代基存在时）质量须在
骨架值上再加取代基增量（见 o-substituents.md OS-1 增量表），这正是欧芹
735.2127 一类峰的来源（C10H16O5 增量 216.0998 挂在 C 环裂解碎片上）。

## FP-4 + 与 ++ 的语义（强度标记）

- **++ = essential fragment**：论文 101 标准品测量中**每次必现**的碎片，
  用于候选排序时优先权最高（本文 scoring 排序的核心依据）
- **+ = 弱碎片**：常见但不保证出现，只作佐证
- **− = 不期望**：出现即质疑当前类别/取代基假设
- 同一行的 +/++ 标记已编码进可执行件 S6_LOOKUP，`predict` 输出按 ++ 优先展示

## 已知类别画像（predict OH 行实测，S6 嵌入值）

| 类别 | ++ 碎片（OH 行） |
|------|------------------|
| Coumestan | CO、CO2、C2O2、C2O3（纯小丢失，无 C 环裂解） |
| Anthocyanidin | CO、C4H2O3 |
| Isoflavone | CO、C2O2、C2H2O3、C7H5O2-A、C9H5O-B |
| Flavonol | H2O、CHO•、CH2O2、C2O2、C7H5O2-A(121.029)、C8H5O2-A(133.028) |
| Flavone | （无 ++，全部 +）——难碎裂类，注释靠取代基丢失 |
| Chalcone | C7H5O-A(105.033) |
| 2'-OH Chalcone | CH3•、H2O、C2H2O、CH2O2、C9H7O-A(131.049)、C7H5O-A、C9H7O-B |
| Flavanone | CH3•、H2O、C2H2O、CH2O2、C9H7O2-A(147.044)、C7H5O2-A、C9H7O-B |
| Dihydroflavonol | H2O、CH2O2、C9H7O3-A(163.039)、C7H5O2-A |
| Isoflavanone | H2O、CO、C9H7O2-A、C8H7O-A(119.049)、C7H7O-B(107.049)、C7H7-B(91.054) |
| Pterocarpan | CO、C7H7O-A、C9H7O-A、C7H7O-B、C9H7O-B |
| Isoflavan | C7H7O-A、C9H9-B(117.070)、C7H7-B |
| Flavan-3-ol | H2O、C7H7O-A、C8H7O-A、C7H7-B、C9H9O-B(133.065) |
| Dihydrochalcone | C6H7-A(79.054)、C7H7-B、C9H9O-B |

（Isoflavanone/Pterocarpan/Isoflavan/Flavan-3-ol/Dihydrochalcone 为 'OH / OH, OMe'
行；Aurone、4-Phenylcoumarin 无 S6 预测行，只能对照标准品谱）
