"""谱图文件解析:mgf(完整)与 mzML(lxml 最小实现)。

统一输出 SpectrumDoc,由 ms1/ms2 峰列表组成(峰 = m/z + intensity)。
mzML 支持:spectrum 的 m/z 数组(MS:1000514)与强度数组(MS:1000515),
二进制编码 MS:1000516(32-bit) 或 MS:1000517(64-bit),
压缩 MS:1002746(zlib) 或 MS:1002312(no compression)。
"""
from __future__ import annotations

import re
import zlib
import base64
import struct
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


@dataclass
class Peak:
    mz: float
    intensity: float


@dataclass
class SpectrumDoc:
    source: str = ""
    scan_title: str = ""
    ms1: Optional[List[Peak]] = None
    ms2: List[Peak] = field(default_factory=list)
    parse_warnings: List[str] = field(default_factory=list)

    @property
    def n_peaks(self) -> int:
        return len(self.ms2)

    def to_dict(self) -> dict:
        def pk(p: Peak):
            return {"mz": round(p.mz, 4), "intensity": float(p.intensity)}

        return {
            "source": self.source,
            "scan_title": self.scan_title,
            "ms1": [pk(p) for p in self.ms1] if self.ms1 else None,
            "ms2": [pk(p) for p in self.ms2],
            "parse_warnings": self.parse_warnings,
            "n_peaks": self.n_peaks,
        }


# --------------------------------------------------------------------------- #
# MGF
# --------------------------------------------------------------------------- #
_MGF_TITLE_RE = re.compile(r"^TITLE\s*=\s*(.+)$", re.IGNORECASE)
_PEPMASS_RE = re.compile(r"^PEPMASS\s*=\s*([0-9.]+)", re.IGNORECASE)
_MSLEVEL_RE = re.compile(r"^MSLEVEL\s*=\s*(\d+)", re.IGNORECASE)
_CHARGE_RE = re.compile(r"^CHARGE\s*=\s*(.+)$", re.IGNORECASE)


def _is_mgf(data: bytes) -> bool:
    head = data[:4096].decode("utf-8", "replace").upper()
    return "BEGIN IONS" in head


def parse_mgf(text: str, source: str = "") -> SpectrumDoc:
    doc = SpectrumDoc(source=source)
    blocks = re.split(r"(?im)^BEGIN IONS\s*$", text)
    if len(blocks) == 1:
        # 无 BEGIN IONS(直接粘贴的文本/裸峰表):整段作为一个块
        blocks = [text]
    else:
        blocks = blocks[1:]
    current_scan: Optional[int] = None
    for block in blocks:
        # end at END IONS
        block = re.split(r"(?im)^END IONS\s*$", block)[0]
        title = None
        pepmass = None
        mslevel = None
        charge = None
        peaks: List[Peak] = []
        in_peaks = False
        for raw in block.splitlines():
            line = raw.strip()
            if not line:
                continue
            mt = _MGF_TITLE_RE.match(line)
            if mt:
                title = mt.group(1).strip()
                continue
            mp = _PEPMASS_RE.match(line)
            if mp:
                pepmass = float(mp.group(1))
                continue
            ml = _MSLEVEL_RE.match(line)
            if ml:
                mslevel = int(ml.group(1))
                continue
            mc = _CHARGE_RE.match(line)
            if mc:
                charge = mc.group(1).strip()
                continue
            if re.match(r"^[A-Z][A-Z0-9_]*\s*=", line):
                # 其它 header(如 RTINSECONDS 等)
                continue
            # 峰对: "m/z intensity"
            parts = line.split()
            if len(parts) >= 2:
                try:
                    mz = float(parts[0])
                    it = float(parts[1])
                except ValueError:
                    continue
                peaks.append(Peak(mz, it))
        if not peaks:
            continue
        lvl = mslevel if mslevel is not None else (1 if pepmass is not None else 2)
        if current_scan is None:
            current_scan = 1
        if lvl == 1:
            if doc.ms1 is None:
                doc.ms1 = peaks
        else:
            if not doc.scan_title and title:
                doc.scan_title = title
            doc.ms2.extend(peaks)
    if doc.ms1 is None:
        doc.ms1 = None
    if not doc.scan_title:
        doc.scan_title = source
    return doc


# --------------------------------------------------------------------------- #
# mzML (minimal)
# --------------------------------------------------------------------------- #
_MZ_ARRAY = "MS:1000514"
_INT_ARRAY = "MS:1000515"
_FLOAT32 = "MS:1000516"
_FLOAT64 = "MS:1000517"
_ZLIB = "MS:1002746"
_ZLIB2 = "MS:1002746"
_NO_COMPRESS = "MS:1002312"


def _cv_params(el) -> dict:
    """Return {accession:value} for cvParam under an element (list-agnostic)."""
    out = {}
    if el is None:
        return out
    kids = list(el)
    for c in kids:
        acc = c.get("accession")
        if acc:
            out[acc] = c.get("value")
    return out


def parse_mzml(data: bytes, source: str = "") -> SpectrumDoc:
    import xml.etree.ElementTree as ET

    root = ET.fromstring(data)
    ns = "{http://psi.hupo.org/ms/mzml}"
    doc = SpectrumDoc(source=source)
    spectrum_list = root.find(f".//{ns}spectrumList")
    if spectrum_list is None:
        raise ValueError("mzML 中缺少 spectrumList")
    for spec in spectrum_list.findall(f"{ns}spectrum"):
        params = _cv_params(spec)
        ms_level = int(params.get("MS:1000511", "2"))
        # gather arrays
        arrays = {}
        for arr in spec.findall(f"{ns}binaryDataArrayList/{ns}binaryDataArray"):
            arr_params = _cv_params(arr)
            kind = None
            if "MS:1000514" in arr_params:
                kind = "MS:1000514"
            elif "MS:1000515" in arr_params:
                kind = "MS:1000515"
            if not kind:
                continue
            arrays[kind] = _read_bin_array_v2(arr)
        # better: use cvParam accessions found earlier
        mzs = arrays.get(_MZ_ARRAY) or arrays.get("MS:1000514")
        ints = arrays.get(_INT_ARRAY) or arrays.get("MS:1000515")
        if not mzs or not ints:
            continue
        peaks = [Peak(float(a), float(b)) for a, b in zip(mzs, ints)]
        if ms_level == 1:
            if doc.ms1 is None:
                doc.ms1 = peaks
        else:
            doc.ms2.extend(peaks)
        if mzs and not doc.scan_title:
            doc.scan_title = source
    if not doc.scan_title:
        doc.scan_title = source
    return doc


def _read_bin_array_v2(arr) -> List[float]:
    """Read a binaryDataArray: find its binary child, decode, decompress."""
    precision = 32
    compressed = False
    binary_text = None
    kids = list(arr)
    arr_cv = _cv_params(arr)
    if arr_cv.get("MS:1000516") is not None:
        precision = 32
    if arr_cv.get("MS:1000517") is not None:
        precision = 64
    for sub in kids:
        if sub.tag.endswith("binary"):
            binary_text = sub.text
            for c2 in list(sub):
                if c2.get("accession") in (_ZLIB, _ZLIB2):
                    compressed = True
        if sub.tag.endswith("cvParam"):
            if sub.get("accession") in (_ZLIB, _ZLIB2):
                compressed = True
    if binary_text is None:
        return []
    try:
        raw = base64.b64decode(binary_text.strip())
    except Exception:
        return []
    if compressed:
        try:
            raw = zlib.decompress(raw)
        except Exception:
            return []
    fmt = "f" if precision == 32 else "d"
    n = len(raw) // (precision // 8)
    if n == 0:
        return []
    vals = struct.unpack("<%d%s" % (n, fmt), raw[: n * (precision // 8)])
    return [float(v) for v in vals]


def parse_spectrum_bytes(data: bytes, filename: str = "") -> SpectrumDoc:
    """按内容嗅探:有 'BEGIN IONS' 视为 mgf,否则按 mzML XML 解析。"""
    text = data[:8192].decode("utf-8", "replace")
    upper = text.upper()
    if "BEGIN IONS" in upper:
        return parse_mgf(data.decode("utf-8", "replace"), source=filename)
    if "MZML" in upper or text.lstrip().startswith("<?xml"):
        return parse_mzml(data, source=filename)
    # 无头 MGF 文本(用户直接粘贴:含 TITLE/PEPMASS/MSLEVEL 等头或 m/z intensity 峰对)
    looks_mgf = any(k in upper for k in ("PEPMASS", "MSLEVEL", "TITLE=", "BEGIN IONS"))
    if looks_mgf or _looks_peak_table(text):
        return parse_mgf(data.decode("utf-8", "replace"), source=filename)
    raise ValueError("无法识别的谱图文件格式(仅支持 mgf / mzML,或直接粘贴 m/z intensity 峰表)")


def _looks_peak_table(text: str) -> bool:
    """两列数字行 ≥3 行(如 '151.04 100'):视为 m/z intensity 峰表。"""
    import re as _re
    rows = 0
    for line in text.splitlines():
        if _re.match(r"^\s*[0-9+-.eE]+\s+[0-9+-.eE]+\s*$", line):
            rows += 1
            if rows >= 3:
                return True
    return False
