# 异构体区分：能量断裂图（EBG）判据

**来源**：§2.2（p5-9）、Figure 2/3/4/6（p6/7/9/14-15）、Scheme 1-8

## 规则 IS-1：EBG 方法原理

EBG = 碰撞能量 vs 产物离子相对强度曲线。用途：
1. 展示不同碎裂通道的能量阈值差异与次级丢失
2. **异构体区分**：结构异构体的同 m/z 产物离子峰强度随碰撞能量变化模式不同；
   随能量升高可能出现独有产物离子
3. 需在多个碰撞能量点采集 MS/MS 才能绘制（本文：CID 0-50 eV，每 12 s 增 1 eV）

## 规则 IS-2：Rhamnetin vs Isorhamnetin（C16H12O7，PI 317）

**结构差异**：甲氧基位置（rhamnetin A 环 C-7；isorhamnetin B 环 C-3'），各 1 OMe + 4 OH。
**正离子 EBG 判据**（Figure 2，32 eV / 31 eV）：
- isorhamnetin 产物离子**更少**
- **m/z 302（−CH3·）强度：isorhamnetin 约为 rhamnetin 的 4 倍**
- rhamnetin 中 H2O 与 CO 丢失竞争并占优（多条 CO 链：302→274，299→271→243，167→139/137）
- 环裂解位不同：isorhamnetin 有 rC4,10^A 与 rC1,4^A 两处；rhamnetin 裂解后产生 179（rC1,3^A）/167（rC1,4^A）
- m/z 285（−CH3OH）**仅 isorhamnetin**（B 环邻位甲氧基 ortho 消除）——最强单点判据

**负离子 EBG 判据**（Figure 6）：见 radical-loss.md RL-3（CH4 vs CH3· 强度反转）。

## 规则 IS-3：Kaempferol vs Fisetin（C15H10O6，PI 287）

**结构差异**：kaempferol A 环 1 OH（C-5）、B 环 3 OH（4'-OH）；fisetin A 环 2 OH、B 环 2 OH
（A/B 环 OH 数互换）。**正离子 EBG 判据**（Figure 3，31 eV / 32 eV）：
- **kaempferol 主导离子 m/z 177**（环裂解 rC5,10^B，稳定五元环叔碳正离子），
  且**在更低碰撞能量出现**
- **fisetin 偏好 −46 丢失 → m/z 241**（HCOOH 一步丢失；或 269−CO/259−H2O 途径），
  所有产物离子 ~23 eV 起
- kaempferol 有诊断离子 **m/z 153**（A 环 2 OH 标志），fisetin **无 153**（A 环无双 OH）——
  仅凭 153 有无即可初判
- kaempferol 环裂解产物离子保留 B 环；fisetin 裂解产物离子保留 B 环（rC1,4^B→137/149）
- 碎裂途径：kaempferol 多环裂解 + H2O/CO 链；fisetin 链：287→269(−18)→241(−28)→213(−28)→185(−28)

**判据应用**：出现 153 → kaempferol；241 主导且无 153 → fisetin。

## 规则 IS-4：Chrysin vs Daidzein（C15H10O4，PI 255）

**结构差异**：不同亚类——chrysin 为 flavone（A 环 5,7-二 OH），daidzein 为 isoflavone
（A 环 7-OH，B 环连接在 C-3）。**正离子 EBG 判据**（Figure 4，35 eV / 30 eV）：
- **chrysin 最强峰 m/z 153**（诊断离子，A 环 5,7-二 OH），且比其他峰在更低能量出现
- **daidzein 低能量段有三个产物离子 m/z 199、137、227**（无 153！）
  - m/z 199 = 227−CO（227 = 255−CO，环收缩形成环戊二烯）
  - m/z 137 = 255 rC1,4^A（唯一环裂解）
  - m/z 145 = 237−C6H4O（低强度，电荷远程裂解）
- **独有丢失**：chrysin 有 **C3O2（68 Da）丢失 → m/z 187**（碳亚氧化物，2001 年起在
  flavone 中观察到，机制未解——遇到 68 Da 丢失强烈提示 flavone 类）；daidzein 无
- chrysin 另有 −CH2CO（42）→ 213；−HCOOH（46）→ 209；daidzein 无 46 丢失

**判据应用**：153 主导 → chrysin（flavone）；199/137 主导无 153 → daidzein（isoflavone）。
两者亚类归属（flavone vs isoflavone）本身就是区分点：C 环裂解对两者都极有利，
但 chrysin 的 A 环 rC1,4^A 占绝对主导。

## 规则 IS-4b：Apigenin vs Genistein（C15H10O5，PI 271）

**结构差异**：不同亚类——apigenin 为 flavone（C 环 2,3 双键，B 环连 C-2）；
genistein 为 isoflavone（C 环无 2,3 双键，B 环连 C-3）。**正离子 1,3A⁺ 同为
153.0185 主导**（均 5,7-二 OH A 环）——IS-4 的 "153 vs 199/137" 判别法在此失效
（daidzein 因 A 环无 5-OH 才有 137 主导）。

**判别依据**（Cerrato Table S4/S9 正离子打分碎片，同一 CID 数据源）：
- **genistein 有 [M−2CO+H]⁺ 215.0705（强度 15%）**；apigenin 的 S4 表正离子
  通道**无 [M−2CO+H]⁺**（仅 [M−CO+H]⁺ 243.0664 3%、[M−H₂O−CO+H]⁺ 225.0550 5%、
  1,3A⁺/1,3B⁺/0,2B⁺）——**215 强峰是 isoflavone 专属判别**
- 同族对照：daidzein [M−2CO+H]⁺ 199.0756（18%）——199/215 呈 −16 u 系列
  （[M+H]⁺ − 2CO，随 A 环 5-OH 有无差 16 u）
- apigenin 有 1,3B⁺ 119.0494（17%）/ 0,2B⁺ 121.0286（10%）；genistein S9 表
  无 1,3B⁺ 行——119/121 存在且 215 弱 → flavone 侧

**判据应用**：153 主导 + **215.07 强峰** → genistein（isoflavone）；
153 主导 + 215 缺失或极弱 + 119.05/121.03 出现 → apigenin（flavone）。
强度比可直接对照打分表：实测 I(215)/I(153) ≈ 0.82 与论文 genistein 15/18 = 0.83
吻合，是比绝对强度更稳的证据。

## 规则 IS-5：EBG 判据使用流程（操作步骤）

1. 采集多能量点 MS/MS（0-50 eV 渐变，步进 1 eV）
2. 列出各能量点产物离子 m/z 与相对强度，绘 EBG
3. 定位主导离子及其出现阈值能量 → 与上述三对已表征异构体比对
4. 检查诊断离子（153/167/151）与独有丢失（32/16/68/46/28）交叉验证
5. 输出判定 + 依据（哪个判据区分）

## 精确质量对照（Table A4-A11 中异构体相关产物）

| 异构体对 | 区分产物（实测/理论 m/z，误差 ppm） | 归属 |
|---------|-----------------------------------|------|
| Rhamnetin | 302.0428 / 302.0421（2.3） | −CH3· 后自由基稳定化弱 |
| Isorhamnetin | 302.0429 / 302.0421（2.6）；285.0402 / 285.0394（2.8） | −CH3· 稳定自由基（邻 OH 共轭）；−CH3OH |
| Kaempferol | 177.0185 / 177.0182（1.7）；153.0184 / 153.0182（1.3） | rC5,10^B；rC1,4^A |
| Fisetin | 241.0496 / 241.0495（0.4）；137.0234 / 137.0233（0.7） | −HCOOH 一步；rC1,4^B |
| Chrysin | 153.0183 / 153.0182（0.7）；187.0754 / 187.0754（0.0） | rC1,4^A；−C3O2 |
| Daidzein | 199.0755 / 199.0754（0.5）；137.0234 / 137.0233（0.7） | 227−CO；rC1,4^A |
| Genistein | 215.0705 / 215.0703（0.9）；153.0185 / 153.0182（2.0） | [M−2CO+H]⁺（S9）；1,3A⁺ |
| Apigenin | 153.0185 / 153.0182（2.0）；119.0494 / 119.0492（1.7） | 1,3A⁺；1,3B⁺（无 215 通道） |
