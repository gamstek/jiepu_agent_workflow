# 六策略深度结构解析框架（SES 组）

论文把 192 个化合物的解析依据分成六类，Table S1 每个化合物带 a-f 标记——
**解读 Table S1 时先看标记，标记直接告诉你该化合物的确证依据等级**。

## SES-1 六策略与标记（论文 §3.2 + Table S1 表注）

| 标记 | 策略 | 数量 | 确证等级 |
|------|------|------|---------|
| a | 对照品比对（tR + 精确 MS + MS/MS） | 27 | 无疑鉴定（16 黄酮、10 皂苷、1 香豆素） |
| b | MS-NMR COSY 联用 | 29 | 无疑/高置信（含新化合物） |
| c | 极性/色谱保留行为 | 27 | 高置信（异构体糖苷归属） |
| d | 数学/MS 数据计算（生物碱装配） | 31 | 高置信（26 新化合物 + 1 新天然产物） |
| e | 结构装配（皂苷元-糖） | 53 | 高置信 |
| f | 文献比对 | 51 | 暂定（tentative） |

优先级：a > b > c/d/e > f。多个标记（如 a,b,c）表示多策略交叉验证，置信度更高。
† = 新化合物，‡ = 新天然产物。

## SES-2 MS-NMR COSY 联用流程（论文 §2.2.2 + §2.4）

MS 与 NMR 数据通过 **p-HPLC 馏分** 挂钩（同一化合物在两个谱学里都可追踪）：

1. 150 g 药材 + 1500 mL 50% 甲醇水，浸泡 12 h + 超声 30 min，过滤
2. 旋蒸浓缩至 2 g 生药/mL；加等体积甲醇沉淀多糖，14,000 rpm 离心 10 min
3. 上清液 p-HPLC 制备分离（条件见 conditions.md）：**前 5 min 冲洗液 = fraction 0**
   （弃去单糖/多糖/氨基酸强极性干扰）；之后每 3 min 收 1 个馏分，共 20 个（1–20）
4. 每馏分浓缩冻干：**5 mg 溶于 10 mL 50% 甲醇水 → UPLC-Q/TOF MS**；
   **30 mg 溶于 0.5 mL DMSO-d6 → NMR**（600 MHz，COSY/TOCSY/HSQC/HMBC）
5. 把 NMR 化学位移（δ）与 MS 的 tR–m/z 关联：同一个馏分里"同一保留时间的离子"与
   "同一组氢信号"对应同一化合物，逐块拼出结构

**工作示例（化合物 6，2-(4-hydroxyphenyl)succinic acid，C10H10O5）**：
- ¹H NMR：δ 6.99/6.64（2H d, J=8.3, 对位二取代苯）、3.39（1H t, J=7.5, CH）、
  2.92（2H t, J=7.5, CH2）→ 对位取代苯 + –CH–CH2– 骨架
- HMBC：H-7/H2-8 与 δ 171.3 羰基相关 → 两个羧基在 –CH–CH2– 两侧
- ESI-MS：m/z 209.0477 [M−H]⁻（C10H10O5）；MS/MS 165.0576 [M−H−CO2]⁻、
  121.0673、93.0349 [M−H−2CO2−C2H4]⁻ → 两个羧基 + –CH–CH2– 确认
- 结论：2-(4-羟基苯基)琥珀酸（碎片途径见图 3E / SI-02）

## SES-3 极性/保留行为策略（论文 §3.2.3，c 标记）

**基础**：liquiritigenin（flavanone）与 isoliquiritigenin（chalcone）是甘草黄酮两大骨架，
特征碎片 m/z 137.0233（正离子）、135.0088 与 119.0502（负离子）。糖基连接
（Glc、Api、Glc-Api、Glc-Glc 组合）后按三条规律排洗脱序：

1. **liquiritigenin 系先于 isoliquiritigenin 系**（同取代基时 flavanone 先出）
2. **liquiritigenin 糖苷**：7-O-葡萄糖苷 先于 4'-O-葡萄糖苷；同位置 Glc 先于 Api-Glc
3. **isoliquiritigenin 糖苷（相反规则）**：4-O-葡萄糖苷 先于 4'-O-葡萄糖苷；
   同位置 Api-Glc 先于 Glc

**用法**：同 m/z 的糖苷异构体（如 499.0917 的 neo/liquiritin sulfite 对）MS2 相同时，
用保留时间顺序 + 规律判定归属（论文案例：化合物 15/16、17/18、38/40/45/47 系列）。

## SES-4 数学策略（论文 §3.2.4，d 标记）——甘草碱装配

28 个新生物碱：**先鉴定碎片结构 → 再按"母核 + 取代基"装配枚举 → 用其余碎片验证**：

1. 特征碎片 m/z 84.0806（C5H10N⁺，calc. 84.0808，2,3,4,5-四氢吡啶鎓）、
   98.0965（C6H12N⁺，calc. 98.0964，四氢吡啶鎓 + 1 CH2）
2. 羧基证据：250.1433 [M+H−CO2]⁺、204.1370 [M+H−CO2−HCOOH]⁺（两个游离羧基）
3. 母体（如 3-(p-hydroxyphenyl)-2-piperidinopropionic acid 系）来自天然产物
   生物合成途径（苯丙氨酸/哌啶酸途径）
4. 组合枚举候选 → 逐候选核对产物离子一致性 → 唯一匹配者胜出

## SES-5 缩写解码（Table S1 表注，常用）

- **糖**：Glc = 葡萄糖 −162.05；Api = 芹菜糖 −132.04；GluA = 葡糖醛酸 −176.03；
  Rha = 鼠李糖 −146.06；VP = 4-乙烯基苯酚；GluAr = 葡糖醛酸残基
- **甘草碱基团**：PipAG = [2-(2-piperidyl)acetyl]glucoside；PAG = [2-(2-pyrrolidinyl)
  acetyl]glucoside；IAPAG/LGA/LGB/CAPAG/FAPAG = 各类酰化甘草碱糖苷
- **prenyl 相关**：IB = 异丁烯 C4H8 (−56.06)；IP = 异戊二烯 C5H8 (−68.06)；
  MBE = 2-甲基-2-丁烯 C5H10 (−70.08)；ME = 甲基
- **骨架**：L = liquiritigenin；IL = isoliquiritigenin；LG = liquiritin；
  LA = liquiritin apioside；VP 见上；HOD = 4-(hydroxymethyl)oxetane-2,3-diol
  （C-糖环 0,2 裂解丢失，−120.04）；OD = oxetane-2,3-diol（−102.03）
- 完整 100+ 缩写表在 SI-01 第 36-38 页（Table S1 表注）

**教训**：表内碎片标注（如 [M−H−VP]⁻）的缩写全部按此表解码，不要按字面猜
（VP 不是乙烯基吡咯烷酮类，是 4-乙烯基苯酚）。
