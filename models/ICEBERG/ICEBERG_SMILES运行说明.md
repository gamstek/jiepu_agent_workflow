# ICEBERG 模型运行说明：输入 SMILES 预测二级谱图

本文档基于当前服务器环境：

```text
服务器：root@10.180.4.31
项目目录：/root/gamstek/ms-pred
Python 环境：/root/gamstek/ms-pred/.venv/bin/python
ICEBERG 权重：
  /root/gamstek/ms-pred/checkpoints/iceberg/msg_all/gen/best.ckpt
  /root/gamstek/ms-pred/checkpoints/iceberg/msg_all/inten_contr/best.ckpt
```

## 1. 登录服务器

```bash
ssh root@10.180.4.31
```

进入项目目录：

```bash
cd /root/gamstek/ms-pred
```

不需要手动 `conda activate`，直接使用项目里的 Python：

```bash
.venv/bin/python
```

## 2. 确认运行脚本

ICEBERG 从 SMILES 预测二级谱图使用这个脚本：

```text
/root/gamstek/ms-pred/src/ms_pred/iceberg/predict_smis.py
```

注意：这个脚本输入不只是 SMILES，还需要前体 m/z、加合离子、碰撞能量等信息。

## 3. 准备输入和输出目录

建议在项目目录下新建：

```bash
mkdir -p inputs
mkdir -p results/iceberg_smiles
```

输入文件建议放在：

```text
/root/gamstek/ms-pred/inputs/test.tsv
```

输出结果会放在：

```text
/root/gamstek/ms-pred/results/iceberg_smiles/
```

## 4. 输入文件格式

输入文件必须是 tab 分隔的 `.tsv` 文件，第一行必须是表头。

必需列：

```text
spec    smiles    ionization    precursor    collision_energies    instrument
```

字段说明：

```text
spec                 样本 ID，自己命名，建议不要重复
smiles               分子的 SMILES
ionization           加合离子，例如 [M+H]+
precursor            前体离子 m/z
collision_energies   碰撞能量列表，必须写成 [20] 或 [20, 40, 60] 这种格式
instrument           仪器类型，常用 Orbitrap
```

示例文件：

```tsv
spec	smiles	ionization	precursor	collision_energies	instrument
mol_001	CC(C1=CC2=C(C=C1)C3=C(N2)C=CC(=C3)Cl)C(=O)O	[M+H]+	274.0629	[20, 40, 60]	Orbitrap
mol_002	CC(=O)Oc1ccccc1C(=O)O	[M+H]+	181.0495	[20]	Orbitrap   /   Q-TOF
```

重要注意：

```text
1. 必须有表头。
2. 列之间必须是真正的 tab，不要用普通空格。
3. collision_energies 必须是列表格式，例如 [20]，不能只写 20。
4. 如果一个分子写 [20, 40, 60]，会输出 3 个碰撞能量下的预测谱图。
```

常用 ionization：

```text
[M+H]+
[M+Na]+
[M+K]+
[M-H]-
[M+Cl]-
[M+CHO2]-
```

常用 instrument：

```text
Orbitrap
QTOF
IT-FT
Unknown
```

## 5. 运行命令

在服务器上执行：

```bash
cd /root/gamstek/ms-pred

.venv/bin/python src/ms_pred/iceberg/predict_smis.py \
  --gpu \
  --sparse-out \
  --dataset-labels inputs/test.tsv \
  --gen-checkpoint checkpoints/iceberg/msg_all/gen/best.ckpt \
  --inten-checkpoint checkpoints/iceberg/msg_all/inten_contr/best.ckpt \
  --save-dir results/iceberg_smiles \
  --out-name preds.hdf5 \
  --batch-size 32 \
  --num-cpu-workers 8 \
  --num-gpu-workers 1 \
  --sparse-k 100
```

如果不使用 GPU，可以去掉 `--gpu`，并适当调小 batch 和 worker：

```bash
cd /root/gamstek/ms-pred

.venv/bin/python src/ms_pred/iceberg/predict_smis.py \
  --sparse-out \
  --dataset-labels inputs/test.tsv \
  --gen-checkpoint checkpoints/iceberg/msg_all/gen/best.ckpt \
  --inten-checkpoint checkpoints/iceberg/msg_all/inten_contr/best.ckpt \
  --save-dir results/iceberg_smiles \
  --out-name preds.hdf5 \
  --batch-size 8 \
  --num-cpu-workers 4 \
  --sparse-k 100
```

## 6. 输出文件

运行成功后会生成：

```text
/root/gamstek/ms-pred/results/iceberg_smiles/preds.hdf5
/root/gamstek/ms-pred/results/iceberg_smiles/args.yaml
/root/gamstek/ms-pred/results/iceberg_smiles/joint_pred.log
```

文件说明：

```text
preds.hdf5       ICEBERG 预测的二级谱图结果，包含 m/z、intensity 和 fragment 信息
args.yaml        本次运行参数记录
joint_pred.log   运行日志
```

`preds.hdf5` 是 ICEBERG 内部的 PredSpecDB/HDF5 格式，不是普通 CSV 或 MGF。如果后续需要查看峰表，需要再把 HDF5 导出成 CSV、MGF 或 MSP。

## 7. 成功运行时的日志特征

成功时日志中会出现类似内容：

```text
Loaded gen / inten models from checkpoints/iceberg/msg_all/gen/best.ckpt & checkpoints/iceberg/msg_all/inten_contr/best.ckpt
Preparing entries
There are 3 entries to process
Program finished
```

其中 `There are 3 entries to process` 表示实际预测条目数。比如一个分子有 3 个 collision energies，就会生成 3 个预测条目。

## 8. 已修复的 checkpoint 兼容问题

当前服务器使用 PyTorch 2.6，原脚本直接加载 checkpoint 会报：

```text
_pickle.UnpicklingError: Weights only load failed
```

原因是 PyTorch 2.6 把 `torch.load` 的默认行为改成了 `weights_only=True`。

已经在服务器上修改：

```text
/root/gamstek/ms-pred/src/ms_pred/iceberg/predict_smis.py
```

把两个模型加载改成：

```python
inten_model_obj = inten_model.IntenGNN.load_from_checkpoint(inten_checkpoint, weights_only=False)
gen_model_obj = gen_model.FragGNN.load_from_checkpoint(gen_checkpoint, weights_only=False)
```

所以现在可以正常加载本地 ICEBERG checkpoint。

## 9. 常见错误

### Empty list to process

错误：

```text
ValueError: Empty list to process!
```

常见原因：

```text
1. 输入 TSV 没有表头。
2. 文件用空格分隔，不是 tab 分隔。
3. pandas 读取后没有数据行。
4. collision_energies 为空，或写成了无法解析的格式。
```

检查输入文件：

```bash
cd /root/gamstek/ms-pred
sed -n '1,10p' inputs/test.tsv | cat -vet
```

也可以用 pandas 检查：

```bash
cd /root/gamstek/ms-pred
.venv/bin/python - <<'PY'
import pandas as pd
df = pd.read_csv('inputs/test.tsv', sep='\t')
print(df.shape)
print(df.columns.tolist())
print(df.head().to_string())
PY
```

### CUDA lazyInitCUDA warning

如果看到：

```text
Warning: lazyInitCUDA is deprecated
```

这是 warning，不影响结果生成。

## 10. 当前已验证成功的测试

已使用下面输入成功运行：

```tsv
spec	smiles	ionization	precursor	collision_energies	instrument
mol_001	CC(C1=CC2=C(C=C1)C3=C(N2)C=CC(=C3)Cl)C(=O)O	[M+H]+	274.0629	[20, 40, 60]	Orbitrap
```

成功输出：

```text
/root/gamstek/ms-pred/results/iceberg_smiles/preds.hdf5
```

## 11. 将 HDF5 导出为 CSV、MGF 或 MSP

ICEBERG 默认输出是 HDF5 文件：

```text
/root/gamstek/ms-pred/results/iceberg_smiles/preds.hdf5
```

这个文件不是普通文本文件，不能直接用 Excel 或文本编辑器查看峰表。当前服务器已经写好导出脚本：

```text
/root/gamstek/ms-pred/results/process.py
```

导出全部格式：

```bash
cd /root/gamstek/ms-pred

.venv/bin/python results/process.py \
  --input results/iceberg_smiles/preds.hdf5 \
  --formats all
```

运行后会生成：

```text
/root/gamstek/ms-pred/results/iceberg_smiles/preds.csv
/root/gamstek/ms-pred/results/iceberg_smiles/preds.mgf
/root/gamstek/ms-pred/results/iceberg_smiles/preds.msp
```

只导出 CSV：

```bash
.venv/bin/python results/process.py \
  --input results/iceberg_smiles/preds.hdf5 \
  --formats csv
```

自定义输出目录和文件名前缀：

```bash
.venv/bin/python results/process.py \
  --input results/iceberg_smiles/preds.hdf5 \
  --out-dir results/iceberg_smiles/export \
  --prefix my_preds \
  --formats csv mgf msp
```

CSV 文件中每一行是一个峰，主要字段包括：

```text
spectrum_id          谱图 ID
name                 ICEBERG 输出中的谱图名称
smiles               分子 SMILES
adduct               加合离子
collision_energy     碰撞能量
peak_rank            峰序号
mz                   峰 m/z
intensity            ICEBERG 输出强度
```

## 12. ICEBERG 输出 intensity 的含义和归一化

当前导出的 `intensity` 是 ICEBERG 模型预测出来的相对强度值，不是在导出 CSV/MGF/MSP 时重新归一化得到的。

当前 checkpoint 的 intensity 模型使用：

```text
loss_fn: cosine
output activation: Sigmoid
```

因此输出强度通常在 `0 ~ 1` 范围内，但最大峰不一定等于 `1`。例如某张谱图最大峰可能是：

```text
228.057449    0.57359886
```

也就是说，ICEBERG 原始输出不是严格的 `max intensity = 1` 格式。

如果后续需要最大峰归一化为 1，可以对每张谱图单独处理：

```text
normalized_intensity = intensity / max(intensity)
```

如果需要最大峰归一化为 100：

```text
normalized_intensity_100 = intensity / max(intensity) * 100
```

这种 max-normalization 只改变整体尺度，不改变峰之间的相对排序。

## 13. 后续做光谱熵相似度比较的注意事项

如果后续使用输出谱图计算光谱熵相似度，归一化方式会影响结果，但影响取决于具体相似度函数的实现。

很多光谱熵相似度实现会先把强度转换为概率分布：

```text
p_i = intensity_i / sum(intensity)
```

如果相似度函数内部已经做了这种 sum-normalization，那么输入强度整体乘以一个常数通常不会改变结果。例如 `0 ~ 1`、`0 ~ 100`、或整体放大 100 倍，一般等价。

但是以下操作会改变峰之间的相对比例，因此会影响光谱熵相似度：

```text
sqrt(intensity)
log(intensity)
只保留 top-k 峰
去除低强度峰
合并相近 m/z 峰时使用 sum 或 max
不同谱图使用不同归一化流程
```

建议比较相似度前固定一套统一流程，例如：

```text
1. 合并 m/z 接近的峰
2. 去除低强度峰或保留固定 top-k 峰
3. 对每张谱图做统一归一化
4. 再计算 spectral entropy similarity
```

如果实验谱图和 ICEBERG 预测谱图混合比较，建议两者使用完全一致的后处理流程。不要一部分谱图用原始 intensity，一部分谱图用 max=100 或 sqrt 处理后的 intensity 混合比较。

对于光谱熵相似度，最关键的是最终强度分布一致。推荐至少在计算前对每张谱图做：

```text
sum_intensity = intensity / sum(intensity)
```

如果使用的光谱熵函数内部已经自动做 sum-normalization，则不需要重复做；但仍然要统一峰合并、去噪、top-k 等前处理步骤。
