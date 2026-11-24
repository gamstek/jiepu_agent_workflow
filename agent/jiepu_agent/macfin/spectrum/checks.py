"""谱图数据质量检查与分子式/元素一致性校验。

设计规则(mirror 前端设计第 2 页):
- 检查 MS1 是否存在;缺失则要求提供分子式(否则难以命中)。
- MS2 强峰(取 MS2 基准峰强度的 4%)数量 >= 4,否则"信息太少,不解析"。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from .parser import SpectrumDoc


STRONG_PEAK_RATIO = 0.04
MIN_STRONG_PEAKS = 4


@dataclass
class ChecksResult:
    ms1_present: bool
    base_peak: float
    strong_peak_count: int
    strong_peak_ratio: float
    pass_checks: bool
    missing_ms1: bool = False
    too_few_peaks: bool = False
    diagnostics: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "ms1_present": self.ms1_present,
            "base_peak": round(self.base_peak, 6),
            "strong_peak_count": self.strong_peak_count,
            "strong_peak_ratio": round(self.strong_peak_ratio, 4),
            "pass_checks": self.pass_checks,
            "missing_ms1": self.missing_ms1,
            "too_few_peaks": self.too_few_peaks,
            "diagnostics": self.diagnostics,
        }


def run_checks(doc: SpectrumDoc) -> ChecksResult:
    ms1_present = bool(doc.ms1 and len(doc.ms1) >= 1)
    ms2 = doc.ms2
    if not ms2:
        return ChecksResult(
            ms1_present=False,
            base_peak=0.0,
            strong_peak_count=0,
            strong_peak_ratio=0.0,
            pass_checks=False,
            missing_ms1=not ms1_present,
            too_few_peaks=True,
            diagnostics=["MS2 谱图中没有峰"],
        )

    base_peak = max(p.intensity for p in ms2) or 0.0
    threshold = base_peak * STRONG_PEAK_RATIO
    strong = [p for p in ms2 if base_peak > 0 and p.intensity >= threshold]
    strong_peak_count = len(strong)

    missing_ms1 = not ms1_present
    too_few_peaks = strong_peak_count < MIN_STRONG_PEAKS

    diag: List[str] = []
    if missing_ms1:
        diag.append("未检测到 MS1 谱图:请补充分子式,否则分子式无法命中,较难解谱。")
    if too_few_peaks:
        diag.append(
            f"MS2 强峰仅 {strong_peak_count} 个(<{MIN_STRONG_PEAKS}):信息太少,暂不解谱。"
        )
    if not diag:
        diag.append(f"检查通过:MS1 存在,MS2 强峰 {strong_peak_count} 个(≥{MIN_STRONG_PEAKS})。")

    return ChecksResult(
        ms1_present=ms1_present,
        base_peak=base_peak,
        strong_peak_count=strong_peak_count,
        strong_peak_ratio=strong_peak_count / max(len(ms2), 1),
        pass_checks=(not missing_ms1) and (not too_few_peaks),
        missing_ms1=missing_ms1,
        too_few_peaks=too_few_peaks,
        diagnostics=diag,
    )


def validate_formula_elements(formula: str, elements: Optional[List[str]]) -> dict:
    """校验分子式与允许元素一致性。

    elements 如 ['C','H','O'];为空表示不限元素(不受约束)。
    返回 {'ok': bool, 'message': str, 'atoms': {元素:计数, ...} }
    """
    from rdkit import Chem
    from rdkit.Chem.rdchem import Mol

    atoms = _parse_formula_counts(formula)
    if atoms is None:
        return {"ok": False, "message": "分子式格式无法解析", "atoms": {}}
    if elements:
        allowed = set(elements)
        conflicted = [e for e in atoms if e not in allowed]
        if conflicted:
            return {
                "ok": False,
                "message": f"分子式含元素 {','.join(conflicted)},不在允许元素 {','.join(sorted(allowed))} 中",
                "atoms": atoms,
            }
    return {"ok": True, "message": "分子式与允许元素一致", "atoms": atoms}


def _parse_formula_counts(formula: str):
    """将 'C15H10O5' 解析为 {'C':15,'H':10,'O':5};失败返回 None。"""
    import re

    if not formula or not formula.strip():
        return None
    tokens = re.findall(r"([A-Z][a-z]?)(\d*)", formula)
    joined = "".join("%s%s" % (a, n) for a, n in tokens)
    # 防止把下标/符号计入;简单校验:重排后应还原 formula(去空格)
    normalized = re.sub(r"[^A-Za-z0-9]", "", formula)
    if "".join("%s%s" % (a, n or "1") for a, n in tokens) != normalized:
        return None
    counts = {}
    for a, n in tokens:
        counts[a] = counts.get(a, 0) + (int(n) if n else 1)
    return counts
