#!/usr/bin/env python3
"""
run_pipeline: 正式管线主入口 (四通道提取 + 多方对比)

Stage B: 反色修复 → 图分类 → MolScribe(+递归切分)     输出 ocsr3_results.json
Stage C: Qwen2.5-VL 裂解提取 (修复图)                 输出 vlm3_results.json
Stage D: 多方对比融合 → 结构化裂解数据库               输出 knowledge_database.json

用法:
  python run_pipeline.py --stage B [--limit N] [--device cuda]
  python run_pipeline.py --stage C [--limit N]
  python run_pipeline.py --stage D
  python run_pipeline.py --all
"""
import os, sys, json, argparse, types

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
import pymupdf
from PIL import Image
from rdkit import Chem
from rdkit.Chem import rdMolDescriptors

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from pipeline_common import (fix_inverted, classify_figure, detect_colored_markers,
                             colored_ratio, text_layer_words, extract_mz_annotations,
                             align_markers_to_mz, mz_consensus)
from phaseB2_recursive_split import split_bands, pad_box, CKPT, THRESH, MAX_DEPTH

PDF = os.environ.get("BOOK_PDF", "/root/gamstek/agent/Interpretation of MS-MS Mass Spectra of Drugs and Pesticides - PDF Room.pdf")
PIPE = os.path.join(os.path.dirname(HERE), "result", "extract_pipeline")
FIG_DIR = os.path.join(PIPE, "figures")
FIX_DIR = os.path.join(PIPE, "figures_fixed")
MANIFEST = os.path.join(PIPE, "manifest.json")

# ---------------------------------------------------------------- Stage B
def stage_b(args):
    import torch
    manifest = json.load(open(MANIFEST))["figures"]
    targets = manifest if not args.limit else manifest[:args.limit]
    os.makedirs(FIX_DIR, exist_ok=True)

    # 预扫描: 反色检测 + 分类 (需要 PDF 文本层)
    doc = pymupdf.open(PDF)
    prep = []
    n_inv = 0
    for f in targets:
        src = os.path.join(FIG_DIR, f["file"])
        if not os.path.exists(src):
            continue
        img = Image.open(src).convert("RGB")
        fixed, inverted = fix_inverted(img)
        if inverted:
            n_inv += 1
        dst = os.path.join(FIX_DIR, f["file"])
        if not os.path.exists(dst) or inverted:
            fixed.save(dst)
        # 图题: 页面 FIGURE 块 (bbox 下方最近的 FIGURE 块)
        page = doc[f["page"] - 1]
        rect = pymupdf.Rect(*f["bbox_pt"])
        blocks = page.get_text("blocks")
        caption = ""
        for b in blocks:
            bx0, by0, bx1, by1, txt, *_ = b
            if "FIGURE" in txt.upper() and by0 >= rect.y1 - 5:
                caption = txt.replace("\n", " ").strip()[:200]
                break
        words = text_layer_words(page, rect)
        mz_ann = extract_mz_annotations(words)
        cr = colored_ratio(fixed)
        kind = classify_figure(caption.lower(), fixed, has_mz_annotations=bool(mz_ann), colored_ratio=cr)
        prep.append({"meta": f, "kind": kind, "caption": caption,
                     "mz_annotations": mz_ann, "colored_ratio": cr})
    print(f"[StageB] 目标 {len(prep)} 张 | 反色修复 {n_inv} 张 | "
          f"分类: spectrum={sum(p['kind']=='spectrum' for p in prep)} "
          f"labeled={sum(p['kind']=='labeled' for p in prep)} "
          f"structure={sum(p['kind']=='structure' for p in prep)}")

    from molscribe import MolScribe
    model = MolScribe(CKPT, device=torch.device(args.device))
    print("[MolScribe] 模型就绪")

    results = []
    for i, p in enumerate(prep):
        rec = {"file": p["meta"]["file"], "page": p["meta"]["page"],
               "section": p["meta"]["section"], "kind_gt": p["kind"],
               "inverted": None, "caption": p["caption"],
               "mz_annotations": p["mz_annotations"], "colored_ratio": round(p["colored_ratio"], 4)}
        img = Image.open(os.path.join(FIX_DIR, p["meta"]["file"])).convert("RGB")
        _, inv = fix_inverted(img)
        rec["inverted"] = bool(inv)

        if p["kind"] == "spectrum":
            rec["note"] = "谱图: 跳过 OCSR, 走 VLM 谱图模式"
            results.append(rec)
            continue

        # 单图 MolScribe
        img.save("/tmp/_p.png")
        out = model.predict_image_file("/tmp/_p.png", return_atoms_bonds=True, return_confidence=True)
        conf = out.get("confidence") or 0
        best = {"smiles": out.get("smiles"), "confidence": conf, "leaf": "whole"}
        # 低置信度 -> 递归切分
        if conf <= THRESH:
            queue, leaves = [(img, 0)], []
            while queue:
                cur, depth = queue.pop(0)
                direction, boxes = split_bands(cur)
                if boxes and depth < MAX_DEPTH:
                    for b in boxes:
                        queue.append((cur.crop(pad_box(cur, b)), depth + 1))
                else:
                    leaves.append(cur)
            for li, leaf in enumerate(leaves):
                leaf.save("/tmp/_leaf.png")
                try:
                    o = model.predict_image_file("/tmp/_leaf.png", return_atoms_bonds=True, return_confidence=True)
                    c = o.get("confidence") or 0
                    if c > best["confidence"]:
                        best = {"smiles": o.get("smiles"), "confidence": c, "leaf": f"s{li}"}
                except Exception:
                    pass
            rec["n_leaves"] = len(leaves)

        rec["smiles"] = best["smiles"]; rec["confidence"] = round(best["confidence"], 4)
        rec["leaf"] = best["leaf"]
        mol = Chem.MolFromSmiles(best["smiles"]) if best["smiles"] else None
        if mol:
            rec["rdkit_ok"] = True
            rec["formula"] = rdMolDescriptors.CalcMolFormula(mol)
            rec["mw"] = round(rdMolDescriptors.CalcExactMolWt(mol), 2)
            rec["n_atoms"] = mol.GetNumAtoms()
        results.append(rec)
        if (i + 1) % 50 == 0:
            print(f"  {i+1}/{len(prep)}")

    ok = [r for r in results if r.get("confidence", 0) > THRESH and r.get("rdkit_ok")]
    out = {"threshold": THRESH, "processed": results,
           "stats": {"total": len(results), "high_conf": len(ok),
                     "high_conf_pct": round(100 * len(ok) / max(len(results), 1), 1)}}
    op = os.path.join(PIPE, "ocsr", "ocsr3_results.json")
    os.makedirs(os.path.dirname(op), exist_ok=True)
    json.dump(out, open(op, "w"), ensure_ascii=False, indent=1)
    print(f"[StageB] 完成 → {op} | 高置信 {len(ok)}/{len(results)} ({out['stats']['high_conf_pct']}%)")

# ---------------------------------------------------------------- Stage C
def stage_c(args):
    import torch
    from transformers import Qwen2_5_VLForConditionalGeneration, AutoProcessor
    import time, re
    from phaseC_vlm_extract import PROMPT
    MODEL_DIR = "/root/gamstek/agent/models/Qwen2.5-VL-7B-Instruct"
    manifest = json.load(open(MANIFEST))["figures"]
    targets = manifest if not args.limit else manifest[:args.limit]

    t0 = time.time()
    model = Qwen2_5_VLForConditionalGeneration.from_pretrained(MODEL_DIR, device_map="auto")
    proc = AutoProcessor.from_pretrained(MODEL_DIR)
    print(f"[StageC] VLM 加载 {time.time()-t0:.1f}s | 目标 {len(targets)} 张")

    results = []
    for i, f in enumerate(targets):
        p = os.path.join(FIX_DIR, f["file"])
        if not os.path.exists(p):
            p = os.path.join(FIG_DIR, f["file"])
        t0 = time.time()
        msg = [{"type": "image", "image": p}, {"type": "text", "text": PROMPT}]
        text = proc.apply_chat_template([{"role": "user", "content": msg}], add_generation_prompt=True)
        inp = proc(text=text, images=[p], return_tensors="pt").to("cuda")
        gen = model.generate(**inp, max_new_tokens=768)
        out = proc.batch_decode(gen[:, inp["input_ids"].shape[1]:], skip_special_tokens=True)[0]
        m = re.search(r"```json\s*(\{.*?\})\s*```", out, re.S)
        try:
            j = json.loads(m.group(1) if m else out.strip())
        except Exception:
            j = {"raw": out[:300]}
        rec = {"file": f["file"], "page": f["page"], "section": f["section"],
               "kind": f["kind"], "elapsed": round(time.time() - t0, 1), **j}
        results.append(rec)
        if (i + 1) % 25 == 0:
            print(f"  {i+1}/{len(targets)} ({time.time()-t0:.0f}s/张)")
    op = os.path.join(PIPE, "vlm", "vlm3_results.json")
    os.makedirs(os.path.dirname(op), exist_ok=True)
    json.dump({"processed": results}, open(op, "w"), ensure_ascii=False, indent=1)
    has = [r for r in results if r.get("fragmentation_type") != ["无碎裂信息"]]
    print(f"[StageC] 完成 → {op} | 有碎裂信息 {len(has)}/{len(results)}")

# ---------------------------------------------------------------- Stage D
def stage_d(args):
    import re
    doc = pymupdf.open(PDF)
    manifest = json.load(open(MANIFEST))["figures"]
    ocsr = json.load(open(os.path.join(PIPE, "ocsr", "ocsr3_results.json")))["processed"]
    vlm = json.load(open(os.path.join(PIPE, "vlm", "vlm3_results.json")))["processed"]
    ocsr_by = {r["file"]: r for r in ocsr}
    vlm_by = {r["file"]: r for r in vlm}

    db, book_db = [], []
    for f in manifest:
        page = doc[f["page"] - 1]
        rect = pymupdf.Rect(*f["bbox_pt"])
        words = text_layer_words(page, rect)
        mz_ann = extract_mz_annotations(words)
        # 断裂标记 (修复图)
        img = None
        fp = os.path.join(FIX_DIR, f["file"])
        if os.path.exists(fp):
            img = Image.open(fp).convert("RGB")
        markers, aligned = [], []
        if img is not None:
            markers = detect_colored_markers(img)
            aligned = align_markers_to_mz(markers, words)
        # VLM m/z
        vr = vlm_by.get(f["file"], {})
        vlm_mz = []
        for ion in (vr.get("fragment_ions") or []):
            mz = str(ion.get("mz", "")).strip()
            if mz and mz != "null":
                vlm_mz.append(mz.replace("+*", "+.").replace("+•", "+."))
        # 文本层 m/z 集合 (排除 CH3 等原子标注)
        text_mz = [k for k in mz_ann if re.fullmatch(r"\d{2,4}", k)]
        consensus = mz_consensus(text_mz, vlm_mz)
        # 母体离子: 文本层 "[M+H]+ with m/z XX" 模式
        page_txt = page.get_text("text")
        mh = re.findall(r"\[M(?:\+|−)?H\]\+(?:\s*with)?\s*m/z\s*(\d+)", page_txt)
        o = ocsr_by.get(f["file"], {})
        entry = {
            "file": f["file"], "page": f["page"], "section": f["section"],
            "kind_gt": o.get("kind_gt"),
            "text_layer": {"mz_annotations": mz_ann, "parent_ions_mzh": sorted(set(mh)),
                           "caption": o.get("caption", "")},
            "ocsr": {k: o.get(k) for k in ("smiles", "confidence", "rdkit_ok", "formula", "mw", "leaf", "n_leaves")},
            "vlm": {"fragmentation_type": vr.get("fragmentation_type"),
                    "broken_bonds": vr.get("broken_bonds"),
                    "fragment_ions": vr.get("fragment_ions"),
                    "pathway": vr.get("pathway")},
            "markers": {"n": len(aligned), "aligned": aligned,
                        "marker_mz": [a["mz"] for a in aligned]},
            "cross_validation": {
                "text_mz": text_mz, "vlm_mz": vlm_mz,
                "consensus_mz": consensus,
                "parent_matches": [m for m in consensus if m in [str(x) for x in mh]],
                "score": round(len(consensus) / max(len(text_mz), 1), 2) if text_mz else None,
            },
        }
        db.append(entry)
        # 书级: 每页聚合
        book_db.append({"page": f["page"], "section": f["section"], "mz_annotations": mz_ann})
        if len(db) % 50 == 0:
            print(f"  {len(db)}/{len(manifest)}")

    # 整本书书级文本层 (每页 m/z + 图题)
    book_text = []
    for pno in range(doc.page_count):
        page = doc[pno]
        words = text_layer_words(page)
        mz_ann = extract_mz_annotations(words)
        captions = [b[4].replace("\n", " ").strip()[:150] for b in page.get_text("blocks")
                    if "FIGURE" in b[4].upper()]
        book_text.append({"page": pno + 1, "mz_count": len(mz_ann), "mz": mz_ann, "captions": captions})

    op = os.path.join(PIPE, "knowledge_database.json")
    json.dump({"pages_extracted": len(book_text), "figures": db,
               "book_text_layer": book_text}, open(op, "w"), ensure_ascii=False, indent=1)
    print(f"[StageD] → {op} | 图记录 {len(db)}, 页面 {len(book_text)}")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["B", "C", "D", "all"], required=True)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--device", default="cuda")
    a = ap.parse_args()
    if a.stage in ("B", "all"): stage_b(a)
    if a.stage in ("C", "all"): stage_c(a)
    if a.stage in ("D", "all"): stage_d(a)
    print("PIPELINE DONE")
