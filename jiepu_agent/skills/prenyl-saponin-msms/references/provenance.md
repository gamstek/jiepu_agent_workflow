# 溯源表（Provenance）

**资源 ID**：chroma.2015.05.006（Qiao X, Song W, Ji S, Wang Q, Guo DA, Ye M. *Separation and
characterization of phenolic compounds and triterpenoid saponins in licorice (Glycyrrhiza uralensis)
using mobile phase-dependent reversed-phase × reversed-phase comprehensive two-dimensional liquid
chromatography coupled with mass spectrometry*. J. Chromatogr. A 1402 (2015) 36-45.
DOI: https://doi.org/10.1016/j.chroma.2015.05.006；PDF 主文：
/root/gamstek/agent/方法/2D-LC-Separation and characterization of phenolic compounds and triterpenoid
saponins in licorice (Glycyrrhiza uralensis).pdf + **补充材料 SI**（同名 -SI.pdf））
**蒸馏方式**：resource2skill 流程（本地 PDF 全文提取 → f_θ 蒸馏 → 五道质检门），2026-08-18。
主文 + SI 双文件同时蒸馏（SI 含正文没有的 MS/MS 碎裂规律段落与 HRMS 表）。
**版权**：Elsevier 订阅期刊（非开放获取）；内部知识沉淀用途，公开分发需先确认授权。

## 规则 → 来源映射

页码 = 期刊页（主文 36-45）；SI = 补充材料（Table/Figure 编号，SI 无页码）。
status: 原始 = 论文原文数值；[derived] = 蒸馏时的归纳/可执行化层（数值仍来自原文）。

| 规则 | 原文来源 | 主文页码 | SI 位置 | 验证方式 |
|------|---------|---------|---------|---------|
| PL-1 prenyl 主丢失 -55/-69 | — | p44 | SI §MS/MS behavior + Figure 6S | 原文明确 + 14（421→352/366）实测 |
| PL-2 重排变体 -56/-68 | — | — | SI §MS/MS behavior | 原文明确 + 17（295）/55（283）实测 |
| PL-3 环化丢失 -86 | — | — | SI §MS/MS behavior | 原文明确 + 17/55（265）实测 |
| PL-4 isoflavone 骨架不裂解 | — | — | SI §MS/MS behavior | 原文明确（40% CE 下 14/17/55） |
| PL-5 多 prenyl 判据 | — | — | SI §MS/MS behavior + Table 1S | 原文明确 + 14 双 prenyl 实测 |
| PL-6 甲氧基先于 prenyl | p43（a 双 -15） | p43 | SI §MS/MS behavior | 原文明确 + a（313→298→283） |
| CM-1 香豆素 -44/-28 诊断 | — | — | SI §MS/MS behavior + Figure 6S | 原文明确（30/13 MS3 实测） |
| CM-2 香豆素丢失顺序 | — | — | SI §MS/MS behavior + Table 2 | 原文明确（13/30 数据） |
| CM-3 prenyl 断裂位置 | — | — | SI §MS/MS behavior | 原文明确（C-2″–C-3″/C-1″–C-2″） |
| SA-1 m/z 351 特征碎片 | §3.3 | p44 | — | 原文明确（"characteristic for licorice saponins"）+ Table 2 g-l |
| SA-2 -176 GluA 残基 | §3.3 + Table 2 | p44 | — | 351 归属原文；-176 观察归纳 [derived] |
| SA-3 -150 Ara/Api | §3.3 | p44 | — | 原文明确（k 777→627，Ara/Api） |
| SA-4 -61/-62 观察特征 | Table 2 | p43 | — | 观察归纳 [derived]，机制未定 |
| FC-1 255 骨架 119/135/153 | — | — | SI §MS/MS behavior + Figure 6S | 原文明确 + 35/48 实测 |
| FC-2 C 环裂解为 flavanone/chalcone 特征 | — | — | SI §MS/MS behavior | 原文明确 |
| FC-3 35/48 MS 不可分 | §3.2（UV λmax） | p40 | — | UV 数据原文（371 vs 276/312） |
| FC-4 高取代 C 环裂解 229 | §3.3 + Table 2 | p44 | — | 原文明确（d/e C 环裂解 + -55） |
| GP-1 双甲氧基 -15×2 | §3.3 | p43 | — | 原文明确（a 313→298→283） |
| GP-2 -110 二羟基苯 | §3.3 + Table 2 | p44 | — | 原文明确（n/t/p/c 实测） |
| GP-3 判定流程 | §2.4-2.5 + §3.3 | p37-38, 43-44 | — | 流程为 [derived]；各步依据原文 |
| GP-4 极性-保留时间辅助 | §3.3 | p44 | — | 原文明确（10-20/25-35 min 分组） |
| GP-5 Table 2/1S 全转录 | Table 2 | p43 | Table 1S | 原文表全转录（21 未知物） |

## 未收录内容（有意排除）

| 内容 | 原因 |
|------|------|
| 2DLC 方法学全套（§2.3-2.6、§3.1-3.2、Table 1、Figure 1-5S） | 色谱分离参数（柱/流动相/梯度/峰容量/正交性），非解谱规则 |
| Figure 6S 谱图图像 | 图数据；其数值规律已全部规则化（PL/CM/FC） |
| 56 个标准品结构列表（Figure 1） | 名称清单，无规则价值（已列 7 个标准品锚点于 GP-5） |
| UV λmax 数据（Figure 4S 等） | 仅 FC-3 的同分异构区分点收录，其余 UV 光谱不入规则 |
| §1 生物活性/引言 | 背景知识 |

## 已知限制

1. **低分辨主体**：Table 2 的 MSn 为 LCQ 离子阱名义质量；精确质量仅 SI Table 1S
   的 21 个化合物（IT-TOF，<3 ppm）——其余 m/z 必须先过 calc_* 复核再断言
2. **负离子专属**：全部数据为 (-)-ESI；正离子行为（尤其皂苷 [M+H]+/[M+Na]+）未覆盖
3. **来源单一**：G. uralensis 单一植物；7 个标准品（14/17/55/30/13/35/48）系统规律，
   21 个未知物为应用（8 个首次报道，tentative 级别）
4. **皂苷部分机制缺口**：-61/-62（SA-4）与部分组合丢失原文未解释，仅作观察特征
5. **交叉引用**：负离子 flavanone/chalcone C 环裂解 ↔ flavonoid-glycoside-msms NI 系；
   isoflavone 正离子规则 ↔ flavonoid-msms（NI-5 isoflavonoid 正负对比）；
   prenyl 规则与两库无重叠（全新内容）
