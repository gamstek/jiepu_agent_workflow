# 独立联网谱库检索与评测

该入口位于主项目中，独立运行，不修改或调用现有 S1–S6/R 主线。
不调用大模型 API，不需要模型 API Key，也不安装 SIRIUS、MAGMa。
当前实现 MoNA API、本地精确一对一 cosine 匹配、可选 GNPS fastMASST，
以及按已命中 InChIKey 向 PubChem 补全缺失 SMILES。
这不是 Google “无 skills”实验的严格复刻，也没有预设准确率。

## 安装与公开示例

在 `jiepu_agent` 目录运行，建议使用独立 Python 环境（Python 3.10+）：

```powershell
python -m pip install -r requirements-retrieval.txt
python network_spectral_search.py --input examples/network_retrieval/caffeine.json --output-dir result/network/caffeine_01 --relative-cutoff 0.001
python evaluate_network_retrieval.py --run-dir result/network/caffeine_01 --labels examples/network_retrieval/caffeine_labels.csv --output-dir result/network/caffeine_01/evaluation
```

示例来自 Google 包内的公开咖啡因峰表，只用于链路验证，不是独立准确率基准。
该示例部分碎片很弱，因此示例命令使用 0.1% 碎片基峰阈值。
未指定时默认阈值为 1%；过滤过后不足 3 个碎片峰会记录 `invalid_query`，不强行检索。

## 现有测试 CSV

支持现有 `input,smiles,mother_core,...` CSV，检索只解析 `input` 中的谱图元数据和峰表。
原提示词中的指令不会执行，`smiles`、母核、标签和历史答案不会传给在线接口。
旧 `parentmass` 字段的质量含义及 MS 级别须由调用者明确声明：

```powershell
python network_spectral_search.py --input ../batch_测试二_input.csv --ms-level 2 --mass-convention ion_mz --limit 3 --output-dir result/network/test_3_01
python evaluate_network_retrieval.py --run-dir result/network/test_3_01 --labels ../batch_测试二_input.csv --output-dir result/network/test_3_01/evaluation
```

只有确认 `parentmass` 是实测前体离子 m/z 时使用上述选项；不将中性质量当作离子 m/z。
**2026-11-28 核对：当前根目录 `batch_测试二_input.csv` 的 25 条不能统一声明为 ion_mz。**
离线对照标签的质量审计发现：前 15 条与声明的 `[M+H]+` 前体一致；其余 10 条中有 9 条更符合中性质量，
第 23 条 `TCMNPID0238288` 连中性解释也仍有约 20 ppm 冲突。
`--limit 3` 示例只覆盖前面的离子 m/z 记录，不能直接去掉 limit 并把全 25 条当成相同质量约定。
标签只用于输入审计，不能据标签反填理论前体后声称盲测准确率；后 10 条需核对原始采集/导出元数据。
可先使用已导出的无标签前 15 条：

```powershell
python network_spectral_search.py --input ../outputs/network_retrieval/batch_test2_input_audit/measurements_first15.json --output-dir result/network/test2_first15_01
python evaluate_network_retrieval.py --run-dir result/network/test2_first15_01 --labels ../batch_测试二_input.csv --output-dir result/network/test2_first15_01/evaluation
```

输入质量审计保存在 `../outputs/network_retrieval/batch_test2_input_audit/audit.json`，该文件不能作为检索输入。
输入没有加合物时必须补充 `--adduct`，不通过 `CHARGE` 或真实结构猜测。
MGF 可包含多个 MS2 块，MS1 块跳过；JSON 支持单个测量、测量数组或 `{"spectra": [...]}`。
单条 JSON 的字段见 `examples/network_retrieval/caffeine.json`。
同一批不允许重复样品 ID。输入会在第一次联网前完成校验。
查询谱上限 2,000 峰；下载的参考谱可有至多 100,000 峰，再按明确的预处理规则保留最强碎片参与匹配。

## 查询与评分

1. 保存只含测量字段的输入；合并重复 m/z，移除前体及以上峰，按碎片基峰过滤并保留最强峰。
2. MoNA 只接收前体质量窗口；参考谱下载后本地筛选极性、加合物和 MS 级别。
3. 本地用 Hungarian 全局一对一峰匹配计算 intensity-linear cosine。
   容差为 `max(fragment_ppm × query_mz / 1e6, fragment_da)`。
4. 保存谱图对照、匹配峰对、未匹配峰、强度覆盖和参考记录链接。
   覆盖率分母是预处理后的全部碎片峰强度，原始谱与预处理统计另存。
5. 同来源按分数、匹配峰数和前体误差排序；相同完整 InChIKey 或规范化异构 SMILES 聚合，并保留各条参考谱。
   RDKit 可用时校验结构并规范化 SMILES，InChI 可本地转换为 SMILES；不可用时退回明确标识/原始字符串去重，版本信息记录在 manifest。
   缺少任何结构标识的记录仍在 hits 中，但不占结构候选排名。
6. 已命中记录缺 SMILES、但有完整 InChIKey 时，向 PubChem 精确补全并核对同一 Key。
   不按质量搜索 PubChem，不利用标签选候选；可用 `--no-resolve-smiles` 关闭。

默认前体/碎片 10 ppm、碎片绝对窗口 0.002 Da、最少 3 个匹配峰、相似度阈值 0.7。
这些是可调整的运行假设，不是仪器校准、结构确证或正确概率。
本算法不同于主项目的 square-root-intensity greedy cosine，也不同于 Google 包内的纯 Da 窗口；
不能直接把三者分数混合比较。碰撞能和仪器信息用于展示，当前没有强制能量一致性过滤。
只能处理明确的单电荷单体加合物；多电荷、多聚体输入会拒绝。

预测参考谱、混合物谱、加合物或极性未核实的结果只作提示，不能成为直接结构命中候选。
存在反义或无结构的参考记录时，不会自动生成 SMILES。
没有可信命中时返回未命中；碎裂解析仍由原项目承担。

## GNPS（显式开启）

GNPS 会向 UCSD 上传预处理后的前体与 MS2 峰表；MoNA 不上传碎片峰。
如需两个来源：

```powershell
python network_spectral_search.py --input examples/network_retrieval/caffeine.json --output-dir result/network/two_sources_01 --relative-cutoff 0.001 --sources mona gnps --allow-spectrum-upload
```

第一版 GNPS 仅启用 direct search，关闭 analog。返回后重新核对前体、加合物和极性。
GNPS 使用绝对 Da 碎片容差，服务端 cosine 独立保留，不与 MoNA 分数混排。
服务端未报告强度覆盖或峰对时字段为 null，不能从 cosine 推算覆盖率。
外部 API 有限流、维护或网络失败，命令会保存失败及已取得结果。

## 运行产物与失败语义

运行目录包含 `manifest.json`、`results.json`、`candidates.csv`、`report.html`，每谱子目录含：

- `measurement.json`：只含测量字段的原始输入。
- `query.json`：预处理后的查询与哈希。
- `mona.json` / `gnps.json`：候选、完整性、来源与限制。
- `raw/<source>/`：逐次请求条件、原始响应、时间、状态或错误。
- `result.json`：该谱的结果。

已存在 manifest 或 results 的目录拒绝覆盖，重跑使用新目录。
同批次默认在运行目录的 `http_cache` 中复用相同查询的 HTTP 响应，各张谱仍独立计算匹配分数。
可选 `--cache-dir` 跨运行复用 HTTP 响应（默认有效期 24 小时）；每次报告记录缓存命中和原始获取时间。
GNPS 任务创建/轮询不使用本地缓存。

分页/参考谱数/时间预算耗尽和坏记录会标记 `incomplete`；有候选也可以是不完整检索。
网络错误绝不作为 `no_match`。响应被截断时，返回的 Top-K 不保证覆盖全部符合条件记录。
命令退出码：0=所有请求完整处理（可未命中），1=部分/失败/无效查询，2=输入或配置错误。
默认每个来源每张谱 180 秒、单请求 30 秒、最多 500 条参考谱、20 页。
“预算”约束网络阶段；本地匹配和报告写入仍可能增加少量时间。

## 准确率评测

标签支持 JSON 或 CSV，提供 `spectrum_id,smiles` 或完整 `InChIKey`；也支持原测试 CSV 中的 `>compound` ID。
可提供 `reference_group` 列，手工区分 `same_record`、`different_experiment`、`no_reference` 等。
类别不从“有没有命中”倒推。

按来源/分组分别统计 Top-1/5/10、完整检索比例、带候选比例、错误数及平均耗时。
Top-K 按化学结构去重；同时给出忽略立体的连接关系和保留立体的严格结构指标。
不做盐型、质子化或互变异构体标准化。完整 Key 标签只能按 Key 比较，SMILES/InChI 标签由 RDKit 核算。
网络失败、不完整和未命中仍在已处理有标签样品分母内；中断后未处理样品另列清单。
未识别结构不能自动计为正确；有冲突或无效的真实标签会停止评测。
检索 `--top-k` 须至少为 10；部分结果和未完成运行的评测应结合完整性指标阅读。

离线测试：

```powershell
python -m pytest tests/retrieval -q
```

外部接口来源及算法差异见 `macfin/retrieval/SOURCES.md`。

## 首次联调观察（2026-11-28）

公开咖啡因示例在 MoNA 返回 caffeine，6 个预处理碎片峰全部匹配并取得 SMILES。
GNPS 同样取回 caffeine 结构，但其服务端只保留了 2 个匹配峰，因此该次结构注释联调显式使用 `--min-matches 2`；
正式默认仍为 3，不能把两个阈值下的结果混为同一实验。
联调设置过较低的参考谱/注释上限，候选命中与检索不完整会同时出现。

现有测试集前 3 条的联调暴露 MoNA 超时及 HTTP 500，评测将失败留在分母内。
此类小样本结果仅用于检查链路、输入和判分兼容性，不作为正式准确率结论。
客户端已加入有限 GET 重试、同批缓存和原始响应审计，不能保证消除外部服务故障。

独立网页服务和 SIRIUS / MetFrag / MAGMa / 模型综合流程已单独部署，入口与运维说明见 [完整候选核验服务](spectral_service.md)。
