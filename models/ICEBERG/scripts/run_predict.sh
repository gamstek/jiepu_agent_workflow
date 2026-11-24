#!/bin/bash
# ============================================================
# ICEBERG 谱图预测（SMILES → MS/MS 谱图）
# 用法：
#   bash scripts/run_predict.sh <input.tsv> [输出目录]
#
# 输入文件格式（tab 分隔，必须带表头）：
#   spec    smiles    ionization    precursor    collision_energies    instrument
#   mol_001 CC(=O)O   [M+H]+        61.0284      [20, 40, 60]          Orbitrap
#
# 输出：
#   <输出目录>/preds.hdf5    ICEBERG 原始预测（HDF5）
#   <输出目录>/preds.csv     峰表 CSV
#   <输出目录>/preds.mgf     峰表 MGF
#   <输出目录>/preds.msp     峰表 MSP
# ============================================================
set -e

# 项目根目录（脚本位于 <root>/scripts/ 下）
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

INPUT="${1:?用法: bash scripts/run_predict.sh <input.tsv> [输出目录]}"
OUTPUT_DIR="${2:-$ROOT/data/output}"

# Python 解释器（优先用项目自带的 .venv，其次系统 python）
PYTHON="${ICEBERG_PYTHON:-$ROOT/.venv/bin/python}"
if [ ! -x "$PYTHON" ]; then
    PYTHON="$(command -v python3 || command -v python)"
fi

GEN_CKPT="$ROOT/checkpoints/iceberg/msg_all/gen/best.ckpt"
INTEN_CKPT="$ROOT/checkpoints/iceberg/msg_all/inten_contr/best.ckpt"

mkdir -p "$OUTPUT_DIR"

echo "== ICEBERG 谱图预测 =="
echo "Python: $PYTHON"
echo "输入:   $INPUT"
echo "输出:   $OUTPUT_DIR"
echo "权重:   $GEN_CKPT"
echo "        $INTEN_CKPT"
echo ""

# 是否使用 GPU（默认自动检测）
USE_GPU=""
if [ "${ICEBERG_CPU:-0}" != "1" ] && "$PYTHON" -c "import torch; exit(0 if torch.cuda.is_available() else 1)" 2>/dev/null; then
    USE_GPU="--gpu"
    echo "[检测到 GPU，使用 GPU 推理]"
else
    echo "[使用 CPU 推理]"
fi

# Step 1: ICEBERG 推理（SMILES → HDF5 谱图）
echo ""
echo "== Step 1: SMILES -> HDF5 谱图 =="
cd "$ROOT"
PYTHONPATH="$ROOT/src:$PYTHONPATH" "$PYTHON" scripts/predict_smis.py \
    --sparse-out \
    $USE_GPU \
    --dataset-labels "$INPUT" \
    --gen-checkpoint "$GEN_CKPT" \
    --inten-checkpoint "$INTEN_CKPT" \
    --save-dir "$OUTPUT_DIR" \
    --out-name preds.hdf5 \
    --batch-size "${ICEBERG_BATCH_SIZE:-32}" \
    --num-cpu-workers "${ICEBERG_NUM_CPU_WORKERS:-8}" \
    --sparse-k "${ICEBERG_SPARSE_K:-100}"

# Step 2: 导出 HDF5 -> CSV/MGF/MSP
echo ""
echo "== Step 2: HDF5 -> CSV/MGF/MSP =="
PYTHONPATH="$ROOT/src:$PYTHONPATH" "$PYTHON" scripts/export_hdf5.py \
    --input "$OUTPUT_DIR/preds.hdf5" \
    --out-dir "$OUTPUT_DIR" \
    --formats csv mgf msp

echo ""
echo "== 完成 =="
echo "结果在: $OUTPUT_DIR"
echo "  - preds.hdf5 : ICEBERG 原始预测"
echo "  - preds.csv  : 峰表 CSV"
echo "  - preds.mgf  : 峰表 MGF"
echo "  - preds.msp  : 峰表 MSP"
