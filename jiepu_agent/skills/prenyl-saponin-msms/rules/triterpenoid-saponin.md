# 三萜皂苷（Triterpenoid Saponins）负离子 MS/MS 规则

**来源**：正文 §3.3（p44）、Table 2（g-l 六个皂苷）
**数据**：负离子模式，LCQ 离子阱（名义质量）+ IT-TOF HRMS（SI Table 1S，<3 ppm）

## 规则 SA-1：m/z 351 [glucuronylglucuronyl−H]⁻ 特征碎片

- **内容**：**多数甘草皂苷产生主要碎片 m/z 351**，对应
  **[glucuronylglucuronyl−H]⁻**（双葡糖醛酸链，2×GluA 残基 − H）——
  原文称 "This fragmentation was characteristic for licorice saponins"
- **实测锚点**（Table 2 六个皂苷全部或多数出 351）：
  - g（uralsaponin O，[M-H]⁻ 819）：819 → 801、758、643、**351**
  - h（22β-acetoxylglycyrrhaldehyde，863）：863 → 845、819、687、**351**
  - i（licorice-saponin G2 异构体，837）：837 → 819、775、661、485、**351**
  - j（glycyrrhizin 异构体，821）：821 → 803、759、645、583、**351**
  - l（licorice-saponin B2，807）：807 → 789、745、631、**351**
  - k（araboglycyrrhizin/apioglycyrrhizin，777）：777 → 715、627、537、469（无 351——
    单糖链变体，见 SA-3）
- **判定用法**：负离子谱中 [M-H]⁻ >800 且出 m/z 351（±5 ppm，理论 351.0569）→
  甘草型双 GluA 链皂苷；351 缺失（如 k）→ 检查末端糖变体（SA-3）
- **可执行化**：`calc_exact_mass(351.0569, C12H16O12)`——351 为 [GluA₂−H]⁻
  （[M−H]⁻ 按标准约定 = 中性分子式 − 1.007276，C12H16O12 中性 352.0642 −
  1.0073 = 351.0569）；`find_complementary_ions` 核对 [M-351] 互补
- **来源**：正文 §3.3（p44）+ Table 2

## 规则 SA-2：-176 Da = 一个葡糖醛酸（GluA）残基

- **内容**：**-176 Da 丢失 = 一个 GluA 残基（C₆H₈O₆）**，甘草皂苷链逐级脱落
- **实测锚点**：g 819→643、h 863→687、i 837→661、j 821→645、l 807→631
  （全部 -176）；k 777→601？——k 无 -176 主碎片（其链为单 GluA + Ara/Api，见 SA-3）
- **判定用法**：皂苷连续 -176 系列 → 数 GluA 个数（glycyrrhizin 型 = 2 个 GluA，
  [M-2×176] 后可再确认 351 碎片）；**单次 -176 不能确定链长**（SKILL.md 纪律 4）
- **可执行化**：`match_neutral_loss(176.0321, C6H8O6)`
- **来源**：Table 2（观察归纳，原文 -176 未显式解释但为 GluA 残基标准质量；
  351 = [GluA₂−H]⁻ 为原文明确）——规则数值 [derived] 层

## 规则 SA-3：-150 Da = 末端 Ara/Api 糖残基

- **内容**：皂苷糖链含**末端阿拉伯糖（Ara）/芹糖（Api）**时，丢失 **-150 Da**
  （五碳糖残基 C₅H₁₀O₅）
- **实测锚点**：k（araboglycyrrhizin 或 apioglycyrrhizin，[M-H]⁻ 777）：
  777 → 627（**-150，Ara/Api**），其分子式 C₄₁H₆₂O₁₄ 含单 GluA + 末端 Ara/Api
- **判定用法**：-150 丢失 → 末端五碳糖（Ara 或 Api）；Ara 与 Api 同质量，MS 不可分，
  输出 "Ara/Api" 并集
- **可执行化**：`match_neutral_loss(150.0528, C5H10O5)`
- **来源**：正文 §3.3（p44，原文 "could lose 150 Da to produce m/z 627
  ([M-H-Ara/Api]–, Ara = arabinosyl residue, Api = apiosyl residue)"）

## 规则 SA-4：-61/-62 观察特征（机制未定，不作判定）

- **内容**：Table 2 中皂苷普遍伴随 -61 或 -62 Da 丢失（g 819→758 为 -61；
  i 837→775、j 821→759、l 807→745、k 777→715 为 -62）；-62 ≈ H₂O+CO₂（62.0004），
  -61 具体组合未定（原文未解释）
- **判定用法**：**仅作谱图解释的参考信号**，不用于判定皂苷类型；不得把 -61/-62
  当作独有证据
- **来源**：Table 2（观察归纳，[derived]；机制未定，未收录为规则依据）

## 已知限制

- 本规则为负离子模式；正离子皂苷（[M+H]+、[M+Na]+ 加合物）行为未覆盖
- 仅甘草型皂苷（glycyrrhizin 骨架，C 环 22 位取代）；其他三萜皂苷（齐墩果/人参型）
  链裂解规律需另找素材
- k 型单糖链变体的 351 缺失说明 351 不是所有甘草皂苷的必需信号——先看分子式
  （Table 1S）再对链型
