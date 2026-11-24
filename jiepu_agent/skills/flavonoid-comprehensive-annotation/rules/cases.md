# CS 组规则：蓝莓验证数据集与失败盲区

**来源**：SI Table S4（正文编号 S4，TOC 编号 S3；p17-18）。FlavonQ-2.0v 对蓝莓
（Vaccinium 属）样品的全峰注释结果，含人工核验列：
Y = 正确识别；N = 错误识别；- = 无法基于给定 MS 谱识别。

## 规则 CS-1：37 峰验证统计（原文）

- **32 Y / 2 N / 3 "-"**（正确率 32/34，2 个不可判定峰不计入）
- 峰号-时间-前体-公式-工具识别-人工核验全表见下（NQ 组表已含特征碎片数据）

| # | RT (min) | [M−H]− | 公式 | Type | 工具识别（节选） | 人工核验 | 判定 |
|---|----------|--------|------|------|------------------|----------|------|
| 1 | 5.53 | 191.0556 | C7H12O6 | A | Quinic acid | Quinic acid | Y |
| 2 | 6.26 | 479.0826 | C21H20O13 | A | Hexahydroxyflavone glucopyranoside and 4 isomers | Quercetin-3'-glucuronide | Y |
| 3 | 7.04 | 463.0877 | C21H21O12 | C | Delphinidin galactopyranoside and 3 isomers | Delphinidin-3-O-galactoside | Y |
| 4 | 8.14 | 289.0712 | C15H14O6 | B | Catechin or other pentahydroxyflavan | Catechin | Y |
| 5 | 8.33 | 289.0712 | C15H14O6 | B | Catechin or other pentahydroxyflavan | Catechin (shoulder) | Y |
| 6 | 8.59 | 193.0501 | C10H10O4 | A | Ferulic acid | Ferulic acid | Y |
| 7 | 9.13 | 353.0873 | C16H18O9 | A | Chlorogenic acid | Chlorogenic acid | Y |
| 8 | 9.70 | 447.0927 | C21H21O11 | C | Cyanidin galactopyranoside and 4 isomers | Cyanidin-3-O-galactoside | Y |
| 9 | 10.14 | 447.0927 | C21H20O11 | A | Isorhamnetin arabinopyranoside and 24 isomers | Petunidin-3-O-arabinoside | **N** |
| 10 | 10.44 | 477.1033 | C22H22O12 | B | Tetrahydroxyflavanone, Me ether, glucuronopyranoside and 1 isomer | Petunidin-3-O-glucoside | **N** |
| 11 | 10.82 | 477.1033 | C22H23O12 | A | Pentahydroxy-methoxyflavylium(1+), glucopyranoside and 1 isomer | Petunidin-3-O-glucoside | Y |
| 12 | 11.72 | 417.0822 | C20H19O10 | A | Pentahydroxyflavylium(1+), arabinoside and 1 isomer | Cyanidin-3-O-arabinoside | Y |
| 13 | 12.22 | 495.1139 | C22H24O13 | B | Hexahydroxy-methylflavanone, glucopyranoside | Methyl-epigallocatechin-glucuronide | Y |
| 14 | 13.08 | 447.0927 | C21H21O11 | C | Pentahydroxy-methoxyflavylium(1+), arabinoside and 5 isomers | Petunidin-3-O-arabinoside | Y |
| 15 | 13.29 | 447.0927 | C21H21O11 | C | 同上 | Petunidin-3-O-arabinoside | Y |
| 16 | 14.57 | 491.1190 | C23H25O12 | C | Hexahydroxyflavylium(1+), Di-Me ether, galactopyranoside and 2 isomers | Malvidin-3-O-galactoside | Y |
| 17 | 15.79 | 509.1295 | C23H26O13 | A | Pentahydroxyflavone, Di-Me ether, glucopyranoside | Quercetin-dimethyl ether-glucoside | Y |
| 18 | 16.97 | 461.1084 | C22H23O11 | C | Pentahydroxyflavylium(1+), Me ether, galactopyranoside and 4 isomers | Peonidin-3-O-glucoside | Y |
| 19 | 17.22 | 479.0826 | C21H20O13 | A | Hexahydroxyflavone, glucopyranoside and 2 isomers | Myricetin-3-O-arabinoside | Y |
| 20 | 20.01 | 509.1295 | C23H26O13 | A | Pentahydroxyflavone, Di-Me ether, glucopyranoside | Quercetin-dimethyl ether-glucoside | Y |
| 21 | 20.22 | 855.1984 | C40H41O21 | C | Tetrahydroxyflavylium(1+), hydroxy-methoxycinnamoyl-glucopyranoside, malonyl-glucopyranoside | Unknown compound | - |
| 22 | 21.02 | 449.0720 | C20H18O12 | A | Hexahydroxyflavone, arabinoside | Myricetin 3-arabinoside | Y |
| 23 | 21.18 | 367.1029 | C17H20O9 | A | Feruloylquinic acid and 1 isomer | Feruloylquinic acid | Y |
| 24 | 21.64 | 825.1878 | C39H39O20 | C | Tetrahydroxyflavylium(1+), hydroxycinnamoyl-glucopyranoside, malonyl-glucopyranoside | Unknown compound | - |
| 25 | 22.00 | 609.1456 | C27H30O16 | A | Rutin and 47 isomers | Rutin | Y |
| 26 | 22.54 | 463.0877 | C21H20O12 | A | Quercetin, galactopyranoside and 21 isomers | Quercetin 3-O-galactoside | Y |
| 27 | 23.68 | 463.0877 | C21H20O12 | A | Quercetin, glucopyranoside and 21 isomers | Quercetin 3-O-glucoside | Y |
| 28 | 24.05 | 493.0982 | C22H22O13 | A | Hexahydroxyflavone, Me ether, glucopyranoside and 6 isomers | Laricitrin 3-glucoside | Y |
| 29 | 24.52 | 331.0454 | C16H12O8 | A | Hexahydroxyflavone, Me ether | Quercetagetin 3'-methyl ether | Y |
| 30 | 25.93 | 433.0771 | C20H18O11 | A | Quercetin glycosides, arabinoside and 11 isomers | Quercetin 3-O-arabinoside | Y |
| 31 | 27.51 | 463.0877 | C21H20O12 | A | Pentahydroxy-methoxyflavone, xylopyranoside and 21 isomers | Patuletin 3-xyloside | Y |
| 32 | 28.09 | 623.1612 | C28H32O16 | A | Pentahydroxyflavone, Me ether, glucopyranoside, rhamnopyranoside and 41 isomers | Quercetin-methyl ether-rutinoside | Y |
| 33 | 28.86 | 477.1033 | C22H22O12 | A | Pentahydroxyflavone, Me ether, glucopyranoside and 19 isomers | Quercetin 3-methyl ether 7-glucoside | Y |
| 34 | 29.57 | 825.1878 | C39H39O20 | C | Tetrahydroxyflavylium(1+), hydroxycinnamoyl-glucopyranoside, malonyl-glucopyranoside | Pelargonidin 3-(6''-p-coumarylglucoside)-5-(4'''-malonylglucoside) | Y |
| 35 | 29.96 | 507.1139 | C23H24O13 | A | Hexahydroxyflavone; Di-Me ether, glucopyranoside and 6 isomers | Syringetin-3-O-glucoside | Y |
| 36 | 32.00 | 505.0982 | C23H22O13 | A | Quercetin glycosides, Acetyl-glucopyranoside and 11 isomers | Quercetin 3-O-(6''-acetylglucoside) | Y |
| 37 | 37.97 | 301.0348 | C15H10O7 | A | Pentahydroxyflavone and 3 isomers | Unknown compound | - |
| 38 | 39.82 | 609.1456 | C27H30O16 | A | Rutin and 47 isomers | Rutin isomer | Y |
| 39 | 48.69 | 345.0610 | C17H14O8 | A | Hexahydroxyflavone; Di-Me ether | Syringetin-3-O-glucoside | Y |

## 规则 CS-2：头号失败模式——花色苷被偶 H 中性解释截胡（峰 9/10）

- **峰 9**（10.14 min，447.0927）：工具给出偶 H 公式 C21H20O11（中性 kaempferol/isorhamnetin
  戊糖苷解释，Type A）→ 实为 **petunidin-3-O-arabinoside**（花色苷，奇 H 阳离子式
  C21H21O11+ 的 [M−2H]−）
- **峰 10**（10.44 min，477.1033）：工具给偶 H 公式 C22H22O12（Type B 黄烷酮解释）
  → 实为 **petunidin-3-O-glucoside**
- **对照（正确案例）**：同一 [M−H]− 447.0927 在峰 8（C21H21O11，C）正确识别为
  cyanidin-3-O-galactoside；477.1033 在峰 11（C22H23O12，A）正确识别为
  petunidin-3-O-glucoside
- **教训**：偶 H/奇 H 双解释并存时，**奇 H（flavylium）解释必须先证伪**；同 m/z 前体
  的多峰归属中，花色苷富集样本优先匹配花色苷候选

## 规则 CS-3：盲区——复杂酰化/丙二酰化花色苷识别不稳定（峰 21/24/34）

- 峰 21（855.1984，C40H41O21，含羟基甲氧基肉桂酰 + 丙二酰）→ 无法识别（-）
- 峰 24（825.1878，C39H39O20，羟基肉桂酰 + 丙二酰）→ 无法识别（-）
- 峰 34（825.1878，C39H39O20，同式）→ **正确识别**为 pelargonidin
  3-(6''-p-coumarylglucoside)-5-(4'''-malonylglucoside)（Y）
- 结论：酰化花色苷在工具中 3 例 2 败；同式异构依赖 MSn 谱质量，人工核验时此类峰
  需重点检查，不可直接采信工具的 "-" 或候选名

## 规则 CS-4：游离苷元峰需谨慎（峰 37）

- 峰 37（37.97 min，301.0348 = quercetin）：工具识别"Pentahydroxyflavone and 3
  isomers"，人工核验 **"-"**（无法确认）——游离苷元峰可能来自糖苷源内裂解/残留，
  归属前须确认无前体糖苷共流出

## 规则 CS-5：同分子式不同苷元组合并列（峰 2/3/19/28）

- 峰 2：479.0826 工具报 "Hexahydroxyflavone glucopyranoside and 4 isomers" → 实为
  **quercetin-3'-glucuronide**（C21H20O13 两种拼法：hexose+O vs glucuronide）
- 峰 19：479.0826 → "Hexahydroxyflavone, glucopyranoside and 2 isomers" → 实为
  **myricetin-3-O-arabinoside**
- 峰 3：463.0877 → 工具报 delphinidin 半乳糖苷（C）✓；峰 28：493.0982 →
  "Hexahydroxyflavone, Me ether, glucopyranoside and 6 isomers" → 实为
  **laricitrin 3-glucoside**（hexose 与 Me-ether 组合的枚举式命名，靠 MSn/RT 收尾）
- 教训：工具的苷元-糖基组合命名会覆盖多个结构等变体；报告时应注明 "and N isomers"
  未消解，收尾手段 = MSn 碎片 + RT 顺序 + 标品

## 规则 CS-6：成功案例速查（32 Y 中具代表性的判别逻辑）

- 峰 1/6/7/23：非黄酮酚酸（奎宁酸/阿魏酸/绿原酸/阿魏酰奎宁酸）→ 无歧义识别
- 峰 25/26/27/38：rutin/quercetin 3-O-gal/3-O-glc 家族靠 RT 顺序（FW-3）
- 峰 3/8/11/14/15/16/18：花色苷奇 H 公式 + [M−2H]− 质量匹配 → 苷元（delphinidin/
  cyanidin/petunidin/malvidin/peonidin）+ 糖型（gal/glc/ara）全对
- 峰 13：495.1139 黄烷醇葡糖醛酸苷（methyl-EGC-glucuronide）Type B ✓（B 类收录
  黄烷醇的实例）
- 峰 28/35：me 化黄酮醇糖苷（laricitrin 3-glc / syringetin 3-glc）靠 493.0982/
  507.1139 质量与 Me 计数

## 规则 CS-7：五植物验证准确率（主论文 Table 2，p7395，原文）

FlavonQ-2.0v 对植物样品全峰注释 vs 人工核验的准确率（峰检出 s/n ≥ 10；
误识别 = 非黄酮被当成黄酮；uncertain = 基于给定数据无法核验）：

| 植物 | 黄酮峰数 | 误识别 | uncertain | 准确率 |
|------|---------|--------|-----------|--------|
| Blueberry 蓝莓 | 39 | 2 | 2 | 89.7% |
| Mizuna 水菜 | 47 | 1 | 0 | 97.9% |
| Purple mustard 紫芥菜 | 45 | 1 | 4 | 88.9% |
| Red cabbage 红甘蓝 | 44 | 0 | 0 | 100.0% |
| Red mustard green 红叶芥菜 | 88 | 1 | 6 | 92.0% |

- 总体 >88%；"uncertain"峰占比（0-13%）反映该样本谱数据质量，不算误识别
- 蓝莓行与 CS-1（SI 表 S4）同一验证：39 峰 / 2 误 / 2 uncertain 一致，交叉印证
- 应用：自家管线验收时按此口径统计（准确率 = 正确/可判定峰；uncertain 单列），
  uncertain 峰应进 FW-7 人工复核队列，不参与正确率分母
