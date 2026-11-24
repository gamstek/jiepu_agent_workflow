"""碎片离子子式标注:给定分子式,为 MS2 每个峰枚举候选碎片子式。

判断依据:碎片中性质量 ≈ 观测峰 m/z - 质子质量(设为 [M+H]+ 离子)。
元素计数受分子式上限约束,容差用 ppm。返回峰标注列表与可解释性。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .checks import _parse_formula_counts, STRONG_PEAK_RATIO
from .parser import SpectrumDoc

# 单同位素中性原子质量
_MASS: Dict[str, float] = {
    "C": 12.0,
    "H": 1.007825032,
    "N": 14.003074,
    "O": 15.994915,
    "S": 31.972071,
    "P": 30.973762,
    "F": 18.998403,
    "Cl": 34.968853,
    "Br": 78.918337,
    "I": 126.90447,
    "Na": 22.989770,
    "K": 38.963707,
}
_PROTON = 1.007276


def _enumerate_sub_formulas(max_counts: Dict[str, int]):
    """遍历所有元素计数向量(0..counts),元素顺序固定 C,H,N,O,S,P,F,Cl,Br。"""
    order = [e for e in ("C", "H", "N", "O", "S", "P", "F", "Cl", "Br") if e in max_counts]
    if not order:
        return
    ranges = [range(max_counts[e] + 1) for e in order]
    import itertools

    for combo in itertools.product(*ranges):
        yield {e: c for e, c in zip(order, combo)}


def _formula_str(counts: Dict[str, int]) -> str:
    order = ["C", "H", "N", "O", "S", "P", "F", "Cl", "Br"]
    parts = []
    for e in order:
        c = counts.get(e, 0)
        if c:
            parts.append(e + (str(c) if c > 1 else ""))
    return "".join(parts)


def _mass(counts: Dict[str, int]) -> float:
    return sum(_MASS[e] * c for e, c in counts.items())


@dataclass
class FragmentCandidate:
    formula: str
    mass: float
    ppm: float


@dataclass
class PeakAnnotation:
    mz: float
    intensity: float
    candidates: List[FragmentCandidate] = field(default_factory=list)

    @property
    def explainable(self) -> bool:
        return bool(self.candidates)

    def to_dict(self) -> dict:
        return {
            "mz": round(self.mz, 4),
            "intensity": float(self.intensity),
            "candidates": [
                {"formula": c.formula, "mass": round(c.mass, 4), "ppm": round(c.ppm, 2)}
                for c in self.candidates
            ],
        }


def annotate_fragments(doc: SpectrumDoc, formula: str, tolerance_ppm: float = 10.0) -> List[PeakAnnotation]:
    """为 MS2 强峰标注碎片子式;返回按强度降序的峰标注列表。"""
    max_counts = _parse_formula_counts(formula)
    if not max_counts:
        return []
    # 候选子式表:中性质量 -> 公式(去掉空公式)
    table = []
    for counts in _enumerate_sub_formulas(max_counts):
        if sum(counts.values()) == 0:
            continue
        table.append((_mass(counts), _formula_str(counts)))find_complementary_ions
    table.sort(key=lambda x: x[0])

    ms2 = doc.ms2
    if not ms2:
        return []
    base = max(p.intensity for p in ms2) or 0.0
    sev = [p for p in ms2 if base and p.intensity >= base * STRONG_PEAK_RATIO]

    annotations: List[PeakAnnotation] = []
    for p in sev:
        target = p.mz - _PROTON  # 假定为 [M+H]+ 离子
        best: List[FragmentCandidate] = []
        for mass, fs in table:
            if abs(mass - target) <= target * tolerance_ppm * 1e-6:
                ppm = (mass - target) / target * 1e6
                best.append(FragmentCandidate(fs, mass, ppm))
            elif best:
                break
        best.sort(key=lambda c: abs(c.ppm))
        annotations.append(PeakAnnotation(p.mz, p.intensity, best[:3]))
    annotations.sort(key=lambda a: -a.intensity)
    return annotations
