# 负离子 Flavonone/Chalcone C 环裂解规则

**来源**：SI §MS/MS behavior of phenolic compounds + Table 2（35/48/d/e）+ Figure 6S
**数据**：负离子模式，LCQ 离子阱（名义质量）+ IT-TOF HRMS

## 规则 FC-1：[M-H]⁻ 255 骨架的 C 环裂解（119/135/153）

- **内容**：liquiritigenin（48，flavanone）与 isoliquiritigenin（35，chalcone）为
  同分异构，[M-H]⁻ 均 255；两者都产生 **m/z 119 与 135**（**C 环裂解**碎片），
  另有**强峰 m/z 153 = 135 + H₂O**
- **实测锚点**（Figure 6S）：
  - 35：255 → 135（基峰）、119、153（152.9）
  - 48：255 → 135（基峰）、119、153
  - MS3 255>153 → 135；255>135 → 91（48）
- **判定用法**：[M-H]⁻ 255 + 135/119/153 组合 → 无取代 flavanone 或 chalcone；
  135+18 的 153 强峰是负离子水合加成特征（原文 "proposed as m/z 135+H2O"）
- **来源**：SI §MS/MS behavior + Figure 6S

## 规则 FC-2：C 环裂解是 flavanone/chalcone 负离子特征

- **内容**：**C 环裂解（ring C fragmentation）是 flavanone 与 chalcone 的负离子特征**
  （原文 "Fragmentation of ring C is characteristic for flavonones and chalcones"）——
  与正离子模式 RDA 裂解（flavonoid-pmf-msms FR/CR）对应，同一结构行为的负离子表现
- **判定用法**：负离子谱中 C 环裂解碎片（119/135 等）→ flavanone/chalcone 候选；
  与 PL-4 对比：isoflavone 骨架不裂解（无此碎片）——**有 C 环碎片排除 isoflavone**，
  无 C 环碎片排除 flavanone/chalcone（骨架层面）
- **来源**：SI §MS/MS behavior

## 规则 FC-3：35 vs 48 MS 不可分，靠 UV/标准品

- **内容**：flavanone（48）与 chalcone（35）同 [M-H]⁻ 255、同 C 环裂解碎片——
  **MS/MS 无法区分**（与 flavonoid-pmf-msms CR-3 的 flavanone/chalcone 不可分规律
  一致，本篇为苷元级表现）
- **UV 辅助**（主文 §3.2，p40）：isoliquiritigenin（35）λmax **371 nm**；
  liquiritigenin（48）λmax **276/312 nm**——负离子 MS 不可分时用 UV 或标准品
  保留时间区分
- **判定用法**：输出 "flavanone or chalcone" 并集；有 UV 数据时按 λmax 区分
- **来源**：SI §MS/MS behavior + 主文 §3.2（p40）

## 规则 FC-4：带取代 flavanone/chalcone 的 C 环裂解（229 系列）

- **内容**：带 prenyl/甲氧基的 flavanone/chalcone 同样可发生 C 环裂解——
  d/e（gancaonin E 及其异构体，[M-H]⁻ 423）裂解出 **m/z 229**（C 环裂解产物，
  原文 "their C ring could readily cleave [31]"），229 继续丢 C₄H₇（-55，prenyl）
  得 174
- **实测锚点**（Table 2）：d/e：423 → 229、193（229-36?）；229 → 174（-55，C₄H₇）。
  229−174 = 55 ✓（prenyl 证据）
- **判定用法**：423/439 类高取代 flavanone/chalcone 的 C 环裂解产物 229 →
  与 PL-1 组合确认 prenyl；193（= 229−36，H₂O+CO? 未标）不作依据
- **来源**：主文 §3.3（p44）+ Table 2

## 已知限制

- 仅 2 个苷元级标准品（35/48）+ 2 个高取代（d/e）；253/269 等其他母核的
  C 环裂解 m/z 属外推
- 119/135 的具体原子归属（A 环/B 环）原文未图示，未收录
