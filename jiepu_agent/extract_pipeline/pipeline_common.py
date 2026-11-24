#!/usr/bin/env python3
"""
pipeline_common: 正式管线公共工具
  - 反色检测/修复 (PDF 位图反色存储问题)
  - 图分类: 谱图 vs 结构式 vs 标注碎裂图
  - 彩色断裂标记检测 (蓝/红/绿)
  - 文本层标注提取 (PDF 原生坐标)
  - 标记↔m/z 坐标对齐
"""
import numpy as np
from PIL import Image, ImageOps
from scipy import ndimage
import re

# ---------------------------------------------------------------- 反色修复
def is_inverted(img, thr=128):
    """灰度中位数 < thr => 反色(黑底)"""
    g = np.array(img.convert("L"))
    return int(np.median(g)) < thr

def fix_inverted(img):
    """若反色则反转, 返回修复图 + 是否修复"""
    if is_inverted(img):
        return ImageOps.invert(img.convert("RGB")), True
    return img.convert("RGB"), False

# ---------------------------------------------------------------- 图分类
SPECTRUM_WORDS = ["spectrum", "spectra", "mass spectrum", "mass spectra", "chromatogram",
                  "ms/ms spectrum", "esi-ms", "ei-ms", "product-ion", "precursor-ion"]

def classify_figure(caption_text, img, has_mz_annotations=False, colored_ratio=0.0):
    """图分类 -> "spectrum" | "labeled" | "structure"
    caption_text: 图题文本(小写); img: PIL 图
    """
    if caption_text and any(w in caption_text for w in SPECTRUM_WORDS):
        return "spectrum"
    if has_mz_annotations and colored_ratio > 0.001:
        return "labeled"
    return "structure"

# ---------------------------------------------------------------- 彩色断裂标记
def detect_colored_markers(img, min_size=30, colors=None):
    """检测彩色断裂标记. 返回 [{color, cx, cy, bbox(x0,y0,x1,y1), npx}] (图像坐标)
    colors: 检测的颜色列表, 默认 蓝/红/绿
    """
    arr = np.array(img.convert("RGB"))
    R, G, B = arr[..., 0].astype(int), arr[..., 1].astype(int), arr[..., 2].astype(int)
    specs = {"blue":  (B > R + 40) & (B > G + 40) & (B > 100),
             "red":   (R > B + 40) & (R > G + 40) & (R > 100),
             "green": (G > R + 40) & (G > B + 40) & (G > 100)}
    out = []
    for color, msk in specs.items():
        if msk.sum() < 50:
            continue
        lab, n = ndimage.label(msk)
        for i in range(1, n + 1):
            ys, xs = np.where(lab == i)
            if len(ys) < min_size:
                continue
            out.append({"color": color, "cx": float(xs.mean()), "cy": float(ys.mean()),
                        "bbox": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())],
                        "npx": int(len(ys))})
    out.sort(key=lambda m: (m["cy"], m["cx"]))
    return out

def colored_ratio(img):
    arr = np.array(img.convert("RGB")).astype(int)
    R, G, B = arr[..., 0], arr[..., 1], arr[..., 2]
    colored = (abs(R - G) > 25) | (abs(G - B) > 25) | (abs(R - B) > 25)
    return float(colored.mean())

# ---------------------------------------------------------------- 文本层
def text_layer_words(page, clip_rect=None):
    """页面区域内的词+中心坐标 [(word, x, y)]"""
    words = page.get_text("words")
    if clip_rect is None:
        return [(w[4], (w[0] + w[2]) / 2, (w[1] + w[3]) / 2) for w in words]
    out = []
    for w in words:
        wx, wy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
        if clip_rect.x0 - 2 < wx < clip_rect.x1 + 2 and clip_rect.y0 - 2 < wy < clip_rect.y1 + 2:
            out.append((w[4], wx, wy))
    return out

MZ_RE = re.compile(r"^\d{2,4}$|^\d{2,4}[+.]?[•*]?$|^m/z\s*\d+$")

def extract_mz_annotations(words):
    """从词列表提取 m/z 标注: {word: (x, y)}"""
    out = {}
    for word, x, y in words:
        w = word.strip()
        if MZ_RE.match(w) and w not in out:
            out[w] = (round(x, 1), round(y, 1))
    return out

def align_markers_to_mz(markers, words, window=25):
    """断裂标记 ↔ m/z 坐标对齐
    返回: [{marker, mz, dx, dy}] 每个标记最近的数字词
    """
    numeric = [w for w in words if any(ch.isdigit() for ch in w[0]) and w[0] not in ("CH3", "H3C", "CH2")]
    aligned = []
    for m in markers:
        best = None
        for word, wx, wy in numeric:
            dx, dy = abs(wx - m["cx"]), abs(wy - m["cy"])
            if dx < window and dy < window:
                d = dx * dx + dy * dy
                if best is None or d < best[0]:
                    best = (d, word, round(dx, 1), round(dy, 1))
        if best:
            aligned.append({"marker": m, "mz": best[1], "dx": best[2], "dy": best[3]})
    return aligned

def mz_consensus(text_mz_set, vlm_mz_set):
    """多方对比: 文本层 m/z 集合 ∩ VLM m/z 集合 -> 共识集合"""
    return sorted(set(text_mz_set) & set(vlm_mz_set))
