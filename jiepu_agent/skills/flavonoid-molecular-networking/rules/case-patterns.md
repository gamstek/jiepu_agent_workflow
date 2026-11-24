# 案例模式库（Table 1/2 提炼）

案例数据为综述引用（二次文献），此处提炼**可复用的策略模式**，不是化合物级规则。

## 1. 植物-家族-技术-发现映射（Table 1 全量摘录）

| 植物 | 部位 | 技术 | 注释的黄酮分子家族 | 主要发现 |
|------|------|------|---------------------|----------|
| Adenocalymma imperatoris-maximilianii | 不同溶剂提取物 | CLMN | 单/双/三-O-糖苷 + C-糖苷黄酮（63 个糖缀合物） | 快速同步去重复化；首次报道该属异戊烯基衍生物 |
| Moringa oleifera | 叶 | CLMN + NAP + DEREPLICATOR + MS2LDA + MolNetEnhancer | 多样黄酮指纹 | 亚结构揭示 → 注释覆盖广 |
| Equisetum arvense | 全株 | CLMN + MolNetEnhancer | 黄酮苷元、O-甲基黄酮、黄酮-O-糖苷、异黄酮-O-糖苷、酰化异黄酮糖苷、黄酮醇苷元/糖苷、查尔酮衍生物 | 化学谱覆盖扩展，黄酮为主要代谢物 |
| Litchi（荔枝 pulp） | 果肉 | CLMN + NMR | 黄酮醇-O-糖苷簇、原花青素簇（11 黄酮糖苷 + 9 原花青素） | 6 个新化合物（含 (epi)afzelechin 单元原花青素三聚体、槲皮素/山奈酚/异鼠李素/杨梅素糖苷）首次报道 |
| Casearia arborea | 叶 | CLMN + NMR | 黄酮醇-3-O-糖苷分子家族 | 首次鉴定该家族；增加该属化学分类学数据 |
| Beta vulgaris | — | FBMN | C-糖苷黄酮异构体 | 两个新酰化衍生物：tetrahydroxy monomethoxy flavone-O-feruloyl hexosyl hexoside、acacetin-C-malonyl hexoside-O-pentoside |
| Ginkgo biloba | 叶/叶提取物 | FBMN + 双离子化 MS/MS | p-香豆酰化黄酮醇糖苷 | 70 化合物高精度注释；**构型异构体区分成功**；构建色依赖化学分类学色谱图（化学指纹 ↔ 色谱轮廓直接连接） |
| Glycyrrhiza uralensis | 根/茎/叶/种子 | FBMN + 谱匹配 + MS2LDA + 标准品 | 黄酮-C-糖苷及酰化衍生物 | **1301 化合物快速表征**；3 个 C-糖苷经 NMR 确证 |
| Brassica juncea（两个品种） | 叶 | FBMN + 多变量分析 | 黄酮醇（槲皮素/山奈酚/异鼠李素苷元衍生物） | 首个两品种比较代谢谱，45 个黄酮注释 |
| Crataegus pinnatifida（山楂） | 果 | CLMN + MolNetEnhancer | 黄酮醇-O-糖苷、酰化黄酮醇-O-糖苷、花青素-O-糖苷 | 74 个化合物（含 3 个 quercetagetin 衍生物、5 个槲皮素/山奈酚衍生物、6 个原花青素）首次鉴定 |
| Christia vespertilionis | 叶 | CLMN | 60 代谢物（20 黄酮） | MS-targeted isolation 确证 2 个新 apigenin-6-C-β-glucoside 衍生物（见 annotation-guidance.md 第 4 节） |
| Vicia tenuifolia | 花/果/干草药 | FBMN + NAP | 黄酮糖苷 | 去重复化 + 半定量；主要循环代谢物识别 |
| Morinda lucida | — | FBMN + BMN | 环烯醚萜 + 黄酮 | 16 个潜在抗线虫活性化合物；loganic acid、kaempferol-3-O-rutinoside 为功效贡献者 |
| Pueraria lobata vs P. thomsonii | 根 | FBMN | 异黄酮（activity-oriented） | 化学与活性导向的两物种异黄酮差异表征 |

## 2. 可复用策略模式（提炼）

**P1：家族复杂度 → 技术档位**
- 单/双/三-O-糖苷 + C-糖苷混合的复杂糖缀合物集：CLMN 即可快速全貌（Adenocalymma 63 个）——糖缀合物碎裂规则性强，谱聚类效果好
- 需要异构体级区分（C-糖苷异构体、构型异构体）：必须 FBMN（Beta vulgaris、Ginkgo）
- 深度化学谱覆盖：CLMN/FBMN + MolNetEnhancer 层次化（Equisetum、山楂）

**P2：覆盖面追求 → 全工具链组合**
- Moringa/甘草模式：MN 核心 + NAP（传播）+ MS2LDA（亚结构）+ MolNetEnhancer（分层）+ DEREPLICATOR（排除已知类）全组合 → 注释数量级提升（甘草 1301 个）。代价：亚结构级结论为主，需标准品/NMR 抽检兜底

**P3：新化合物确证 → MN + NMR 定向分离**
- Litchi/Casearia/Christia 模式：网络定位新簇 → 定向分离 → NMR 确证 → 回链网络。产出"确证级"结论与化学分类学数据

**P4：活性导向 → BMN**
- Morinda 模式：活性分数映射网络（节点大小=活性）→ 快速圈定潜在活性物 → 定向研究

**P5：种间/样品间比较 → FBMN + 多元统计**
- Brassica 品种比较、Pueraria 物种差异、Vicia 部位比较：FBMN 特征表本身含相对定量 → 直接接多变量分析（PCA/OPLS-DA 类）或半定量排序

**P6：药代动力学 → 循环代谢物追踪**
- Vicia 案例的延伸用途：FBMN 识别进入循环的主要代谢物（MN 作为草药药代研究的效率工具）

## 3. 模式适用判断清单

```
目标：快速概览某植物黄酮组成 → P1 CLMN 档
目标：全面注释 + 新亚结构 → P2 全工具链
目标：确证新化合物 → P3 MS-targeted isolation + NMR
目标：找活性成分 → P4 BMN
目标：种间/品种差异 → P5 FBMN + 多元统计
目标：药效代谢物追踪 → P6（FBMN 半定量）
```

（案例行数据均来自综述 Table 1/2 引文；引用细节见 references/provenance.md 来源映射。）
