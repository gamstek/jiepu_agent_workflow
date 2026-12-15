# 黄酮物质知识图谱

第 3 版按物质知识选取来源。17 个黄酮专用包提供谱图判据、特征离子、实验条件、反例和引用。另有 3 个混合来源按文件、章节或表格行选取，共 20 个来源包，其中 17 个在阶段策略中可参与 S3。分子网络 Skill 的两条芹菜素糖苷个例及其出处通过专门的原文节选补入。

| 来源 | 入库内容 |
| --- | --- |
| 黄酮专用包 | 黄酮及相关亚类、糖苷、花青素、原花青素等用于识别的知识文档 |
| 多酚分类包 | 黄酮类打分表、Cannflavin、适用的采集条件及数值出处 |
| 甘草化学轮廓、异戊烯基黄酮与皂苷两个混合包 | 黄酮骨架、糖苷、异戊烯基取代的诊断和相关实测行 |
| 单独收录的分子网络个例 | *Christia vespertilionis* 叶的两条芹菜素糖苷及综述转引出处 |
| 原项目 Skill 单独维护的内容 | 通用解谱 `msms-decode`、分子网络工作流 `flavonoid-molecular-networking` 和独立三萜皂苷 `glucuronide-saponin-msn` |

混合表里的相关黄酮衍生物按原文保留，包括 coumestan 型的对照数据。候选并列和实验条件保留原有表述。文件与行号的选择见 [入库范围](scope.json)，分类示例见 [LIPID MAPS 的 Glycyrol 条目](https://lipidmaps.org/databases/lmsd/LMPK12090044)。

| 内容 | 数量 |
| --- | ---: |
| 带编号的原始规则章节 | 233 |
| 识别出判据、使用条件或操作指导的无编号章节 | 268 |
| 与同源章节或表格绑定的 Markdown 内容块 | 4,797 |
| 原文表格 | 207 |
| 表格原文数据行 | 1,697 |
| 参考脚本中的黄酮静态数据记录 | 21 |
| 可逐条查询的文献个例 | 4 |

## 图谱如何表达原文

- 完整收录的文件保留原始字节。混合来源只存清单中的原文片段，仍按原始行号定位。查询标注 `source_is_excerpt`，回读原文时可见 `original_ranges`。混合表选取的行仍绑定原表头。
- 黄酮参考脚本按声明名称读取静态数据表。脚本由原项目的 Skill 使用，KG 构建只做静态读取。
- `knowledge_entries` 提供条目目录。`knowledge_members` 保留段落、子章节和表格行的原始归属。`knowledge_fields` 为原文中标注的条件、信号、判据、例外、文献和观测提供字段类型。
- `entry` 返回条目正文、子章节、完整表格行及同行原文。`source_context` 单列上级章节中的声明和同层明确命名的适用条件。每条上下文带来源和归属，适用性由原文确定。按编号查询时，其他编号规则的正文保留在各自条目中。
- 表格保留列名、列的证据类型及原值。可检索原文明确写出的化学式、加合物、m/z、损失和实验方法。未识别为专门字段的正文块仍可在所属条目的 `source_text` 字段读回。
- [正式登记文件](../../../jiepu_agent/macfin/orchestration/kg/scaffold_rule_kg.json)提供已核对规则和关联观测。原试点目录仅供历史回放。当前 7 条已核规则关联 14 组文献观测。图谱按登记内容编译信号索引，执行器按极性、加合物和实测信号匹配。
- 新增规则需绑定唯一的 S3 原文章节，给出实验范围、适用亚型、结构条件、文献来源及反例关系，并选择带电诊断离子或直接丢失通道。每条的 `execution.peak` 指定 `product` 或 `base_product`，`minimum_modifications` 指定同一配平方案内需要同时满足的修饰下限，无要求时填空对象，`caution` 保留判定限制。重建后须对新库运行 `verify`，并核对正例、反例、错极性和跨分支样本。
- `source_extracted` 表示自动抽取的原文。S3 可核对列数对齐的表格中明确的离子式、电荷及丢失组成，原文匹配不等于该条款已通过化学核验。脚本来源只读取图谱中的静态数据，不执行原脚本。
- 列数不一致的原表行保留整行及列数状态，不能按推测的列位置建立数值关联。具体位置见覆盖文件的 `unaligned_original_table_rows`。
- [案例清单](case_registry.json) 为每个个例登记标识、检索别名、证据类型、适用范围和原文行号。案例节点以 `case_evidence` 关联原文知识块。`entry` 返回案例原文和每条引用的精确行段。`entries --kind case --stage S4` 按案例登记的参考阶段检索。

## 亚型比较的条件线索

通道索引 `scaffold_channel_index_version=2` 需配套新版执行器。下列三条仅在正离子 ESI 的 [M+H]⁺ 分支、适用亚型和严格信号相符时提供条件性支持。实验条件未知仍需核对。强度门槛是本地筛选参数，尚未跨仪器标定。来源为 [Cerrato 等的打分表](https://doi.org/10.1016/j.talanta.2019.120573)、[Jia 等的高分辨碎片](https://doi.org/10.1016/j.chroma.2019.460408)、[方高等的离子阱数据](https://doi.org/10.3724/SP.J.1008.2013.01108)与 [Jiang 和 Gates 的表 A6](https://pmc.ncbi.nlm.nih.gov/articles/PMC11596855/)。

| 条款 | 实测要求 | 保留的限制 |
| --- | --- | --- |
| `DI-FLAVONOL-165` | 同支 C8H5O4⁺，不设强峰门槛 | 核对黄酮醇游离 3-OH 及 6/8 位取代。表 S10 的花青素 [M]⁺ 有同质量产物。 |
| `DI-BRING-135` | 同支 C8H7O2⁺ ≥3%，同一黄酮配平方案至少含两个羟基 | B 环 3′,4′ 位置待核验。表 S6 的黄烷酮也有同质量产物。 |
| `DI-ISOFLAVONE-2CO` | 当前前体严格 C2O2 总差量，产物 ≥2% | 核对异黄酮的其他峰。表 A6 的山奈酚可经两次 CO 丢失得到同总差量。名义 56 或片间差量不足。 |

`execution.conditional_only=true` 的条款随命中通道给出正例与反例，不触发单独模型复核，也不授权仅凭离子式通过规则主张。`execution.minimum_relative_intensity_pct` 是含边界的百分数，省略时接受正强度。未达门槛或缺峰时保留已检查条款的编号，省略空分支明细，不排除候选。

## S3 扩展参考检索

构建脚本从 S3 可用的 113 份目录文档编译参考索引。编译器按原文行号拼接章节，保留父标题对极性的限制，识别对齐表格的明确列值，并读取参考脚本中的静态字面量。已核规则仍使用独立的 `scaffold_channels`，扩展检索不授予规则编号或证据 ID。

| 表 | 作用 |
| --- | --- |
| `ion_index`、`loss_index` | 按离子式和有符号电荷、直接丢失组成查找候选。命中后回到同一分支绑定实测峰。 |
| `formula_index` | 分开检索前体式和普通原文提及。普通提及只能触发参考召回。 |
| `subtype_index` | 按登记母核及标题别名定位条款。只有带判别或限制提示的标题允许单靠母核触发。 |
| `condition_index` | 区分原文提及的极性、加合物、能量点、能量范围和要随文附带的使用条件。 |
| `exception_index` | 定位反例、限制标题和段内警告。同行原文随章节保留，可附加的独立反例按同一文档取回。 |
| `section_index`、`reference_documents` | 通过节点 ID 回查来源、行号和引用。存放完整节选、静态检索字段及文档级跳过计数。 |

每次查询先按本谱分支、修饰和设备能力筛选来源，核对磁盘原文与库内节选的 SHA-256，再批量查找可能命中的章节。索引取并集只用于召回。前体式、m/z、加合物、极性、离子电荷、直接丢失和峰 ID 仍按分支核对。竞争关系、可见原文、排序和预算按本次请求计算，不跨谱缓存。

`scanned.sections` 保留旧版的逻辑章节数。`reference_index.loaded_sections` 记录从索引取出的候选节点数，包含脚本记录。`reference_index.candidate_sections` 记录通过极性检查后按加合物组进行动态匹配的章节次数。`condition_hints` 只用于审计，单个 eV 数值与实测值重合不说明条件满足。能量范围单列，未知条件仍待核验。

参考索引独立版本为 `scaffold_reference_index_version=1`。更新来源、阶段策略、`analysis_tools.py` 中的 `CORE_TEMPLATES` 或编译规则后，应重新构建并验证。校验器从图谱原文和节点重新计算每张索引表的内容，逐行比对。旧库缺少该版本时，扩展检索返回 `retrieval_error`，不向请求追加材料。

## S3 参考材料装包

在同一次请求内复用已通过完整解码校验的证据表。短包和完整复核都只追加本次入选的原文、条件、反例和信号核验记录。追加后重新解码，逐字节比对还原的 JSON 与预期内容。校验失败或新增字段可能改变复核表格的选择时，重新编码整个请求。谱图之间、重试之间不复用证据或筛选结果。

未启用填充的分词器每批最多处理 16 条候选，批内相同的完整字符串只计量一次。仍按既有顺序逐条判断预算，去掉已随前文提供的条件后重新计量。最终对完整系统消息和用户消息计量，超限时按逆序撤下整条新增材料及其信号核验记录，保留原有证据。启用填充时沿用逐对计量，避免不同长度的消息相互影响。

## 使用

`skill-knowledge.sqlite` 是当前图谱，`coverage.json` 是覆盖及验证结果。只读查询可用 Python 标准库执行。以下命令在项目根目录运行。

```powershell
$kg = '.aris/implement-stage/skill-knowledge-graph'
$python = '.\jiepu_agent\.venv\Scripts\python.exe'
& $python -X utf8 -B "$kg/query_kg.py" summary
& $python -X utf8 -B "$kg/query_kg.py" entries --kind unnumbered_guidance --stage S3 --limit 10
& $python -X utf8 -B "$kg/query_kg.py" entry GF-3
& $python -X utf8 -B "$kg/query_kg.py" rule GP-5 --raw
& $python -X utf8 -B "$kg/query_kg.py" show 'curated-rule:DI-3' --raw
& $python -X utf8 -B "$kg/query_kg.py" entries --kind case
& $python -X utf8 -B "$kg/query_kg.py" entries --kind case --text 6411
& $python -X utf8 -B "$kg/query_kg.py" search dimalonyl --kind case
& $python -X utf8 -B "$kg/query_kg.py" entry 'case:glycoside-isomers-node-6411'
& $python -X utf8 -B "$kg/query_kg.py" entry 'case:christia-apigenin-apiofuranoside'
& $python -X utf8 -B "$kg/query_kg.py" verify
```

原文有更新时，可以重建至一个新文件。

```powershell
& $python -X utf8 -B "$kg/build_kg.py" --output "$kg/skill-knowledge-next.sqlite"
& $python -X utf8 -B "$kg/query_kg.py" --database "$kg/skill-knowledge-next.sqlite" verify
```

## 已完成的检查

2026-12-14 在 `exp/kg` 上与 `431d0d5` 的扩展检索对照。用项目 CSV 的两条 204060 谱重建事实卡，分别固定活动式 C15H10O4 和 C22H18O11，另回放本机保存的 15 个 S3 前检查点。相同输入先预热，再交替调用新旧 `retrieve_references` 各 11 轮。以下为本机中位数，计入原文哈希校验，不计预算装包、完整请求编码或模型耗时。

| 输入 | 原版耗时 | 索引版耗时 | 原逻辑章节数 | 需动态匹配章节数 | 两版匹配数 |
| --- | ---: | ---: | ---: | ---: | ---: |
| ZGC0119 | 91.8 ms | 13.3 ms | 152 | 35 | 24 |
| ZGC0001 | 102.1 ms | 14.4 ms | 168 | 37 | 18 |
| 15 个历史输入 | 101.1 ms | 14.3 ms | 2,532 | 591 | 326 |

最后一行的耗时按 165 次调用取中位数，章节和匹配按 15 个输入各计一次。17 份输入的排序、原文、条件、信号绑定、原有审计字段和同预算装包结果一致。两张示例谱的材料预算均为 1,600，按 UTF-8 字节估算各选入 1 条，使用本机分词器时分别为 4 和 3 条。以上检查未评估解谱准确率。

120 份完整来源和 18 份来源节选均通过逐字节核对。Cannflavin Table S11 可查，酚酸 Table S12/S13 位于原 Skill。甘草 GP-5 的 12 行相关数据与原表行号一致。通用包正文和执行代码的排除、第 2 版保留片段的字节一致性，以及 GF-3、DI-3 和 FD-3 查询均通过实际检查。[覆盖及检查结果](coverage.json)

两个糖苷异构体的参考阶段为 S4–S6，案例区分论文记录的名义质量和理论精确质量，并保存碰撞能、适用条件及反例。两个芹菜素糖苷保留综述转述的 NMR 确证及来源限制，供人工查阅结构。四条案例均可独立查询。普通 S3 继续通过既有规则及 SM-3 查表入口读取图谱，两路 SQL 结果已与导入前核对一致。
