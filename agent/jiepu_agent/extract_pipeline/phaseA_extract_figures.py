#!/usr/bin/env python3
"""
阶段A: 从 Niessen 书中提取所有 MS/MS 裂解图/质谱示意图

双通道:
  1. 嵌入位图: page.get_images() + get_image_rects() → 按 xref 去重提取
  2. 矢量结构式: get_drawings() 聚类 → 区域渲染裁剪
输出:
  figures/         提取的图片 (PNG)
  manifest.json    每张图的元数据: 页码/区域/来源类型/章节标签
"""
import os
import re
import sys
import json
import hashlib
import argparse
from collections import defaultdict

import pymupdf

# 章节区间 (书页号 → 章节名), 来自目录
SECTIONS = [
    (1, 55, "ch1", "LC-MS技术基础"),
    (55, 71, "ch2", "质谱解析基础"),
    (71, 129, "ch3", "偶电子离子碎裂规律"),
    (129, 351, "ch4", "药物与农药碎裂"),
    (351, 412, "ch5", "鉴定策略"),
]

def section_of(book_page: int) -> str:
    for lo, hi, tag, name in SECTIONS:
        if lo <= book_page <= hi:
            return f"{tag}:{name}"
    return "front:扉页目录"

def grow(r, d):
    return pymupdf.Rect(r.x0 - d, r.y0 - d, r.x1 + d, r.y1 + d)

def cluster_rects(rects, gap=8.0):
    merged = []
    for r in sorted(rects, key=lambda r: (round(r.y0, 1), round(r.x0, 1))):
        placed = False
        for m in merged:
            if m.intersects(r) or grow(m, gap).intersects(grow(r, gap)):
                m |= r
                placed = True
                break
        if not placed:
            merged.append(pymupdf.Rect(r))
    return merged

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf", help="PDF路径")
    ap.add_argument("--out", default="result/extract_pipeline", help="输出目录")
    ap.add_argument("--page-offset", type=int, default=0,
                    help="PDF页号-书页号偏移(默认0=PDF页号即书页号)")
    ap.add_argument("--pages", default=None, help="只处理指定页, 如 '1-20' 或 '5,10,15'")
    args = ap.parse_args()

    out_dir = os.path.abspath(args.out)
    fig_dir = os.path.join(out_dir, "figures")
    os.makedirs(fig_dir, exist_ok=True)

    doc = pymupdf.open(args.pdf)
    total_pages = len(doc)

    # 页面范围
    if args.pages:
        sel = set()
        for part in args.pages.split(","):
            if "-" in part:
                a, b = map(int, part.split("-"))
                sel.update(range(a, b + 1))
            else:
                sel.add(int(part))
        pages = [p - 1 for p in sorted(sel) if 1 <= p <= total_pages]
    else:
        pages = list(range(total_pages))

    manifest = []
    seen_xref = {}          # xref -> 首次出现的页码
    vec_counter = defaultdict(int)

    for pno in pages:
        page = doc[pno]
        book_page = pno + 1 + args.page_offset
        sec = section_of(book_page)
        ptext = page.get_text("text")[:300]

        # ---- 通道1: 嵌入位图 ----
        for img in page.get_images(full=True):
            xref = img[0]
            for r in page.get_image_rects(xref):
                # 忽略极小/贴边装饰
                if r.width < 25 or r.height < 20:
                    continue
                if xref in seen_xref:
                    manifest.append({
                        "file": seen_xref[xref], "page": book_page, "section": sec,
                        "kind": "embedded_image", "xref": xref,
                        "bbox_pt": [round(v, 1) for v in (r.x0, r.y0, r.x1, r.y1)],
                        "dup_of_page": seen_xref[xref].split("_p")[1].split("_")[0],
                    })
                    continue
                try:
                    data = doc.extract_image(xref)
                except Exception:
                    continue
                h = hashlib.md5(data["image"]).hexdigest()[:10]
                fname = f"emb_{xref}_p{book_page}_{data['width']}x{data['height']}_{h}.png"
                fpath = os.path.join(fig_dir, fname)
                with open(fpath, "wb") as f:
                    f.write(data["image"])
                seen_xref[xref] = fname
                manifest.append({
                    "file": fname, "page": book_page, "section": sec,
                    "kind": "embedded_image", "xref": xref,
                    "size_px": [data["width"], data["height"]],
                    "bbox_pt": [round(v, 1) for v in (r.x0, r.y0, r.x1, r.y1)],
                })

        # ---- 通道2: 矢量结构式聚类 ----
        # 排除裁切标记(贴页面边缘的细线)与过小碎片
        rects = [
            d["rect"] for d in page.get_drawings()
            if d["rect"].width > 2 and d["rect"].height > 2
        ]
        if len(rects) >= 5:  # 至少有5个原语才可能是结构式区域
            for c in cluster_rects(rects):
                if c.width < 40 or c.height < 30:
                    continue
                vec_counter[pno] += 1
                fname = f"vec_p{book_page}_{vec_counter[pno]:02d}.png"
                fpath = os.path.join(fig_dir, fname)
                pix = page.get_pixmap(clip=c, matrix=pymupdf.Matrix(3, 3))
                pix.save(fpath)
                manifest.append({
                    "file": fname, "page": book_page, "section": sec,
                    "kind": "vector_cluster", "strokes": len(rects),
                    "bbox_pt": [round(v, 1) for v in (c.x0, c.y0, c.x1, c.y1)],
                })

    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({
            "pdf": args.pdf, "total_pages": total_pages,
            "extracted": len(manifest),
            "figures": manifest,
        }, f, ensure_ascii=False, indent=1)
    n_emb = sum(1 for m in manifest if m["kind"] == "embedded_image")
    n_vec = sum(1 for m in manifest if m["kind"] == "vector_cluster")
    print(f"完成: 页面 {len(pages)} 页, 提取 {len(manifest)} 个图形 "
          f"(位图 {n_emb} + 矢量 {n_vec}) → {fig_dir}")
    print(f"manifest → {os.path.join(out_dir, 'manifest.json')}")

if __name__ == "__main__":
    main()
