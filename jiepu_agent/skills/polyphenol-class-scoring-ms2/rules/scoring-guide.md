# 类打分使用指南（scoring 视角的判别流程）

把 Table S4–S13 的碎片+强度权重变成**给定未知谱 → 判类 → 判取代模式**的操作流程。
与碎片归属类 skill（flavonoid-hram-diagnostics 等）的区别：这里是**按类打分**视角，
每条碎片带相对强度权重，权重即打分系数。

## 打分判类流程（四步）

```
未知 MS² 谱（正/负离子精确质量）
 ├─ 1. 母离子 [M+H]⁺/[M−H]⁻/[M]⁺ 精确质量 → 候选类（与 S1 base units / 苷元 m/z 对照）
 ├─ 2. 逐类匹配碎片通道（S4–S13 表）：
 │      命中的通道数 × 强度权重 → 类得分
 │      （如 quercetin 型：1,3A⁻ 151.0036 (89) 强命中 → flavonol 高分；
 │       若 1,4A⁻ 125.0244 基峰 → flavanonol）
 ├─ 3. 判别性通道定类：
 │      −CH₃ 系列 → 甲氧基黄酮（Diosmetin 类/Isorhamnetin 类）
 │      −Prenyl 68 → cannflavin；[M]⁺ 阳离子 → anthocyanin
 │      1,3A⁺ 139.0392 → flavanol（C 环饱和）
 │      0,4B⁺/−B 环 179.0340 → flavanone
 │      1,2A⁻ 178.9985 → flavonol（catechol B 环）
 │      [M−CO₂−H]⁻ 基峰 → 酚酸（HBA/HCA）
 └─ 4. 强度权重校验：命中通道的相对强度与表中权重模式一致才算分
       （如 quercetin 1,3A⁻ 应 ≈89% 量级，若实际 <10% 需复查类归属）
```

## 判别性通道速查表（跨 10 类）

| 通道 | m/z | 判什么 |
|------|-----:|--------|
| [M−Prenyl+H]⁺ | 313.0711 | **cannflavin（异戊烯基黄酮）** |
| [M]⁺ 阳离子 | 271–331 | **anthocyanin**（取代度看 m/z 步进） |
| 1,3A⁺ 139.0392 / 1,3A⁻ 137.0245 | — | **flavanol**（C 环饱和，vs 153/151） |
| 1,4A⁻ 125.0244 | — | **flavanonol**（C 环 3-OH） |
| 0,4B⁺ 147–177 + [M−B 环] 179.0340 | — | **flavanone** |
| 1,2A⁻ 178.9985 | — | **flavonol**（catechol B 环，quercetin/morine 类） |
| 1,3A⁺ 137.0236 | — | isoflavone（daidzein 型，A 环 5-OH 缺失） |
| [M−CO₂−H]⁻ 基峰级 | — | **酚酸**（HBA 109/119/135 等） |
| 1,3A⁺ 153.0186 / 1,3A⁻ 151.0036 | — | 黄酮/黄酮醇共有（5,7-二羟基 A 环） |
| −CH₃ 系列（正 −15.0235 / 负 −15.0235） | — | 甲氧基取代（黄酮/酚酸通用） |

## 强度权重（打分系数）要点

1. **权重按苷元定标**：同通道不同苷元强度差异大（如 1,3A⁻：quercetin 89 vs
   kaempferol 11）——打分表本身隐含"该碎片在该取代模式下预期强度"
2. **基峰通道是类指纹**：catechin 1,3A⁺ (100)、taxifolin 1,4A⁻ (100)、
   naringenin 1,3B⁻ (100)、coumaric [M−CO₂−H]⁻ (100)——命中基峰通道=高置信
3. **甲氧基化合物的 [M−CH₃−H]⁻ 常为基峰**（diosmetin 284.0327 (100)、
   isorhamnetin 300.0275 (100)、biochanin 268.0376 (100)）——甲氧基黄酮判别的
   最高权重点
4. 强度比较用**同一仪器/同一 CE** 下数据（Orbitrap HCD stepped NCE；QTRAP 等
   平台强度响应不同，需第 0 步适配）

## 与其他 skill 的分工

- 打分/判类 → **本 skill**（scoring-guide + 四张类表）
- 碎片归属到具体结构（哪个碎片对应哪个键断）→ flavonoid-hram-diagnostics
  （精确质量碎片表）/ flavonoid-cring-cleavage（C 环裂解命名）
- 糖缀合物（糖位置/糖间键）→ flavonoid-glycoside-msn / -isomers
- 苷元分子式枚举 → calc_* 工具（enumerate_formulas）+ database-workflow.md 组合规则
