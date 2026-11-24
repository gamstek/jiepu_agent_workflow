# 溯源表 — flavonoid-hram-diagnostics

## 资源信息

| 字段 | 值 |
|------|----|
| resource_id | jia2019-jca-460408 |
| 标题 | High-throughput mass spectrometry scheme for screening and quantification of flavonoids in antioxidant nutraceuticals |
| 作者 | Wei Jia, Lin Shi, Feng Zhang, James Chang, Xiaogang Chu |
| 期刊 | J. Chromatogr. A 1608 (2019) 460408，DOI: 10.1016/j.chroma.2019.460408 |
| 源文件 | `/root/gamstek/agent/方法/黄酮-High-throughput mass spectrometry scheme for screening and quantification of flavonoids in antioxidant nutraceuticals.pdf` |
| 蒸馏日期 | 2026-08-19（resource2skill） |
| 文本抽取 | `pdftotext -layout`（行号以下表「行号」栏为准，PDF 页码见「页」栏） |

## 范围声明

本 skill 只蒸馏**解谱规则部分**（Table 1/2 数值、糖苷中性丢失、异构判别案例）。
论文其余内容（vDIA 采集方案、DPX 在线提取、CCα/CCβ 验证、定量结果）**未蒸馏**——
属筛查/定量方法学，对解谱无规则价值。

## 规则 → 来源映射

| 规则/条目 | 来源位置 | 状态 |
|-----------|----------|------|
| 27 特征碎片全表（fragment-table.md） | 第 8 页 Table 2（pdftotext 行 400-415） | 原始（验算通过 27/27） |
| 碎片 11 订正 137.02348→137.02332 | 第 8 页 Table 2 vs 第 10 页正文（行 519） | 订正（论文内部不一致，正文值正确） |
| 诊断用途注释（303.04992 黄酮醇、137/127 花青素、135/109 luteolin、153 kaempferol、165 myricetin、145/97 己糖） | 第 7 页 Table 1（行 309-389）+ 第 10 页正文（行 540-543） | 原始 |
| C-糖苷交叉环裂解丢失 90.03114/120.04171/150.05227 | 第 10 页 §3.3（行 522-528） | 原始（验算 ±0.55 mDa 通过） |
| O-糖苷丢失 162.05227/146.05736/132.04171/174.05227 | 第 10 页 §3.3（行 530-534） | 原始（验算通过） |
| 异构判别表（luteolin vs cyanidin chloride） | 第 10 页 §3.3（行 512-521）+ Fig. 6 | 原始（4/4 验算通过） |
| 花青素 [M-Cl]+ 电离规则 | 第 7 页 Table 1（行 334-345） | 原始（由 Table 1 电离模式列归纳） |
| 案例：isoquercetin/hyperoside/guaiaverin | 第 10 页 §3.3（行 540-551） | 原始 |
| 判别流程一般化（≥2 证据才下结论） | — | [derived]（由案例归纳的流程化步骤） |
| 「论文按旧原子量表取值」解释（0.55 mDa 恒定偏差） | 验算记录 | [derived]（偏差恒定 0.55 mDa 为实测事实；旧原子量表为推断性解释） |

## 论文数据错误记录（蒸馏时发现并处理）

| 位置 | 论文值 | 处理 |
|------|--------|------|
| Table 1 puerarin fragment 1 "C22H19O8+ 411.010675" | 计算值应为 411.10744（+96.77 mDa 偏差）且碎片含 C22 多于前体 C21，机制不合理 | **弃用**，未入规则库 |
| Table 1 glycitein fragment 1 "C15H13O4+ 257.07956" | 计算值 257.08084（+1.28 mDa） | 弃用（超出 HRAM 容差） |
| Table 1 ononin fragment 2 "C16H13O4+ 269.08014" | 计算值 269.08084（+0.70 mDa） | 边缘偏差，未采用该碎片 |
| Table 1 genistin fragment 1 "C15H11O5+ 271.05948" | 计算值 271.06010（+0.62 mDa） | 边缘偏差，未采用该碎片 |
| Table 1 genistein fragment 2 "C4H7O2+ 87.04469" | 计算值 87.04406（-0.63 mDa） | 边缘偏差，未采用该碎片 |

Table 1 其余抽查碎片（daidzin 255.06470、astragalin 71.01276、naringin 285.07608、
cyanidin-3-ara 123.04406、ideain 99.04406、myricetin 165.01824、trifolin 127.03897、
tectoridin 267.06464、neochanin 107.04901 等）与计算值偏差 <0.6 mDa，但 Table 1 按
「每化合物仅 2 碎片」设计，碎片级数据本 skill 未整体收录（27 碎片表已覆盖核心值）。

## 边界声明（去重）

| 相邻 skill | 边界 |
|------------|------|
| flavonoid-glycoside-msms（LIPID MAPS 综述） | 该库 m/z 为**名义质量**（整数）层：环裂解命名体系、糖苷碎裂模式、花青素碎裂规律；本库为**精确质量**（5 位小数）层：碎片查询、精确丢失、异构判别。同源不冲突 |
| flavonoid-msms | 该库为苷元类别判据（153/167/151、EBG）；本库为全表查询 + 糖苷 + 异构场景 |
| msms-decode | 通用碎裂理论；本库黄酮专属数值 |
