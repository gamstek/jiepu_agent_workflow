#!/usr/bin/env python3
"""
阶段B-2: 低置信度图的递归切分再识别

对 ocsr_results.json 中 confidence<=0.3 的图, 用行/列投影递归切分:
  - 行条带>=2 -> 按行切; 否则列条带>=2 -> 按列切
  - 叶子块跑 MolScribe; confidence>0.3 则收下
  - 深度上限 2 层 (最多 ~4 个叶子)

输入: result/extract_pipeline/{manifest.json, ocsr/ocsr_results.json}
输出: result/extract_pipeline/ocsr/ocsr2_results.json
"""
import os
import sys
import types
import json
import argparse
from collections import Counter

# --- torchtext stub (OpenNMT 2.2.0 硬依赖) ---
if "torchtext" not in sys.modules:
    _tt = types.ModuleType("torchtext"); _td = types.ModuleType("torchtext.data")
    for _n in ("Field", "RawField", "LabelField", "Iterator", "Dataset", "Example"):
        setattr(_td, _n, type(_n, (), {}))
    _td.batch = lambda *a, **k: iter(())
    _tv = types.ModuleType("torchtext.vocab"); _tv.Vocab = type("Vocab", (), {})
    _tt.data, _tt.vocab = _td, _tv
    sys.modules["torchtext"] = _tt; sys.modules["torchtext.data"] = _td; sys.modules["torchtext.vocab"] = _tv

import numpy as np
from PIL import Image
import torch
from rdkit import Chem
from rdkit.Chem import rdMolDescriptors

CKPT = os.environ.get("MOLSCRIBE_CKPT",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "models", "swin_base_char_aux_1m.pth"))
THRESH = 0.3
MAX_DEPTH = 2
MIN_BAND = 28      # 条带最小高/宽 (px)
MIN_PRIM = 4       # 非白像素阈值

def proj_bands(v, min_gap=5, min_len=MIN_BAND):
    """一维投影 -> 内容条带列表 [(start,end), ...]"""
    out, start = [], None
    for i in range(len(v)):
        if v[i] > MIN_PRIM and start is None:
            start = i
        elif v[i] <= MIN_PRIM and start is not None:
            if i - start >= min_len:
                out.append((start, i))
            start = None
    if start is not None and len(v) - start >= min_len:
        out.append((start, len(v)))
    return out

def split_bands(im):
    """返回 (方向, [(y0,y1,x0,x1)...]) 或 None"""
    g = np.array(im.convert("L"))
    nonwhite = (g < 220).astype(int)
    rows = proj_bands(nonwhite.sum(axis=1))
    if len(rows) >= 2:
        return "row", [(a, b, 0, g.shape[1]) for a, b in rows]
    cols = proj_bands(nonwhite.sum(axis=0))
    if len(cols) >= 2:
        return "col", [(0, g.shape[0], a, b) for a, b in cols]
    return None, []

def pad_box(im, box, frac=0.06):
    W, H = im.size
    y0, y1, x0, x1 = box
    dy, dx = (y1-y0)*frac, (x1-x0)*frac
    return (max(0, int(x0-dx)), max(0, int(y0-dy)),
            min(W, int(x1+dx)), min(H, int(y1+dy)))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pipeline", default="result/extract_pipeline")
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--save-crops", action="store_true")
    args = ap.parse_args()

    pd = os.path.abspath(args.pipeline)
    fig_dir = os.path.join(pd, "figures")
    ocsr1 = json.load(open(os.path.join(pd, "ocsr/ocsr_results.json")))
    crops_dir = os.path.join(pd, "ocsr/crops") if args.save_crops else None

    print(f"[MolScribe] 加载权重: {CKPT}")
    from molscribe import MolScribe
    model = MolScribe(CKPT, device=torch.device(args.device))
    print("[MolScribe] 模型就绪")

    targets = [r for r in ocsr1["results"]
               if (r["confidence"] or 0) <= THRESH and r["kind"] == "embedded_image"]
    if args.limit:
        targets = targets[:args.limit]
    print(f"待切分: {len(targets)} 张 (confidence<={THRESH})")

    crops_out = []
    for i, r in enumerate(targets):
        fpath = os.path.join(fig_dir, r["file"])
        if not os.path.exists(fpath):
            continue
        im = Image.open(fpath).convert("RGB")
        queue = [(im, 0)]
        leaves = []
        while queue:
            cur, depth = queue.pop(0)
            direction, boxes = split_bands(cur)
            if boxes and depth < MAX_DEPTH:
                for b in boxes:
                    queue.append((cur.crop(pad_box(cur, b)), depth + 1))
            else:
                leaves.append(cur)
        # 叶子识别
        best = None
        for li, leaf in enumerate(leaves):
            try:
                leaf.save("/tmp/_leaf.png")
                out = model.predict_image_file("/tmp/_leaf.png",
                                               return_atoms_bonds=True, return_confidence=True)
                conf = out.get("confidence") or 0
                if crops_dir and conf > THRESH:
                    cp = os.path.join(crops_dir, r["file"].replace(".png", f"_s{li}.png"))
                    os.makedirs(crops_dir, exist_ok=True)
                    leaf.save(cp)
                    crops_out.append(cp)
                if best is None or conf > best["confidence"]:
                    best = {"confidence": conf, "smiles": out.get("smiles"),
                            "scores": [round(s, 4) for s in (out.get("scores") or [])],
                            "n_atoms": len(out.get("atoms") or []),
                            "n_bonds": len(out.get("bonds") or []), "leaf": li}
            except Exception as e:
                pass
        rec = dict(r)
        if best and best["confidence"] > THRESH:
            rec["smiles2"] = best["smiles"]
            rec["conf2"] = best["confidence"]
            rec["leaf_count"] = len(leaves)
            mol = Chem.MolFromSmiles(best["smiles"]) if best["smiles"] else None
            if mol:
                rec["rdkit_ok2"] = True
                rec["formula2"] = rdMolDescriptors.CalcMolFormula(mol)
                rec["mol_wt2"] = round(rdMolDescriptors.CalcExactMolWt(mol), 4)
        rec["n_leaves"] = len(leaves)
        crops_out.append(rec)
        if (i + 1) % 25 == 0:
            print(f"  进度 {i+1}/{len(targets)}")

    improved = [c for c in crops_out if isinstance(c, dict) and c.get("conf2", 0) > THRESH]
    print(f"完成: 切分 {len(crops_out)} 张, 提升为高置信度 {len(improved)} 张 "
          f"({len(improved)/max(len(crops_out),1):.0%})")
    json.dump({"threshold": THRESH, "max_depth": MAX_DEPTH,
               "processed": crops_out}, open(os.path.join(pd, "ocsr/ocsr2_results.json"), "w"),
              ensure_ascii=False, indent=1)
    print(f"结果 → {os.path.join(pd, 'ocsr/ocsr2_results.json')}")

if __name__ == "__main__":
    main()
