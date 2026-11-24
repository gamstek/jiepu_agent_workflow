# 实验条件（COND 组，皮肤层）

> 皮肤层：全部是论文实验的具体值，**只对本文体系有效**。碎片规则（SKL/SF/SAP/
> OTH 组）与色谱条件无关可跨仪器使用；DDTK 排废时间窗、tR 排序规律、对照品
> 锚点依赖本条件，跨条件时必须重新建立。

## COND-1 UPLC 条件（论文 §2.3.1）

| 参数 | 值 |
|------|-----|
| 仪器 | Waters ACQUITY UPLC（二元泵 + 柱温箱），MassLynx V4.1 |
| 色谱柱 | ACQUITY UPLC BEH Shield RP18，2.1 × 100 mm，1.7 μm |
| 柱温 | 40 °C |
| 流速 | 0.4 mL/min |
| 流动相 | A = 0.1% 甲酸水，B = 乙腈（**ACN，非甲醇**） |
| 梯度 | 0–10 min 2–18% B；10–15 min 18–28% B；15–22 min 28–40% B；22–32 min 40–67% B |
| 进样量 | 2 μL |

## COND-2 MS 条件（论文 §2.3.2）

| 参数 | 值 |
|------|-----|
| 仪器 | Waters ACQUITY SYNAPT G2 Q-TOF，ESI 源 |
| 极性 | 正、负离子模式 |
| 毛细管电压 | 3.0 kV（+）/ 2.5 kV（−） |
| 采样锥孔 | 30 V |
| 提取锥孔 | 3.0 V |
| 源温度 | 120 °C |
| 脱溶剂温度 | 400 °C |
| 锥孔气 | 50 L/h |
| 脱溶剂气 | 700 L/h |
| 采集范围 | 50–1500 Da（centroid） |
| 锁质谱 | leucine-enkephalin 200 pg/mL，10 μL/min：556.2771 [M+H]+ / 554.2615 [M−H]− |

## COND-3 p-HPLC 制备条件（论文 §2.4.1）

| 参数 | 值 |
|------|-----|
| 仪器 | Agilent 1260 Infinity（制备泵 + MWD） |
| 色谱柱 | SymmetryPrep C18，19 × 150 mm，7 μm，室温 |
| 流速 | 10 mL/min |
| 流动相 | A = 0.1% 甲酸水，B = 甲醇 |
| 梯度 | 0–5 min 2% B；5–60 min 2–90% B；60–65 min 90–95% B |
| 检测 | 254 nm |
| 进样量 | 5 mL |
| 馏分 | 前 5 min（2% B）= fraction 0 弃去（单糖/多糖/氨基酸）；其后每 3 min 收 1 个，1–20 号 |

## COND-4 NMR 条件（论文 §2.4.2）

- Bruker AVIII 600 MHz，PABBO 探头，298 K，DMSO-d6
- COSY（cosygpmfqf）：9 kHz 谱宽，2k 点，32 扫/增量，128 增量
- TOCSY（mlevphpp）：100 ms 混合时间，9 kHz，2k，64 扫，128 增量
- HSQC（hsqcetgpsisp2.2）：1.7 ms 演化，f2 9 kHz / f1 36 kHz，32 扫，256 增量
- HMBC（hmbcgpndqf）：f2 9 kHz / f1 36 kHz，128 扫，128 增量

## COND-5 样品制备

- **DDTK 样品**：0.5 g 细粉 + 10 mL 50% 甲醇水，超声 30 min，14,000 rpm 离心
  10 min，0.22 μm 过滤（高浓度）；50% 甲醇水 3 倍/9 倍稀释得中/低浓度
- **MS-NMR COSY 样品**：150 g + 1500 mL 50% 甲醇水浸泡 12 h + 超声 30 min → 旋蒸
  至 2 g 生药/mL → 等体积甲醇除多糖 → 离心 → p-HPLC；馏分 5 mg/10 mL（MS）、
  30 mg/0.5 mL DMSO-d6（NMR）
- 对照品：纯度 ≥ 96%（本文清单见主文 §2.1）
