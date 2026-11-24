# 黄酮糖苷 MS/MS 碎裂规则（本 skill 核心）

**来源**：§2（p3-6）、§3.2（p11-13）、Table 5（p14）、Figure 4/5
**数据**：LIPID MAPS ~2700 糖苷（~1300 MGF / ~1100 DGF / ~280 TGF）
**⚠ 本库 m/z 为名义质量；精确质量核对走 calc_* 工具**

## 规则 GF-1：分子量分类标尺（苷元 vs 几糖苷）

未知 LC-MS/MS 峰先按**分子量**快速分类（LIPID MAPS 统计范围）：

| 类型 | 分子量范围 | 说明 |
|------|-----------|------|
| 苷元 aglycone | 200-800 Da | ~3400 个（flavones/flavonols 1200、flavanones 510、chalcones 500、isoflavonoids 350…） |
| 单糖苷 MGF | ~350-750 Da（多数 ~500） | 糖被酰基修饰时可达 780 |
| 二糖苷 DGF | ~500-800 Da（均值 ~680） | 双糖或两单糖分置 |
| 三糖苷 TGF | >650 Da | ~280 个 |

- **判定用法**：母离子质量 vs 苷元候选质量差 = 162（己糖）/146（鼠李糖）/132（戊糖）
  等 → 先判"苷元 + 几糖"，再判 O-苷/C-苷
- **来源**：p3-6（Figure 2b/c）

## 规则 GF-2：O-糖苷 MGF —— 主导丢失为糖基 -162 Da

- **内容**：O-糖苷单糖苷中，糖基脱落是主要裂解路径；**丢失 162 Da = 己糖**
  （glucose/galactose 等），即 [M+H]+ → 苷元碎片
- **适用**：O-糖苷 MGF；正负离子均适用（负离子更有利，见 GF-8）
- **可执行化**：谱中 [M+H − 162]+ 高强度峰 → 苷元质量 = PI − 162，可用
  `match_neutral_loss(162.0528)` 精确匹配 C6H10O5 后接 `enumerate_formulas` 推苷元分子式
- **来源**：p11-12

## 规则 GF-3：C-糖苷 MGF —— 糖丢失弱

- **内容**：C-糖苷（糖直接接 C-C 键）糖基脱落困难，-162 峰**低强度**（与 O-苷相反）
- **反例**：C-糖苷谱中-162 弱甚至缺失——不能因无-162 而排除糖苷；C-糖苷另有
  cross-ring 裂解途径（见 GF-6）
- **来源**：p11-12

## 规则 GF-4：DGF/TGF —— interglycosidic 键（C-O-C）裂解是主要路径

- **内容**：二糖/三糖苷中，**糖间键（interglycosidic C-O-C）断裂**是主要裂解路径
  （丢失整个双糖/三糖或拆出单糖单元）
- **适用**：含二糖/三糖单元的 DGF/TGF
- **反例**：**仅单糖修饰的 DGF/TGF（两个单糖分别接苷元不同位点）不发生糖间裂解**——
  没有 C-O-C 糖间键可断（Table 5）
- **来源**：p12，Table 5

## 规则 GF-5：DGF/TGF —— cross-ring 裂解与糖间裂解并存

- **内容**：含二糖/三糖的 DGF/TGF 谱中，糖间裂解与 **cross-ring cleavages（糖环内断键）**
  同时发生；C-糖苷以 cross-ring 裂解为主要途径
- **来源**：p12

## 规则 GF-6：Domon & Costello 糖碎片命名（X/Y/Z 与 A/B/C）

- **内容**：糖部分碎片按 Domon & Costello 命名：**X/Y/Z**（含糖苷 O 侧，中性丢失型）
  与 **A/B/C**（糖环电荷型），上标/下标表示糖内断键位置（如 0,2X0 型标记）
- **适用**：糖苷谱的糖碎片归属；引用文献用同一命名（Ferreres 2004、Wojakowska 2013 等）
- **可执行化**：糖碎片 m/z → 按断键位置反推糖类型与连接方式；与 GF-9 二糖命名配合
- **来源**：p12（Domon & Costello 1988 命名体系）

## 规则 GF-7：糖苷 MS/MS 定位糖环的局限（重要反例）

- **内容**：糖基碎裂占主导，**带糖的苷元碎片（0,2A+、1,3B+ 等）罕见** →
  常规 MS/MS 一般**无法判定糖在哪个环**（A/B/C）
- **例外**：March et al. 2006 用正/负双模式 MS/MS + 标准品，成功区分 3-O / 7-O /
  4'-O 糖苷（苷元碎片特征差异）
- **纪律**：没有标准品对照或文献比对时，不得凭常规 MS/MS 声称糖环位置；
  需标"未定位"
- **来源**：p13（March et al. 2006 案例）

## 规则 GF-8：负离子模式对糖苷更有利

- **内容**：糖苷分析**负离子 MS/MS 更有用**（综述结论：糖苷主要靠负离子分析）
- **适用**：所有糖苷类型；正离子谱不能充分解释时切负离子模式
- **来源**：p8, p18

## 规则 GF-9：糖类型/修饰清单与二糖命名（判定糖连接方式）

**9 种单糖**（LIPID MAPS 中出现）：glucose、galactose、xylose、rhamnose、
arabino pyranose、apiose、allose、glucuronide、galacturonide
**糖修饰基团**：malyl、malonyl、coumaryl、coumaroyl、caffeyl、caffeoyl、galloyl、
acetyl、ferulyl、crotonyl、quinoyl、sulfate（分子量升至 ~780 Da）
**糖间连接命名**（双糖名 → 连接方式）：

| 双糖名 | 连接 | 组成 |
|--------|------|------|
| rutinose | Rham α(1→6) Glu | 鼠李糖-葡萄糖 |
| neohesperidose | Rham α(1→2) Glu | 鼠李糖-葡萄糖 |
| robinobiose | Rha(1→6) Gal | 鼠李糖-半乳糖 |
| cellobiose | β(1→4) Glu-Glu | 两葡萄糖 |
| gentiobiose | β(1→6) Glu-Glu | 两葡萄糖 |
| sophorose | β(1→2) Glu-Glu | 两葡萄糖（罕见） |
| sambubiose | Xyl β(1→2) Glu | 木糖-葡萄糖 |

- **可执行化**：丢失质量 → 糖类型判定：162（Hex）、146（deoxyHex，Rha）、132（Pent，Xyl/Ara）
  → 再查 二糖总质量（Hex+deoxyHex=308、2×Hex=324…）匹配双糖名；精确值走 calc_* 工具
- **来源**：p5（单糖/修饰）、p5-6（双糖命名）、Figure 3-5（糖组合矩阵）

## 已知限制

1. **Table 5（糖基化模式矩阵）PDF 提取损坏**：原文表内容不可靠，本库未收录该矩阵，
   糖环组合以 Figure 4/5 + 正文为准
2. 分子量范围为 LIPID MAPS 统计（200-800 Da）；>800 Da 多聚体属外推
3. 本库规则为综述汇总，未逐条经作者实测验证；精确归属必须过精确质量
