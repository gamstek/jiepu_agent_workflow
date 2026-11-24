# NQ 组规则：负离子 [M-H]- 特征碎片离子表（加标实测验证）

**来源**：SI Table S2（加标混合物 #1，p6-11）+ Table S3（加标混合物 #2，p12-15）；
表头 "Characteristic Fragment Ion (Neg mode)"。全部为负离子模式实测（LTQ Orbitrap XL，
NCE 35%，见 AC 组）。
**适用条件**：负离子 HRAM-MS 谱的苷元裁决；O-糖苷 Y0- 苷元离子判别；同 m/z 异构候选筛选。
**与既有 skill 分工**：本表是负离子 [M-H]- 数据；正离子 [M+H]+ RDA 表见
flavonoid-glycoside-msms（SD 组）与 flavonoid-msms（DI 组）。

## 规则 NQ-1：三态裁决语义（表 S2/S3 输出结构，原文）

工具对每个候选输出一列"预期特征碎片离子"，状态三态：

| 状态 | 原文 | 含义 | 处置 |
|------|------|------|------|
| Match | `301 (Match)` | MS2/MSn 谱中观测到该离子 | 候选保留 |
| No Match（带编号） | `315 (No Match)` | 谱中未观测到该离子 | 候选拒绝 |
| No Match（无编号） | `No Match` | 该类候选无定义的特征碎片 | 不能靠碎片裁决 |
| No MSn | `285 (No MSn)` | 无 MSn 数据 | 候选保留但不可验证 |

- 特征碎片 = 候选结构的**预期**特征离子（O-糖苷为脱糖后的苷元 Y0- 负离子及其子离子）
- 同一前体下，不同候选的预期碎片不同 → 用观测谱做唯一化裁决（NQ-3）

## 规则 NQ-2：苷元 [M-H]- 特征碎片总表（加标验证，表 S2/S3）

格式：前体 [M-H]- / 分子式（实测单同位素质量，误差 ppm）/ 加标物 / 特征碎片 (状态)。
Monoisotopic Mass = 中性分子质量（表中原值）；Error = 实测 vs 理论（ppm）。

### 非黄酮酚酸（A 类收录，可直接比对）

| [M-H]- | 公式（质量, err ppm） | 加标物 | 特征碎片 |
|--------|----------------------|--------|----------|
| 191.0556 | C7H12O6（192.0634, −5.2） | Quinic acid 奎宁酸 | 127 (Match) |
| 179.0344 | C9H8O4（180.0423, +0.72） | Caffeic acid 咖啡酸 | 135 (Match) |
| 193.0501 | C10H10O4（194.0579, −3.82） | Ferulic acid 阿魏酸 | 178 (Match) |
| 163.0395 | C9H8O3（164.0473, −3.87） | p-Coumaric acid 对香豆酸 | 119 (Match) |
| 353.0873 | C16H18O9 | Chlorogenic acid 绿原酸（蓝莓表） | — |

### 黄烷醇/鞣质

| [M-H]- | 公式（质量, err ppm） | 加标物 | 特征碎片 |
|--------|----------------------|--------|----------|
| 289.0712 | C15H14O6（290.079, −0.36） | Catechin/Epicatechin | 245 (Match) |
| 457.0771 | C22H18O11（458.0849, −3.22） | EGCG | 169 (Match) = 没食子酰基；305 (Match)（"Hexahydroxyflavan; Trihydroxybenzoyl" 候选） |

### 黄酮/黄酮醇苷元（游离 [M-H]-）

| [M-H]- | 公式（质量, err ppm） | 加标物 | 特征碎片 |
|--------|----------------------|--------|----------|
| 269.045 | C15H10O5（270.0528, −1.59） | Apigenin | 151 (Match) |
| 285.0399 | C15H10O6（286.0477, +1.58） | Luteolin | 151 (Match)；Fisetin 135 (Match) |
| 301.0348 | C15H10O7（302.0427, −2.20） | Quercetin | 151 (Match)（Hieracin/Morin 同） |

### 黄烷酮类（含甲氧基）

| [M-H]- | 公式（质量, err ppm） | 加标物 | 特征碎片 |
|--------|----------------------|--------|----------|
| 255.0657 | C15H12O4（256.0736, −0.26） | Liquiritigenin | 135 (Match)；Pinocembrin 候选 151 (No Match) → 判别对 |
| 287.0556 | C15H12O6（288.0634, −0.82） | Eriodictyol | No MSn（本数据集无 MSn 验证） |
| 301.0712 | C16H14O6（302.079, +0.65） | Hesperetin | 243 (Match)、286 (Match) |
| 285.0763 | C16H14O5（286.0841, +1.63） | 甲氧基黄烷酮类 | 227 (Match)、270 (Match) |
| 345.061 | C17H14O8（346.0689, +0.18） | 甲氧基黄酮类（hexahydroxyflavone Di-Me ether 等） | 330 (Match) = [M-H−CH3]− |

> 甲氧基黄酮/黄烷酮：−15（CH3·）与 −16（CH4）丢失是常见特征（345→330、301→286/285）。

### 异黄酮（含 C-糖苷）

| [M-H]- | 公式（质量, err ppm） | 加标物 | 特征碎片 |
|--------|----------------------|--------|----------|
| 415.1029 | C21H20O9（416.1107, +0.13） | Puerarin（C-糖苷） | 253 (Match) = [M−H−162]−（daidzein 苷元）、283 (Match) |
| 267.0657 | C16H12O4（268.0736, +1.24） | Dihydroxyisoflavone（Daidzein 类） | 252 (No MSn) |
| 253.0501 | C15H10O4（254.0579, −2.10） | Chrysin 类（表 S3） | No MSn |

> C-糖苷异黄酮不丢糖基生成 Y0- 的方式与 O-糖苷不同：253 = [M−H−162]−（C-糖苷全糖丢失
> 的苷元负离子），283 为另一特征通道——两者同时 Match 是 puerarin 型识别的标志。

### O-糖苷前体 → 苷元 Y0-（表 S2 主数据）

| 前体 [M-H]- | 公式（质量, err ppm） | 加标物（正确） | 特征碎片 |
|-------------|----------------------|----------------|----------|
| 609.1456 | C27H30O16（610.1534, +1.97） | Rutin（quercetin 3-O-rutinoside） | 301 (Match) |
| 595.1663 | C27H32O15（596.1741, +0.35） | Naringin / Neoeriocitrin | 287 (Match) |
| 579.1714 | C27H32O14（580.1792, −3.62） | 黄烷酮二糖苷（表 S2 行） | 271 (Match) |
| 609.1819 | C28H34O15（610.1898, −3.05 / −3.42） | Neohesperidin / Hesperidin | 301 (Match)（另有 285 Match 属 dihydroxy-methoxyflavanone 候选） |
| 447.0927 | C21H20O11（448.1006, −1.97） | Kaempferol 4'-O-glucoside | 285 (Match) |
| 449.1084 | C21H22O11（450.1162, −1.01） | 黄烷酮单糖苷（表 S3） | 287 (Match) |
| 461.072 | C21H18O12（462.0798, −4.31） | Kaempferol 葡萄糖醛酸苷 | 285 (No MSn) |
| 227.0708 | C14H12O3（228.0786, +0.16） | Resveratrol 白藜芦醇 | 183 (Match) |

## 规则 NQ-3：同前体异构候选 Y0- 判别（表 S2 判别对，原文）

同一前体质量，候选苷元不同 → 用观测谱中出现的苷元离子唯一化：

| 前体 [M-H]- | 观测到（Match） | 未观测到（No Match） | 结论 |
|-------------|-----------------|----------------------|------|
| 609.1456 | 301（quercetin 型） | 315（isorhamnetin）、285（kaempferol）、317（myricetin/hexahydroxyflavone） | Rutin 类：quercetin 二糖苷 |
| 447.0927 | 285（kaempferol 型） | 315（isorhamnetin）、301（quercetin） | Kaempferol 己糖苷 |
| 610.1898（hesperidin 峰） | 301（hesperetin 型） | 315（tetrahydroxyflavanone Di-Me ether 型）、285 候选另一解释 | Hesperidin 类 |
| 255.0657 | 135（liquiritigenin 型） | 151（pinocembrin 型） | Liquiritigenin |
| 416.1107（puerarin 峰） | 253、283（daidzein C-糖苷型） | 269（trihydroxyisoflavone 型） | Puerarin 类 |

**判定纪律**：苷元 Y0- 离子（如 301/285/315/317）是首选裁决依据；同 m/z 二义时组合
亚类专属子离子（151/135/119 等）再裁决；单峰不裁决。

## 规则 NQ-7：花色苷负离子模式公式惯例（表 S4 蓝莓数据，原文结构）

- 花色苷（Type C）在负模式以 **[M−H]− = flavylium 阳离子式 − 2H** 检出：
  例 delphinidin-3-O-galactoside [M]+ C21H21O12+（465.1030），[M−H]− = 463.0877
- 工具报告的分子式为 flavylium 阳离子式（H 数 +1，**奇数 H**）：C21H21O12、
  C21H21O11、C22H23O12、C23H25O12、C20H19O10（cyanidin-3-O-arabinoside）
- **奇数 H 公式 → 优先考虑花色苷解释**；偶 H 公式 → 中性黄酮解释（CS-2 失败案例根源）

## 规则 NQ-8：分子式匹配质量门槛（表 S2/S3/S4 全部数据统计）

- 全部正确匹配 |Error| ≤ **5.2 ppm**（观测范围 −5.7 ~ +3.57）
- 候选生成在 ~5 ppm 窗口内完成；超出即拒绝

## 规则 NQ-9 [derived]：查表使用法

- 用 `references/char_fragment_lookup.py` 或 calc_* 工具核对精确质量后再裁决；
  名义质量（301/285/315）只作初筛
- 表格未覆盖的苷元：按"糖苷前体 − 糖残基 = 苷元"反推（如 449.1084 → 287 = eriodictyol
  型），再以文献或标品确认；推导值必须标 [derived]，不得冒充验证值

## 规则 NQ-10：apigenin vs baicalein 判别对（主论文 p7395，原文）

主论文给出的同前体异构裁决实例（与 NQ-3 判别对同构，互为补充）：

| 前体 [M−H]− | 观测到（Match） | 未观测到（No Match） | 结论 |
|-------------|-----------------|----------------------|------|
| 269.0450（C15H10O5, −1.59） | **151**（apigenin 型，1,3A−） | **169**（baicalein 型，1,3A−） | Apigenin |

- 269.0450 的候选池含 apigenin 与 baicalein（同分异构，C 环 OH 分布不同）：
  apigenin 特征子离子 **m/z 151**，baicalein 特征子离子 **m/z 169**（均为 1,3A−）
- 与 NQ-2 表 269.0450 行衔接：该行 apigenin 151 (Match) 已登记；本规则补上
  **169 = baicalein 判别值**（"distinguished from Baicalein which has characteristic
  product ion of m/z 169, 1,3A−"，原文）
- 应用：269.0450 峰裁决时须同时查 151 与 169；只有 169 无 151 → baicalein 型
