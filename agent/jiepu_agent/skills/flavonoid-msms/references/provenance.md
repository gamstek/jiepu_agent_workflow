# 溯源表（Provenance）

**资源 ID**：molecules-29-05246（Jiang C, Gates PJ. Molecules 2024, 29, 5246.
DOI: https://doi.org/10.3390/molecules29225246；PDF 文件：/root/gamstek/agent/方法/molecules-29-05246.pdf）
**蒸馏方式**：resource2skill 流程（采集 pdftotext 全文 → f_θ 蒸馏 → 五道质检门），2026-08-17。

## 规则 → 来源映射

| 规则 | 原文来源 | 页码* | 验证方式 |
|------|---------|-------|---------|
| DI-1 m/z 153 | §2.1 正文 + Table 2 + Table 3 | p4-5 | Table A5/A6/A8 精确质量（0.7-2.6 ppm） |
| DI-2 m/z 167 | §2.1 正文 + Table 2 | p4 | Table A4（167.0343，2.4 ppm） |
| DI-3 m/z 151 | §2.1 正文 + Table 2 | p4-5 | Table A4（151.0393，2.0 ppm） |
| DI-4 组合判据 | §2.1 结论段 | p5 | 30 化合物一致性 |
| NL-1 丢失决定因素 | §2.1 正文 | p3 | 30 化合物统计 |
| NL-2 正离子丢失表 | Table 1 | p3 | 原文表格 |
| NL-3 负离子丢失表 | Table 4 | p10 | 原文表格 |
| NL-4 同亚类规则 | §2.3 正文 | p9 | genkwanin/diosmetin 等例 |
| NL-5 30 化合物丢失谱 | Table A2 / Table A3 | p19-20 | 原文附录表 |
| NL-6 异构体对丢失差异 | Table A2/A3 对比 | p19-20 | 原文数据 |
| RL-1 CH3· 丢失 | §2.4 + Table A4/A5/A10/A11 | p11, 23 | 精确质量 2.3-4.3 ppm |
| RL-2 CH4 丢失条件 | §2.4 正文 | p11-12 | kaempferide 反例 + Table A3 |
| RL-3 竞争强度判据 | §2.4 + Figure 5/6 + Scheme 7/8 | p14-17 | EBG 数据（15 eV / 20 eV 阈值） |
| RL-4 CH3OH ortho 消除 | §2.2.1 + Scheme 2 | p6, 8 | 285.0394（2.8 ppm）+ kaempferide 同机制 |
| IS-2 Rhamnetin/Isorhamnetin | §2.2.1 + Figure 2 | p5-6 | m/z 302 强度 4 倍差 |
| IS-3 Kaempferol/Fisetin | §2.2.2 + Figure 3 | p6-8 | m/z 177 vs 241 判据 |
| IS-4 Chrysin/Daidzein | §2.2.3 + Figure 4 | p8-9 | C3O2 68 Da 丢失（187.0754，0.0 ppm） |
| IS-5 EBG 使用流程 | §2.2 引言 | p5 | 方法归纳 |
| AC-1/2/3 采集参数 | §3 Materials and Methods | p17 | 原文段落 + Figure 2/3/4 图例 |

*页码为 PDF 打印页码（期刊页 1-25）；MDPI 排版稿正文从 p1 开始。

## 已知限制

1. **30 种黄酮范围**：所有规则仅对论文 30 种苷元有效；糖苷、多聚体等未覆盖，
   外推需标注
2. **CH4 丢失条件**（RL-2）为 2 个正例 + 1 个反例归纳，机制为提议（1,5-氢迁移），
   非量子化学验证
3. **m/z 302 4 倍强度差**（IS-2）：来自图视觉判读（"almost four times"），
   未给出数值化定量表
4. **C3O2 丢失机制**：原文明确"无机制提出"，本文献仅作为观察事实收录
5. **正离子 CH4 丢失**：原文未报道（仅负离子）——本库不加正离子 CH4 规则
