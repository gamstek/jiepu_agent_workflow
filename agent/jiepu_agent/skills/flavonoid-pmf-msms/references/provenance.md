# 溯源表（Provenance）

**资源 ID**：talanta.2013.11.025（Zhang JY, Wang ZJ, Zhang Q, Wang F, Ma Q, Lin ZZ, Lu JQ, Qiao YJ.
*Rapid screening and identification of target constituents using full scan-parent ions list-dynamic
exclusion acquisition coupled to diagnostic product ions analysis on a hybrid LTQ-Orbitrap mass
spectrometer*. Talanta 124 (2014) 111-122. DOI: https://doi.org/10.1016/j.talanta.2013.11.025；
PDF 文件：/root/gamstek/agent/方法/！！！母离子列表-Rapid screening and identification of target
constituents using full scan.pdf）
**蒸馏方式**：resource2skill 流程（本地 PDF 全文提取 → f_θ 蒸馏 → 五道质检门），2026-08-18。
**版权**：Elsevier 订阅期刊（非开放获取）；内部知识沉淀用途，公开分发需先确认授权。

## 规则 → 来源映射

页码 = PDF 打印页码（期刊页 111-122，即 PDF p1-12）。status: 原始 = 论文原文数值；
[derived] = 蒸馏时的归纳/可执行化层（数值仍全部来自原文）。

| 规则 | 原文来源 | 页码 | 验证方式 |
|------|---------|------|---------|
| SM-1 母核分子量+取代增量 | §2.4 正文 | p2 | 原文明确（222/224/224，OCH3 +30、OH +16） |
| SM-2 枚举边界 2-7 位/42/32 | §2.4 + §2.9 msi.m | p2-3, p6 | 原文明确（42 分子量 10 重复；PIL 32 离子） |
| SM-3 Table 1 筛表转录 | Table 1 | p3 | 原文表全转录（42 行；10 重复值已标注） |
| FD-1 基峰 -15/-30/-45 | §3.1.1 首段 + Table 2 | p6, p4-5 | 原文明确 + 标准品 3/7/8/9/11/12/13/14 实测 |
| FD-2 12 种丢失清单 | §3.1.1 第二段 | p6 | 原文逐条列出；精确质量对照为 [derived] 换算 |
| FD-3 OH-PMF 基峰 -33/-61 | Table 2 标准品 4/6/10 | p4 | 实测基峰 312.1009/342.1108/326.0796 |
| FD-4 判定流程 | 由 FD-1~3 + SM 归纳 | p6, p3 | 流程为 [derived]；每步数值原文 |
| FR-1 RDA 先于中性丢失 | §3.1.2 | p6 | 原文明确（"strikingly different"、"shortcut"） |
| FR-2 1,4-RDA 221 / 1,3-RDA 181 | §3.1.2 + Table 2 标准品 1/5（表注 c） | p6, p4 | 实测 221.0813/211.0609/181.0501 + 分子式 |
| FR-3 基峰次级丢失 15/28/30/31 | §3.1.2 | p6 | 原文明确 |
| FR-4 互斥路径判定 | §3.1.2/3.1.3 对比 | p6-7 | 判定层 [derived]，数值原文 |
| CR-1 xB+ 221 / yA+ 211 | §3.1.3 + Table 2 标准品 2/15/17/18（表注 d） | p7-8, p4-5 | 实测 221.0812/211.0608/181.0500 + 分子式 |
| CR-2 chalcone 丢失系列 | §3.1.3 | p7 | 原文明确（15/16/18/28/30/31） |
| CR-3 6'-OH 平衡不可分 | §3.1.3 + §3.3 | p7-8 | 原文明确（"difficult to distinguish"） |
| CR-4 三类判定矩阵 | §3.1.1-3.3 | p6-8 | 矩阵 [derived]；行内数值全部原文 |
| IL-1 取代位置不可判定 | §3.3 + Table 4 前言 | p8 | 原文明确（M-羟基-N-甲氧基粒度） |
| IL-2 Table 4 33 类转录 | Table 4 + Figure 6 | p11-12, p11 | 原文表全转录；统计 81/54/28/18 原文 |
| IL-3 可靠性分级（n/△） | §3.3 + Table 3 表注 | p8, p9-11 | 原文明确（28 无 MS/MS、18 非 PMF） |

## 未收录内容（有意排除）

| 内容 | 原因 |
|------|------|
| FS-PIL-DE 采集方法学（§2.5-2.8、§3.2） | 仪器/采集策略，非碎裂规则——保留为背景说明（见下），未单列规则 |
| Table 3 全部 181 行谱图数据 | 鉴定数据（支撑 IL-2 统计），非通用规则；关键规律已抽象进 FD/FR/CR |
| Figure 1 标准品结构图 | 图像数据，文本提取不完整；标准品分子式/质量已在 Table 2 规则中 |
| Figure 3 碎裂路径图 | 图数据，文字已全部规则化（FD-2/FR-2/CR-1） |
| Figure 5 四模式触发数统计 | 采集方法学比较，非解谱规则 |

**FS-PIL-DE 背景（非规则）**：LTQ-Orbitrap 30,000 分辨率（m/z 400 FWHM）、CID 35%、
隔离宽度 2.0 Da、外部校准 <5 ppm、m/z 100-900 正离子；FS-PIL-DE 触发 MS/MS 覆盖
>FS-PIL > FS-DE > FS（PIL 作用大于 DE，DE 对微成分必要）——与 AGENT.md 输入协议
（多碰撞能碎片）不冲突，如需复现采集条件可从 §2.6 提取参数。

## 已知限制

1. **来源单一**：18 标准品（12 flavone + 2 flavanone + 4 chalcone）+ 单样品
   （Citrus reticulata 叶）；flavonoid-msms 无 PMF 类（≤2 取代），本库为 PMF 补位
2. **正离子专属**：全部数据为正离子 ESI-CID；负离子 PMF 规则未覆盖
3. **精确质量来源**：LTQ-Orbitrap 外部校准（论文 §2.6：实测质量与理论质量差 <5 ppm），
   标准品纯度 ≥95%（HPLC-DAD）
4. **Table 2 未给结构名**（PDF 提取丢失 Figure 1 编号对应），标准品具体取代位点
   未知——不影响 DPI 规则（按亚类归纳），影响以标准品作参照物的场景
5. **交叉引用**：flavonoid-glycoside-msms（LIPID MAPS 综述）的 1,3A+/1,4B+ RDA 命名
   与本库 FR-2 同体系；项目 REFLECTION"多甲氧基黄酮解析教训（DBE 陷阱）"、
   "evaluate 工具误判教训"与本库 SM-2/IL-1 纪律直接呼应
