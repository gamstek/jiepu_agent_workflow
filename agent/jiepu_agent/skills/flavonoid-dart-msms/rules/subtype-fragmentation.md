# 黄酮苷元 7 亚型 DART-MS2 碎裂规则

DART 电离后 [M+H]+ 做 CID 碎裂。碎裂类型：**RDA 反应**（C 环裂解）、**A 环交叉环裂解**、**B 环丢失**、**中性丢失**（H₂O/CO/CHO）、**甲氧基 CH₃· 消除**。各亚型的离子组合不同——这是亚型判定的第一层依据。

## 1. 7 亚型 RDA/交叉环/B 环丢失特征总表（Figure 1-2 归纳）

| 亚型 | RDA 离子（1,xA+/1,xB+） | A 环交叉环 | B 环丢失 | 专属特征 |
|------|--------------------------|------------|----------|----------|
| **flavone**（chrysin/apigenin/luteolin） | 1,3A+、1,3B+、0,4B+ | C₂H₂O、C₄H₄O₂、**C₃O₂** | 无 | **C₃O₂ 交叉环仅 flavone**（需 A 环 5,7-OH）；C₂H₂O/C₄H₄O₂ 均有 |
| **flavonol**（quercetin/kaempferol/morin/myricetin/galangin/fisetin） | RDA 产物最丰富：1,3A+、0,4A+、0,3A+、0,2A+、0,2B+ 共 5 种 | C₂H₂O、C₄H₄O₂ | 无 | **CHO 碎裂仅 flavonol** |
| **isoflavone**（daidzein/genistein/biochanin A/calycosin） | 1,3A+、1,3B+、0,4B+（与 flavone 相同！） | C₂H₂O、C₄H₄O₂ | 无 | 与 flavone 同 RDA 组合——**用交叉环类型和其他特征区分** |
| **dihydroflavone**（liquiritigenin/pinocembrin/naringenin） | 1,3A+、0,2A+、0,2B+、0,4B+ | C₂H₂O、C₄H₄O₂ | **有** | B 环丢失清晰可见（C 环饱和） |
| **flavane**（catechin/GC/EGC） | 1,2A+、1,3A+、0,3A+、1,2B+、0,4B+（5 种） | C₂H₂O（+C₄H₄O₂ 视 B 环） | 无 | **无 CO 丢失**（结构无 CO 基团） |
| **chalcone**（isoliquiritigenin/butein） | 1,3A+、1,4B+ | C₂H₂O | **有** | C 环开环 |
| **dihydrochalcone**（phloretin） | 仅 1,2B+、1,4B+ | **无**（A 环交叉环完全未观察到） | 有 | 开环 + C 环饱和；样本少（1 个），特征待更多验证 |

## 2. 取代基效应对碎裂的调控

### 2.1 B 环 OH 数 → RDA 的 B+ 离子类型（flavonol 类）
| B 环 OH 数 | 例 | B+ 离子 |
|-----------|-----|---------|
| 1（4′-OH） | kaempferol/galangin | 基础型（0,2B+） |
| 2（3′,4′-diOH） | quercetin、morin | 额外产生 **1,2B+、0,4B+** |
| 3（3′,4′,5′-triOH） | myricetin | 额外产生 **0,3B+、0,4B+** |

### 2.2 A 环 OH 数与位置
- **C6-OH（baicalein）**：C6 额外 OH 产生立体位阻 → flavone 型碎裂受限——baicalein 只产生 1,3A+/1,3B+ 和 C₂H₂O 交叉环（无 C₄H₄O₂/C₃O₂）
- **C5,7-OH 是 C₃O₂ 交叉环的前提**（flavone 型）

### 2.3 B 环 OH 数 → 交叉环（flavane 类）
- catechin（B 环 3′,4′-diOH）：C₂H₂O 与 C₄H₄O₂ 两种交叉环都有
- GC/EGC（B 环 3′,4′,5′-triOH）：**只有 C₂H₂O**

### 2.4 甲氧基效应（wogonin/diosmetin/hesperetin/biochanin A/calycosin/4-methoxychalcone）
- **CH₃· 消除显著**（丢失 15，产生 [M−CH₃]+，常为基峰）
- **RDA 抑制**：完全抑制——wogonin、diosmetin（flavone 型）**无任何 RDA 产物**；部分抑制——hesperetin 无 0,2A+/0,2B+、biochanin A/calycosin（isoflavone 型）无 0,4B+
- **交叉环受影响**：wogonin/diosmetin 完全抑制、biochanin A/calycosin 部分抑制
- 4-methoxychalcone 的 RDA 变为 0,3A+/0,4B+（与无甲氧基 chalcone 的 1,3A+/1,4B+ 不同）
- **推论**：甲氧基黄酮的 MS2 信息量不足 → 必须走 MS3（[M−CH₃]+ 选作母离子，见 workflow-flavofinder.md）

## 3. 亚型判定表（Figure 2 判定树核心）

```
① 无 CO 丢失 → flavane（结构无 CO）
② 有 B 环丢失 → dihydroflavone 或 chalcone（C 环饱和/开环）；再区分：
     有 C₄H₄O₂ 交叉环 → dihydroflavone；只有 C₂H₂O → chalcone
③ 有 C₃O₂ 交叉环（且 5,7-OH）→ flavone
④ 有 CHO 碎裂 → flavonol
⑤ 有 1,4B+ → chalcone 系（开环）；有 1,2A+/0,3A+ → flavane
⑥ flavone vs isoflavone：RDA 组合相同（1,3A+/1,3B+/0,4B+）——
   靠 C₃O₂ 有无（flavone 有）与 C₂H₂O/C₄H₄O₂ 组合区分
⑦ 甲氧基化合物：MS2 先确认 CH₃· 消除（Δ15.02），再走 MS3
```

## 4. 通用中性丢失

- H₂O（18）与 CO（28）丢失**所有亚型都有**（flavane 无 CO——结构无 CO 基团）
- 未标注在结构图中的通用碎裂：H₂O、CO、CHO（CHO 仅 flavonol）

## 5. 与既有负离子规则的换算警告

- 本库全部为**正离子 [M+H]+ 的 1,3A+ 前缀式命名**（与 msms-decode RC-1 一致）
- flavonoid-cring-cleavage 的 Aij−/Bij− **后缀式命名是负离子专属**（[M−H]−）——两者数值不可混用（正离子 RDA 离子带质子，m/z = 碎片质量 + H）
- 例：黄酮 1,3A+ 与负离子 A1,3− 是不同离子（前者含 H+），查表时注意通道
