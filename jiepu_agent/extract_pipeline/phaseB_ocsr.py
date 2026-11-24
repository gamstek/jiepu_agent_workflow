#!/usr/bin/env python3
"""
阶段B: MolScribe 批量识别结构式 → SMILES + 分子式 (RDKit 校验)

输入: result/extract_pipeline/figures/ + manifest.json
输出: result/extract_pipeline/ocsr/ocsr_results.json
  [{
    "file", "page", "section", "kind",
    "smiles", "formula", "mol_wt", "rdkit_ok",
    "confidence", "scores", "atoms_count", "bonds_count"
  }]
"""
import os
import sys
import types
import json
import argparse
from collections import Counter

# --- 前置: 桩掉 torchtext, 绕过 OpenNMT 2.2.0 的硬依赖 ---
# MolScribe 只用 onmt.modules/decoders/utils, 但 onmt/__init__ 顶层 import
# inputters -> torchtext。安装真 torchtext 会把 torch 降级为 CPU 版, 故用桩。
if "torchtext" not in sys.modules:
    _tt = types.ModuleType("torchtext")
    _td = types.ModuleType("torchtext.data")
    for _n in ("Field", "RawField", "LabelField", "Iterator", "Dataset", "Example"):
        setattr(_td, _n, type(_n, (), {}))
    _td.batch = lambda *a, **k: iter(())
    _tv = types.ModuleType("torchtext.vocab")
    _tv.Vocab = type("Vocab", (), {})
    _tt.data, _tt.vocab = _td, _tv
    sys.modules["torchtext"] = _tt
    sys.modules["torchtext.data"] = _td
    sys.modules["torchtext.vocab"] = _tv

import torch
from rdkit import Chem
from rdkit.Chem import rdMolDescriptors

CKPT = os.environ.get(
    "MOLSCRIBE_CKPT",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "models", "swin_base_char_aux_1m.pth"),
)


def canon_formula(mol) -> str:
    """从 RDKit mol 导出排序后的分子式"""
    return rdMolDescriptors.CalcMolFormula(mol)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pipeline", default="result/extract_pipeline", help="提取流水线输出目录")
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--limit", type=int, default=0, help="只处理前N张(调试用)")
    ap.add_argument("--min-conf", type=float, default=0.0, help="低置信度也写入但标记")
    args = ap.parse_args()

    pipeline_dir = os.path.abspath(args.pipeline)
    fig_dir = os.path.join(pipeline_dir, "figures")
    ocsr_dir = os.path.join(pipeline_dir, "ocsr")
    os.makedirs(ocsr_dir, exist_ok=True)

    with open(os.path.join(pipeline_dir, "manifest.json"), encoding="utf-8") as f:
        manifest = json.load(f)["figures"]

    print(f"[MolScribe] 加载权重: {CKPT}")
    from molscribe import MolScribe
    model = MolScribe(CKPT, device=torch.device(args.device))
    print("[MolScribe] 模型就绪")

    results = []
    n_fail = 0
    n_img = 0
    for item in manifest:
        fpath = os.path.join(fig_dir, item["file"])
        if not os.path.exists(fpath):
            continue
        n_img += 1
        if args.limit and n_img > args.limit:
            break
        rec = {
            "file": item["file"], "page": item["page"],
            "section": item["section"], "kind": item["kind"],
            "smiles": None, "formula": None, "mol_wt": None,
            "rdkit_ok": False, "confidence": None,
            "n_atoms": None, "n_bonds": None, "scores": [],
        }
        try:
            out = model.predict_image_file(fpath, return_atoms_bonds=True,
                                           return_confidence=True)
            rec["smiles"] = out.get("smiles")
            rec["confidence"] = out.get("confidence")
            rec["scores"] = [round(s, 4) for s in (out.get("scores") or [])]
            rec["n_atoms"] = len(out.get("atoms") or [])
            rec["n_bonds"] = len(out.get("bonds") or [])
            if rec["smiles"]:
                mol = Chem.MolFromSmiles(rec["smiles"])
                if mol is not None:
                    rec["rdkit_ok"] = True
                    rec["formula"] = canon_formula(mol)
                    rec["mol_wt"] = round(rdMolDescriptors.CalcExactMolWt(mol), 4)
        except Exception as e:
            rec["error"] = f"{type(e).__name__}: {e}"
            n_fail += 1
        results.append(rec)
        if n_img % 25 == 0:
            print(f"  进度: {n_img}/{len(manifest)}")

    with open(os.path.join(ocsr_dir, "ocsr_results.json"), "w", encoding="utf-8") as f:
        json.dump({"total": len(results), "results": results}, f,
                  ensure_ascii=False, indent=1)

    ok = sum(1 for r in results if r["rdkit_ok"])
    stat = Counter(r["section"].split(":")[0] for r in results if r["rdkit_ok"])
    print(f"完成: 处理 {len(results)} 图, RDKit 有效 SMILES {ok} ({ok/max(len(results),1):.0%})")
    print(f"按章节: {dict(stat)}")
    print(f"失败/异常: {n_fail}")
    print(f"结果 → {os.path.join(ocsr_dir, 'ocsr_results.json')}")


if __name__ == "__main__":
    main()
