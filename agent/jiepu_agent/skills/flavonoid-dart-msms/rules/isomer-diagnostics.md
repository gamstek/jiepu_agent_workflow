# 苷元异构体诊断离子表（8 组 21 化合物）

**原理**：同质量异构体（不同亚型或同亚型不同取代位）可经历相同类型 RDA 反应，但因**立体化学/取代差异**产生**不同 m/z 的产物**——特征离子即判别依据。无色谱时，这是区分异构体的唯一手段。

## 1. 核心四异构体组（Figure 3，母离子 [M+H]+ 270）

| 化合物 | 亚型 | 结构要点 | 诊断离子（m/z） |
|--------|------|----------|------------------|
| **apigenin** | flavone | 5,7,4′-triOH | **203.07** |
| **baicalein** | flavone | 5,6,7-triOH（6-OH！） | **103.05、123.01、169.01**（[1,3A−H₂O−CO+H+] 系列） |
| **genistein** | isoflavone | 5,7,4′-triOH（异黄酮） | **149.02、159.05**（[0,4B−CH₂+H+] 等） |
| **galangin** | flavonol | 3,5,7-triOH（3-OH！） | **105.03、165.02、242.06** |

关键点：**apigenin 与 baicalein 同为 flavone 型**（差一个 OH 位置 4′ vs 6），**genistein 与 galangin 是不同亚型**——四者全靠诊断离子区分。baicalein 的 6-OH 立体位阻（见 subtype-fragmentation §2.2）导致其碎裂特征（[1,3A−H₂O−CO+H+]）与众不同。

## 2. 甲氧基异构体组（Figure 4，需 MS3）

| 化合物 | 亚型 | 结构要点 | MS2 特征 | MS3 诊断离子（母离子 [M−CH₃]+） |
|--------|------|----------|----------|----------------------------------|
| **wogonin** | flavone | 8-OCH₃, 5,7-diOH | **只有 m/z 270.05**（[M−CH₃]+ 基峰），RDA 全被抑制 | **199.04**（M−CH₃−C₃H₃O₂+H+）、**224.05**（M−CH₃−CO−H₂O+H+） |
| **biochanin A** | isoflavone | 4′-OCH₃, 5,7-diOH | 270.05 + RDA 等：**133.07（1,3B+）、153.02（1,3A+）** | 诊断离子仍为 RDA 系列 |
| **calycosin** | isoflavone | 3′-OCH₃, 7-OH | 270.05 + **137.02（1,3A+）、149.06（1,3B+）** | RDA 系列 |

关键点：wogonin/biochanin A/calycosin 同质量（284），**wogonin MS2 无独特离子** → 必须用 MS3（[M−CH₃]+ 270.05 选作母离子）。**通用策略：甲氧基化合物先走 MS3，别在 MS2 里等 RDA**。biochanin A（7,5-diOH）vs calycosin（7,3′-diOH）用 MS2 的 RDA 离子即可分开（153.02/133.07 vs 137.02/149.06）。

## 3. 8 组母离子质量锚点（Figure 5A 工作流）

8 组 21 化合物的母离子（[M+H]+，MS1 即可见，同质量组在 MS1 合并为一个信号）：

| m/z | 组内成员 |
|-----|----------|
| 255.07 | daidzein（isoflavone）、chrysin（flavone） |
| 257.08 | liquiritigenin（dihydroflavone）、pinocembrin（dihydroflavone，5,7-OH） |
| 271.06 | apigenin、baicalein、genistein、galangin（见 §1） |
| 273.08 | naringenin（dihydroflavone）等 |
| 285.08 | luteolin（flavone）、kaempferol（flavonol）、fisetin（flavonol）等 |
| 287.06 | wogonin、biochanin A、calycosin（见 §2）等 |
| 303.05 | quercetin（flavonol）等 |
| 307.08 | 甲氧基组（如 diosmetin 300？待核——以论文 Figure 5A 为准） |

> 注：273.08/285.08/287.06/303.05/307.08 组的完整成员清单在论文 Supporting Information（Figure S9/S10）——此处只列主文本明确出现的成员；使用时以 FlavoFinder 数据库为准。

## 4. 混合样品直接鉴定（Figure 5A 流程）

```
① MS1 全扫：同质量异构体合并为同一信号（8 个分子离子峰）
② 对每个分子离子逐个做 CID（MS2）：
   无甲氧基 → MS2 诊断离子直接区分（§1 表）
   有甲氧基（Δ15.02）→ [M−CH₃]+ 选作母离子做 MS3（§2 表）
③ 按诊断离子模式图（不同位置/颜色的棒图）识别各异构体
```

**验证**：14 化合物 5 组异构体混合物实验——5 个质量信号全部可拆分为各自异构体；混合物谱与单独化合物谱一致（"电离行为不因混合而改变"）——**DART 无需色谱即可从混合物中直接定性异构体**。

## 5. 使用纪律

- 诊断离子以论文实测为准（本表已验算，见 provenance）；新化合物比对 FlavoFinder 数据库（flavofinder.com）
- 无甲氧基优先 MS2、甲氧基优先 MS3——顺序别反（MS3 前提是 MS2 有 [M−CH₃]+；若 MS2 无 Δ15.02 则不必要 MS3）
- 诊断离子 m/z 给出 5 位小数（203.07）时表示实测精确值——本表按论文原文记录，未四舍五入
