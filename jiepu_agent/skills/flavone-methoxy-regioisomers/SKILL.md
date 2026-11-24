---
name: flavone-methoxy-regioisomers
description: "甲氧基黄酮位置异构体（regioisomer）判别规则库（负离子 [M-H]-，UHPLC-MS/MS）：同 m/z 异构体碎裂谱相同、靠产物离子相对丰度差异判别（chrysoeriol vs diosmetin 案例：m/z 256 [-CH3·-CO] 36.16% vs 9.97%）、1,3A-/1,3A--CO2 甲基化环判定逻辑（A 环碎片未甲基化 → 甲基必在 B 环）、RT 甲基化位点排序规则（7 > 3′(5′) ≈ 4′ > 3 > 5）、碰撞能量梯度 20-40 eV 重现性验证 + NMR/NOESY 确证链、定量方法（外部标准曲线、LLOD 1.26/LLOQ 4.22 µg/mL）。蒸馏自 Noreen et al., Anal. Sci. Adv. 2021, 2(7):364（牛津 McCullagh 组，Waters Xevo G2-S Q-TOF）。触发场景：甲氧基黄酮 3′-OCH3 vs 4′-OCH3 判别（diosmetin/chrysoeriol）、B 环甲氧基位置归属、碎片同 m/z 时的异构体区分、RT 甲基化保留规律、甲氧基黄酮定量。与既有 skill 边界：正离子 DART 甲氧基组（wogonin/biochanin A/calycosin 诊断离子）见 flavonoid-dart-msms——本库为负离子同亚型位点丰度判别，原理不同互补；Aij- 命名体系与 flavonoid-cring-cleavage 一致（Ma et al. 命名法），机制不重复展开；通用 CH3· 丢失归属见 flavonoid-msms；RT 预测模型见 flavonoid-qsrr-rt。"
---

# 甲氧基黄酮位置异构体判别（flavone-methoxy-regioisomers）

来源：Noreen et al., *Isolation, separation, identification, and quantification of bioactive methylated flavone regioisomers by UHPLC-MS/MS*, Analytical Science Advances 2021, 2(7):364（巴基斯坦 Quaid-i-Azam 大学 + 牛津大学 McCullagh 组）。

**核心案例**：diosmetin（5,7,3′-triOH-**4′-OCH₃**）与 chrysoeriol（5,7,4′-triOH-**3′-OCH₃**）——C. didymus（臭荠）中一对 B 环甲氧基位置异构体，同分子式 C₁₆H₁₂O₆、同 [M−H]⁻ 299。

## 定位

本 skill 是**小型技能**（单案例对的深度判别方法学，含可复用推理链）：
- 判别原理（丰度差异）与 DART skill 的诊断离子原理互补——见边界表
- 结构确证方法学链（RT → MS/MS 丰度 → NMR/NOESY）可作甲氧基异构体判别模板

## How to Use

1. 遇到同 m/z 甲氧基异构体、碎裂谱 m/z 相同 → 丰度判别规则 → [rules/methoxy-position-discrimination.md](rules/methoxy-position-discrimination.md)
2. 解释 1,3A⁻/1,3A⁻−CO₂ 碎片定位甲基所在环 → [rules/fragmentation-logic.md](rules/fragmentation-logic.md)
3. 完整判别流程（RT 排序 → 碰撞能量梯度 → NMR 确证 + 定量）→ [rules/workflow-rt-nmr.md](rules/workflow-rt-nmr.md)

## 硬性规则（先读）

1. **同 m/z 异构体先比碎片谱再比丰度**：两异构体产物离子 m/z 全部相同——**判别信号是相对丰度差异**（256 离子 36.16% vs 9.97%），不是新离子
2. **丰度判别必须同条件**：碰撞能量 ramp（20-40 eV）+ triplicate + 多浓度验证碎片重现性——不同仪器/能量下丰度比会变，直接搬数值会误判
3. **1,3A⁻ 未甲基化 → 甲基在 B 环**：A 环完整碎片（1,3A⁻ 151/1,3A⁻−CO₂ 107）含 A 环全部取代——若 A 环碎片无 +14/+30 增量，则甲氧基不在 A 环
4. **RT 排序经验规则**：甲基化延长保留的效应 **7 > 3′(5′) ≈ 4′ > 3 > 5**——但 RT 仅差 0.02 min 时不能单独作判据（本案例靠高分离度 UPLC 可复现 + MS 丰度 + NMR 三重支撑）
5. **碎片精确小数不可信**：本论文 PDF 提取的碎片精确值存在系统性 +0.15 Da 偏移（已验证）——一律用名义质量 + 自行重算精确值（见 provenance 验算记录）
6. **定量假设**：同元素组成异构体 ESI 离子化能力相似——可用一种异构体标准品定量另一种（本案例）

## 与相邻 skill 的边界

| 相邻 skill | 边界 |
|------------|------|
| flavonoid-dart-msms | 该库正离子 DART 甲氧基组（wogonin 8-OCH₃/biochanin A 4′-OCH₃/calycosin 3′-OCH₃，诊断离子 + MS3）；本库**负离子 LC 同亚型 B 环 3′/4′-OCH₃ 丰度判别**——原理不同，互补 |
| flavonoid-cring-cleavage | 命名体系一致（Ma et al. Aij⁻）；本库增量是位点异构丰度判别 + RT 排序，不重复其丰度定量表 |
| flavonoid-msms | 该库通用 30 黄酮 HRAM 规则含 CH₃· 丢失归属；本库专一对深度判别案例——规则层无重复 |
| flavonoid-qsrr-rt | 该库 QSRR 模型预测 RT；本库经验排序规则（甲基化位点效应）可作 QSRR 输入特征参考 |

## 质量声明

- 仪器：Waters Acquity UPLC + Xevo G2-S Q-TOF；负离子 ESI；CID 20-40 eV ramp；隔离窗 1.0 m/z
- 本文 PDF 文本层碎片精确小数有系统性 OCR/转换偏移（+0.15 Da）——本 skill 所有精确值按分子式重算（见 provenance），名义质量来自论文
- 案例为**单对异构体**——规则泛化性有限，应用新结构时按方法学链自行验证
