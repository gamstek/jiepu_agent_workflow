# 测试二 断面存档 2026-08-26（25 条全新化合物）

本目录是"测试二"工作断面的完整状态快照，可完全切换到本断面继续工作。

## 断面内容

| 路径 | 内容 |
|------|------|
| `inputs/batch_测试二_input.csv` | **25 条最终测试输入**（已剔除与历史重复的 4 条 ZGC0079/0367/0388/0446），5 字段全齐 |
| `inputs/jiepu_agent 测试二.docx` | 源文档（表1=自家 ZGC 数据 19 条，表2=TCM-MS2Link 10 条） |
| `memory_snapshot/` | **当前真实 memory 完整快照**（CONVERSATION 3 + EXPERIENCE 5 + FAILURE_CASES 3 + _index） |
| `conversations/` | 历史会话记忆（agent 的 CONVERSATION 记录，与 memory_snapshot 内一致） |

## 数据来源与答案生成链（重要）

- 谱图数据：ZGC 16 条来自 `MS-BART/mist/data/paired_spectra/zgc_train/spec_files/`、3 条来自 `MS-BART/data/custom_raw/`；TCMNPID 10 条来自 `wrx/MIST/data/TCM-MS2Link/ms/`
- 标准答案（smiles/母核/数量/位置）全部经 **PubChem 权威核验**：
  1. docx 的 SMILES → RDKit 规范化（去立体标记）
  2. PubChem REST API 查 CID + IUPAC 名称（29/29 命中）
  3. 从 IUPAC 名解析母核/数量/位置（B 环带撇号、查尔酮 A 环带撇号）
  4. 分子式交叉核对：PubChem formula == RDKit formula（全部一致）
- SMARTS 本地判定仅作交叉校验（29/29 与 PubChem 一致）

## 25 条构成

- ZGC 15 条：0497(查尔酮)/0152(黄酮醇)/0671(黄酮醇)/0101(黄酮6OMe)/0235/0531/0662/0734/0871/0207(异黄酮)/0121/0139/0370/0339(黄烷酮)/0645
- TCMNPID 10 条：0133583(查尔酮)/0000027(genistein)/0031357(quercetin)/0032995/0105921(6-甲基黄酮)/0121195/0122612/0238288/0015216/0073853
- 母核分布：黄酮 11 + 异黄酮 5 + 黄酮醇 4 + 黄烷酮 3 + 查尔酮 2

## 恢复/切换指引

- 恢复记忆 → `memory_snapshot/` 内容拷回 `jiepu_agent/memory/`
- 恢复输入 → `inputs/batch_测试二_input.csv`（batch_msms.py 直接可跑）
- 本断面配套的代码状态 = 最近 3 个 commit（049bee2 修复存档 + 7694bb8 裁决器/web + 本 commit）
- 历史 864 行全量数据在 `batch_archive_20260826/inputs/batch_v5_input.csv`（测试二输入已排除其中 4 条重复）

## 批量运行结果（2026-08-26，nohup）

- `results/results.jsonl`（28 行，25 条最新）+ `results/results.csv` + `results/run2.log`
- **25 条结果：11/25 overall=True（44%），24 ok + 1 error**（TCMNPID0122612 模型空输出）
- 失败分类：母核错 7 条（含 2 条查尔酮→flavanone）、母核/数量对位置错 6 条、error 1 条
- 运行方式：`nohup` 独立进程，`--memory /tmp/mem_测试二`（临时记忆，不碰真实 memory）
- 运行环境：测试期间的 AGENT.md 规则 9 仍是"查表裁决"版（本次修复前的状态）

## 通用判别链重构（2026-08-27，修复后）

根因 4 个：打分表缺 chalcone 类（结构性盲区）、PMF 筛表未前置、确认偏误（弱峰定案）、
judge 无候选集合兜底。修复 = 去表→通用判别链：

1. **AGENT.md 规则 9 重写**：① 分子式筛表枚举（flavone/isoflavone 222、flavonol 238、
   flavanone/chalcone 224、dihydrochalcone 226 + 每 OMe +30）② C 环状态（脱水=饱和；
   RDA=不饱和；CH3 丢失 15/30/45=甲氧基）③ 判别性离子（isoflavone [M−2CO+H]⁺
   199/215/229、flavonol 0,2A⁺ 165.0187、flavone 1,3B⁺ 119.0494、flavanone 0,4B⁺
   147.0444 与 chalcone x/y RDA 221/211 共享）④ flavanone vs chalcone 不可分 → 输出
   候选集合不硬判 ⑤ 强峰审计 + 碎片氧数核对（C7H5O3 = 3 O = 2',4'-diOH 苯甲酰基，
   禁止注释为"A 环单 OH"）⑥ 候选集合兜底
2. **main_multi_agent.py / main_agent.py / batch_msms.py judge prompt** 同步重写为判别链
   版本；polyphenol-class-scoring-ms2 skill 降级为"证据参考库"（非裁决机制）
3. **judge 规则 2 新增候选集合判定**：预测以 "flavanone or chalcone" 形式给出候选集合时，
   标准与任一候选语义一致 → true（flavanone/chalcone 因 2'-OH 环化平衡 MS/MS 确实不可分）

## 验证批次（5 条，`results/验证2_通用判别链/`）

- ZGC0101（nobiletin）：**False → True ✓ 修复**（筛表前置 + 强峰审计生效）
- ZGC0497（查尔酮）：硬判 flavanone → 输出 "flavanone or chalcone" 候选集合（规则④生效）；
  judge 候选集合判定单测通过（母核 true，其余字段确实错故 overall false，符合预期）
- ZGC0207（异黄酮）：仍 False——flavone vs isoflavone 同质量峰 223.0759 二选一，
  2CO 链缺失属 IL-1 诚实但模型过度自信（规则③ 已写 199/215/229 判别链，需再验证）
- 回归：ZGC0152（黄酮醇）、TCMNPID0031357（quercetin）均 True ✓ 无回归

## 待办

- [x] 用 `/tmp/mem_测试二` 临时记忆跑 25 条 batch → 44% 通过率，见上
- [x] 去表→通用判别链重构 + judge 候选集合规则 + 单测验证（2026-08-27）
- [ ] 母核判定器/答案生成器若固化为工具（derive_answers.py），本断面可作回归样例
- [ ] ZGC0207 类（flavone vs isoflavone 同质量峰二选一）补充 2CO 判别链实证后再验证
