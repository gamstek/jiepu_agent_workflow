# ICEBERG 谱图预测（SMILES → MS/MS 谱图）

本目录是从完整 `ms-pred` 项目中整理出的 **ICEBERG 模型最小推理环境**，仅保留「输入 SMILES → 预测二级质谱谱图」所需的内容，不含训练、结构解析、其它模型（GLACIER/MARASON/SCARF 等）相关代码。

## 目录结构

```
ICEBERG/
├── scripts/
│   ├── run_predict.sh          # 主入口：SMILES 批量预测 + 导出 MGF/CSV/MSP
│   ├── predict_smis.py         # ICEBERG 推理脚本（SMILES → HDF5）
│   └── export_hdf5.py          # HDF5 → CSV/MGF/MSP 导出
├── src/ms_pred/
│   ├── common/                 # 公共工具（MassSpec/PredSpecDB/化学工具等）
│   ├── nn_utils/               # 神经网络工具（DGL 图模块等）
│   ├── magma/                  # 碎片化工具
│   └── iceberg/                # ICEBERG 模型（gen/inten/joint/dag_data）
├── checkpoints/iceberg/msg_all/
│   ├── gen/best.ckpt           # 碎片生成模型权重（40M）
│   └── inten_contr/best.ckpt   # 强度预测模型权重（39M）
├── data/
│   ├── example_input.tsv       # 示例输入
│   └── output/                 # 预测结果（自动生成）
├── requirements.txt
└── README.md
```

## 依赖

### Python 环境

需要 Python 3.12 + CUDA 12.4。核心第三方库（详见 `requirements.txt`）：

- **torch** 2.6.0+cu124
- **dgl** 2.5.0+cu124（图神经网络）
- **torch-scatter** 2.1.2（scatter 操作）
- **pygmtools** 0.6.0（图匹配）
- **pytorch-lightning** 2.6.5
- **rdkit** 2025.3.6
- **numpy** 2.5.2、**pandas** 3.0.5、**h5py** 3.16.0 等

> 推荐复用原项目已配好的环境：
> ```bash
> ln -sfn /root/gamstek/ms-pred/.venv .venv
> ```
> 或参考 `requirements.txt` 自行创建（注意 torch/dgl/torch-scatter 需匹配 CUDA 版本）。

### 权重

已包含在 `checkpoints/iceberg/msg_all/` 下（gen + inten 两个模型，共约 79M）。

## 使用方法

### 1. 准备输入文件

输入是 **tab 分隔**的 `.tsv` 文件，**必须带表头**，必需列：

```
spec    smiles    ionization    precursor    collision_energies    instrument
```

| 字段 | 说明 | 示例 |
|------|------|------|
| spec | 样本 ID（唯一） | `mol_001` |
| smiles | 分子 SMILES | `CC(=O)O` |
| ionization | 加合离子 | `[M+H]+`、`[M-H]-`、`[M+Na]+` |
| precursor | 前体离子 m/z | `61.0284` |
| collision_energies | 碰撞能量列表 | `[20, 40, 60]` |
| instrument | 仪器类型 | `Orbitrap`、`QTOF` |

示例（`data/example_input.tsv`）：

```tsv
spec	smiles	ionization	precursor	collision_energies	instrument
mol_001	CC(=O)O	[M+H]+	61.0284	[20, 40]	Orbitrap
mol_002	CCCC	[M+H]+	59.0491	[20]	Orbitrap
```

> 注意：
> 1. 列之间必须是真正的 tab，不是空格。
> 2. `collision_energies` 必须是列表格式（如 `[20]`、`[20, 40, 60]`），不能只写 `20`。
> 3. 一个分子写多个碰撞能量会输出多张谱图。

### 2. 运行预测

```bash
bash scripts/run_predict.sh <input.tsv> [输出目录]
```

示例：

```bash
bash scripts/run_predict.sh data/example_input.tsv data/output
```

### 3. 查看结果

```
data/output/
├── preds.hdf5     # ICEBERG 原始预测（HDF5 格式）
├── preds.csv      # 峰表 CSV
├── preds.mgf      # 峰表 MGF
├── preds.msp      # 峰表 MSP
├── args.yaml      # 运行参数记录
└── joint_pred.log # 运行日志
```

MGF 示例：

```
BEGIN IONS
TITLE=pred_mol_001|ikey QTBSBXVTEAMEQO-UHFFFAOYSA-N|CE20
SMILES=CC(=O)O
ION=[M+H]+
COLLISION_ENERGY=20
61.028404 0.11556917
43.017841 0.035680551
...
END IONS
```

## 环境变量

| 变量 | 默认 | 说明 |
|------|------|------|
| `ICEBERG_PYTHON` | `./.venv/bin/python` | Python 解释器路径 |
| `ICEBERG_CPU` | `0` | 设为 `1` 强制 CPU 推理（默认自动检测 GPU） |
| `ICEBERG_BATCH_SIZE` | `32` | 批大小 |
| `ICEBERG_NUM_CPU_WORKERS` | `8` | CPU worker 数 |
| `ICEBERG_SPARSE_K` | `100` | 每个谱图保留的峰数 |

## 常见问题

- **`Weights only load failed`**：`predict_smis.py` 已改为 `load_from_checkpoint(..., weights_only=False)`，兼容 PyTorch 2.6。
- **`Empty list to process`**：检查输入 TSV 是否有表头、是否 tab 分隔、`collision_energies` 是否为列表格式。
- **CUDA lazyInitCUDA warning**：无害警告，可忽略。
- **与 MS-BART 环境冲突**：ICEBERG 用 numpy 2.x、pytorch-lightning 2.x，而 MS-BART 用 numpy 1.x、pytorch-lightning 1.x，两者**不能共用一个环境**，需分别创建。

## 与其它模型的区别

| 对比项 | ICEBERG | MS-BART | CFM-ID |
|--------|---------|---------|--------|
| 推理引擎 | Python + GPU（torch + dgl） | Python + GPU（torch） | Docker C++ 二进制 |
| 输入 | SMILES + 前体 m/z + 加合物 + 碰撞能量 | .ms/.json 谱图 | SMILES |
| 输出 | 谱图（HDF5/MGF/CSV/MSP） | 分子结构（SMILES） | 谱图（log/MGF） |
| GNN 库 | dgl + torch-scatter + pygmtools | 无 | 无 |
