# 花青素 [M]+ 精确质量与碎裂模式（ESI(+)-QTOF）

## 1. 六种 aglycone [M]+ 精确质量（flavylium 阳离子）

本论文 ESI(+) 中花青素以 **M+（flavylium 阳离子）** 为唯一物种（单电荷，
无 [M+H]+、无 z=2——与负离子 PA 库不同）。aglycone 以 [M−糖]+ 碎片或
in-source 离子出现。

| aglycone | 分子式 | [M]+ calc | 论文 calc 列 | 论文实测带 |
|----------|--------|-----------|--------------|-------------|
| Pelargonidin (Pg) | C₁₅H₁₁O₅⁺ | **271.0606** | 271.0601 | −0.6 mDa |
| Cyanidin (Cy) | C₁₅H₁₁O₆⁺ | **287.0556** | 287.0550 | −0.6 mDa |
| Peonidin (Pn) | C₁₆H₁₃O₆⁺ | **301.0712** | 301.0707 | −0.5 mDa |
| Delphinidin (Dp) | C₁₅H₁₁O₇⁺ | **303.0505** | 303.0499 | −0.6 mDa |
| Petunidin (Pt) | C₁₆H₁₃O₇⁺ | **317.0661** | 317.0656 | −0.5 mDa |
| Malvidin (Mv) | C₁₇H₁₅O₇⁺ | **331.0818** | 331.0812 | −0.6 mDa |

- **常量偏移 −0.6 mDa**：论文 calc 列（旧原子量表）系统性比 calc_exact_mass
  小 ~0.6 mDa（6/6 一致）；规则一律用 calc 值，论文值只作 ±0.6 mDa 印证
- 全部 6 个 aglycone 已在 polyphenol-class-scoring-ms2 名义层通道登记
  （271.0606/287.0553/303.0502/317.0663/331.0812/301.0707）——**判类归 scoring
  库**，本库只收精确质量表 + 碎裂/CCS 层

## 2. 糖与修饰中性丢失（calc 全部验证，0.0-0.04 mDa）

| 丢失 | 组成 | calc | 出现场景 |
|------|------|------|----------|
| hexosyl | C₆H₁₀O₅ | **162.0528** | glc/gal：单糖苷、双糖苷两级丢失 |
| pentosyl | C₅H₈O₄ | **132.0423** | ara/xyl |
| rhamnosyl | C₆H₁₀O₄ | **146.0579** | rutinoside 先丢 rha 部分 |
| acetyl-hexosyl | C₈H₁₂O₆ | **204.0634** | 6″-O-acetyl 葡萄糖（=162.0528+42.0106） |
| coumaroyl-hexosyl | C₁₅H₁₆O₇ | **308.0896** | 6″-p-coumaroyl 葡萄糖（=162.0528+146.0368） |
| caffeoyl-hexosyl | C₁₅H₁₆O₈ | **324.0845** | 6″-caffeoyl 葡萄糖（=162.0528+162.0317） |
| sambubiosyl | C₁₁H₁₈O₉ | **294.0951** | xyl(1→2)glc 二糖（=162.0528+132.0423） |
| acetyl-hex + hex | C₁₄H₂₂O₁₁ | **366.1162** | acetyldiglucoside [M-162-204]+（=204.0634+162.0528） |

**注意**：通配 `match_neutral_loss` 表上限仅 93 Da，162/204/294/308/324/366
全部超出返回空——一律用"前体 − 碎片 = 差值"再对 calc 组成核对。

## 3. 碎裂模式（按糖苷类型，基峰碎片）

| 类型 | 碎片序列 | 说明 |
|------|----------|------|
| 单糖苷（hex/pent/rha） | [M−162]+ / [M−132]+ / [M−146]+ 单基峰 | 只丢一个糖，直接到 aglycone |
| 3,5-双糖苷 | [M−162]+ → [M−162−162]+（基峰=aglycone） | 两级丢失，无其他通道 |
| 3,7-双糖苷 | 同上（MS 与 3,5 全同！） | 与 3,5 区分只靠 CCS/tR（见 ccs 库） |
| 双糖苷（连续二糖） | sophoroside [M−324]+；sambubioside [M−294]+；rutinoside [M−146]+ → [M−146−162]+ | 连二糖整块丢（sophorose 324=162×2）或逐糖丢（rutinose 先丢 rha 146） |
| acetyl 单糖苷 | [M−204]+ 单基峰 | 乙酰不单独丢 |
| acetyl 双糖苷 | [M−162]+ → [M−204]+ → [M−162−204]+（366） | 三通道 |
| coumaroyl 单糖苷 | [M−308]+ 单基峰 | p-coumaroyl；caffeoyl 为 [M−324]+ |
| coumaroyl 双糖苷 | [M−162]+（基峰）→ [M−308]+ → [M−162−308]+ | 5-O-glc 先丢，剩 3-O-acyl 块 |
| in-source aglycone | M+（aglycone 离子） | 标准品 3-O-glc 电离即出 aglycone 峰 |

## 4. RP 洗脱顺序（观测规律，Table 1 tR）

- aglycone 顺序（同糖基下）：**Dp < Cy < Pt < Pg < Pn < Mv** [derived]
- gal < glc（epimer 对，蓝莓专属）；pentosides 晚于 hexosides（8.8-17.7 min
  区 vs 5.5-14 min 区）；酰化更晚：acetyl 14.9-21.2 min、coumaroyl 17.3-26.2 min
- tR 不可跨方法外推（本表为 0.1% 甲酸-乙腈梯度 + C18 的观测值），只作同方法
  内相对顺序参考

## 5. 甲酸酯 artifact（[M−190]+ 未知组）

- 6 个化合物（No. 22/29/33/40/43，+No. 31 部分）出 [M−190]+ 基峰，论文注释
  为**样品前处理甲酸酯产物（formic acid esters, artifacts）**
- [M−190]+ = [M−162−28]+ 疑糖 + 甲酸酯；190.0630 无干净归属——**不作规则**，
  遇 [M−190]+ 优先怀疑前处理 artifact 而非天然修饰
