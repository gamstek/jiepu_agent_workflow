---
name: flavonoid-qsrr-rt
description: "黄酮同分异构体 LC 保留时间判别规则库（QSRR 定量结构-保留关系模型 + 标品校准 + RE 最小判据），蒸馏自 Sun C et al., J. Chromatogr. B 1254 (2025) 124491（黄芩 UHPLC-Q-Exactive Orbitrap-MS，QSRR 建模区分 C16H12O6/C17H14O7 两组异构体）。触发场景：MS2 谱图相似/相同、数据库给多个候选无法唯一确定时的黄酮同分异构体归属；用保留时间（tR）验证候选结构；QSRR 保留时间预测；同 m/z 多峰归属（等度洗脱）；换仪器/柱/批次后的保留时间校准。与既有 skill 边界：本 skill 是 LC 保留时间维度（预测/校准/判别），MS/MS 碎裂维度见 flavonoid-msms（苷元 HRAM 规则）、flavonoid-pmf-msms（多甲氧基）、flavonoid-glycoside-msms（糖苷/花青素）、prenyl-saponin-msms（异戊烯基/皂苷）、msms-decode（通用碎裂理论）——MS2 能区分的异构体不适用本 skill；本 skill 只覆盖等度洗脱反相条件（模型与具体色谱条件绑定，换条件必须重新校准）。"
---

# Flavonoid QSRR Retention-Time Discrimination（黄酮异构体保留时间判别）

**Source**: Sun C, Xiao M, et al. *Identification of flavonoid isomers in Scutellaria
baicalensis using QSRR modeling*. J. Chromatogr. B 1254 (2025) 124491.
DOI: https://doi.org/10.1016/j.jchromb.2025.124491（佳木斯大学药学院；Elsevier）
**Generated**: 2026-08-18（resource2skill 蒸馏）

## 核心思想

MS2 相同/相似的黄酮异构体，**质谱维分不开，但保留时间维可区分**。用量子化学描述符
（溶剂化自由能 ES、氢键能 XAH）经 QSRR 模型预测保留时间，与实测 tR 比对，|RE| 最小者
即归属。模型基于前序工作的 11 个黄酮模型（ref [10], JPBA 240 (2024) 115929），本文
给出完整校准-验证-应用闭环。

## 使用方式（第 0 步：确认适用条件）

1. **先核对色谱条件**：本 skill 的所有数值绑定等度洗脱反相 C18（0.1% FA 水:甲醇 55:45、
   30 °C、0.3 mL/min，Hypersil GOLD C18 1.9 μm 柱，t0 = 0.93 min）。换仪器/柱/流动相
   → 必须重新做校准（见 `rules/calibration.md` 第 CA 组规则），QSRR 系数与校准系数
   不得原样套用。
2. **确认是异构体判别场景**：数据库（mzVault/mzCloud/ChemSpider 等）给出 ≥2 个候选、
   MS2 无法区分时才走 QSRR 裁决。MS2 有唯一答案 → 直接归属，不适用本 skill。
3. 走 `rules/workflow.md` 的 7 步流程；数值计算用 `references/qsrr_retention.py`
   （或注册的 calc_* 工具配合），**严禁心算** Ln/RE。

## 硬性规则

- **QR-1 核心模型**：Ln(k') = 5.6163 + 0.0469·ES − 0.0984·XAH，其中 k' = (tR − t0)/t0
- **CA-1 校准方程**：Ln(k'J) = 0.958·Ln(k'C) + 0.4459（R² = 0.9996），其中 Ln(k'C) 为
  模型预测值（Eq.1），Ln(k'J) 为校准后预测值，x = 实测 Ln(k'E)
- **DC-1 判别判据**：RE(Lnk') = [Ln(k'J) − Ln(k'E)] / Ln(k'E) × 100%，取 |RE| 最小的
  候选为归属；**所有候选 |RE| > 10% → 判该峰不是该分子式的黄酮异构体**（本文案例为
  糖苷水解物，见 `rules/cases.md` 案例 F1）
- **验证门槛**：换体系/条件后，用第 2 组标品（≥5 个、覆盖宽 tR 范围）验证校准，
  所有 |RE| < 10% 才可投入使用
- 描述符 ES/XAH 必须来自量子化学计算（GaussView5 → Molclus → MOPAC 2016 PM7 →
  Gaussian 09 B3LYP/6-31G*，见 `rules/qsrr-model.md`）；无计算条件时只能查本文
  已给数值表（`rules/cases.md`）或引用文献，不得编造
- 结果输出必须带：候选列表、每个候选的 ES/XAH、Ln(k'J)、RE(Lnk')、最终归属与理由

## 规则文件导航

| 文件 | 内容 |
|------|------|
| `rules/qsrr-model.md` | 核心方程、k' 定义、描述符计算流程（QR 组） |
| `rules/calibration.md` | 标品校准 + 验证流程与判据（CA 组） |
| `rules/decision-criteria.md` | RE 计算、最小判据、失败处理（DC 组） |
| `rules/workflow.md` | 完整 7 步操作流程（WF 组） |
| `rules/conditions.md` | 色谱/质谱/样品制备全套参数（皮肤层，COND 组） |
| `rules/cases.md` | 两组实测案例 + 候选 ES/XAH 数值表（CASE 组） |
| `references/qsrr_retention.py` | 可执行件：7 步流程 Python 实现 |
| `references/provenance.md` | 溯源表（规则 → 论文页码映射） |
