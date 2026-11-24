# 溯源表（Provenance）

**资源 ID**：cbdv.202503379（Perumal U, Sabareesh V. Chemistry & Biodiversity 2026, 23:e03379.
DOI: https://doi.org/10.1002/cbdv.202503379；PDF 文件：
/root/gamstek/agent/方法/！！！Molecular Structural Features and Tandem Mass Spectral Characteristics of Flavonoids From the Analysis of the LIPID MAPS Database.pdf）
**蒸馏方式**：resource2skill 流程（本地 PDF 全文提取 → f_θ 蒸馏 → 五道质检门），2026-08-18。
**版权**：Wiley 订阅期刊（非开放获取）；内部知识沉淀用途，公开分发需先确认授权。

## 规则 → 来源映射

页码 = PDF 打印页码（期刊页 1-23）。所有规则为**原文原始值**（status: 原始），无 [derived]。

| 规则 | 原文来源 | 页码 | 验证方式 |
|------|---------|------|---------|
| RC-1 1,3A+ 通用 | §3.1.1 正文 + Table 2/3 | p8-9, 10-11 | 原文矩阵（6 亚类除花青素全 ✓） |
| RC-2 0,2A+ 诊断 | §3.1.1 + Figure 8 | p9 | quercetin/taxifolin m/z 165 两例 |
| RC-3 0,2B+/1,3B+ | §3.1.1 + Figure 9a | p9 | luteolin 137/133、kaempferol 121/135；cyanidin 例外 |
| RC-4 1,4B+ | §3.1.1 + Figure 9b | p9 | catechin/dihydrokaempferol 165、eriodictyol 163 |
| RC-5 0,4B+ | §3.1.1 | p9 | naringenin 147（伴失水） |
| RC-6 0,3A+ | §3.1.1 | p9 | 4 花青素 m/z 121 |
| RC-7 B 环裂解 | §3.1.1 + Figure 9c | p10 | naringenin/eriodictyol/taxifolin 179/195 |
| RC-8 Table 2 矩阵 | Table 2 | p10-11 | 原文表全转录 |
| SD-1 Table 3 m/z 表 | Table 3 | p11 | 原文表全转录（6 亚类） |
| SD-2 判定流程 | 由 RC-1~7 组合归纳 | p8-11 | 流程为归纳（方法层）；每步数值均为原文 |
| SD-3 中性丢失强度 | §3.1.1 正文 | p10-11 | flavones CO>H2O 原文明确 |
| GF-1 分子量标尺 | §2 + Figure 2b/c | p3-6 | ~6100/3400/2700/1300/1100/280 统计数 |
| GF-2 O-苷 -162 | §3.2 正文 | p11-12 | 原文明确 hexose 162 |
| GF-3 C-苷糖丢失弱 | §3.2 正文 | p11-12 | 低强度峰原文明确 |
| GF-4 interglycosidic | §3.2 + Table 5 | p12, 14 | 单糖修饰无反例原文明确 |
| GF-5 cross-ring 并存 | §3.2 正文 | p12 | 原文明确 |
| GF-6 Domon&Costello | §3.2 正文 | p12 | 命名体系引用 Domon & Costello 1988 |
| GF-7 糖环定位局限 | §3.2 正文 | p13 | March 2006 例外原文明确 |
| GF-8 负离子优先 | §3.1.1/Conclusion | p8, 18 | 原文明确 |
| GF-9 糖/修饰/二糖命名 | §2.1/2.2 + Figure 3 | p5-6 | 9 单糖、11 修饰基团、7 双糖名全转录 |
| AC-1 [M]+ 前体 | §3.1.1 正文 | p8 | 原文明确（内在电荷） |
| AC-2 0,3A+ 121 | §3.1.1 + Table 3 | p9, 11 | 4 花青素例 |
| AC-3 无 1,3A+ / 0,2B+ 例外 | §3.1.1 + Table 2 | p8-9, 10 | 矩阵 + cyanidin 137 |
| AC-4 花青素速查 | Table 2/3 | p10-11 | 原文表行转录 |
| NI-1 负离子特征 | §3.1.2 | p11 | 原文明确（更高碰撞能） |
| NI-2 丢失清单 | §3.1.2 | p11 | CO/CO2/C2H2O/HCOOH/C3O2 原文列出 |
| NI-3 1,3A- 内酯化 | §3.1.2 | p11 | 连失 CO2 原文明确 |
| NI-4 1,2A- 仅 flavonols | §3.1.2 | p11 | 逆环化路径原文明确 |
| NI-5 Isoflavonoid 正负对比 | Table 4 + 正文 | p13, 10-11 | 原文表全转录 + [1,3A-4]+/[1,3A-30]+ |

## 未收录内容（有意排除）

| 内容 | 原因 |
|------|------|
| §4 生物活性（抗癌/AChE/靶点表 Table 7） | 与解谱无关 |
| §1/§2 生物合成、UV 两带（Figure 6） | 背景知识，不入可执行规则（可在 SKILL.md 背景说明） |
| Table 5 糖基化模式矩阵 | PDF 提取损坏（行列错乱），数值不可靠 |
| Table 6 质谱仪配置表 | 仪器选型参考，非碎裂规则（REF-1，reference-only） |
| Figure 4/5 糖组合矩阵 | 图数据（矩阵），文本提取不完整，未单列 |

## 已知限制

1. **名义质量**：本库全部 m/z 为整数名义质量（综述未给 HRAM 精确质量），
   精确归属必须过 calc_* 工具或 flavonoid-msms
2. **综述性质**：部分谱图数据引自 Ma & Claeys 1997 [27]、Justino 2009 [26]、Fabre 2001 [41]、
   Oliveira 2001 [30] 等文献，非作者系统实测
3. **LIPID MAPS 范围**：200-800 Da 内 6100 黄酮；>800 Da 多聚体、非 LIPID MAPS 结构属外推
4. **花青素糖苷**：综述未给 anthocyanin 糖苷专属 m/z 表，糖部分规则借用 GF-2~GF-6 通则
5. **交叉引用**：原文 ref 104 = Jiang & Gates 2024（flavonoid-msms 源），两库互补；
   1,3A+ 153 ↔ flavonoid-msms DI-1（C7H5O4+）同类裂解，精确质量以 flavonoid-msms 为准
