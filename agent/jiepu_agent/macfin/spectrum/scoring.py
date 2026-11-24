"""六维评分:大模型自评 / 谱图质量 / 分子式准确度 / 峰可解释性 / 预测谱图吻合 / 化学知识证据。

- dim5(预测谱图吻合)在无预测模型前恒为 None + status='not_implemented'。
- dim3 在缺少参考分子式时返回 None + status='not_applicable'。
- overall = 可用维度(非 None)的算术平均,四舍五入取整。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .checks import _parse_formula_counts, ChecksResult
from .fragmentation import PeakAnnotation

DIM_NAMES = [
    "大模型自评",          # dim1
    "谱图质量",             # dim2
    "分子式准确度",         # dim3
    "峰可解释性",           # dim4
    "预测谱图吻合",         # dim5
    "化学知识证据",         # dim6
]


def _clamp(x: float) -> int:
    return int(max(0.0, min(100.0, round(x))))


def spectrum_quality_score(checks: ChecksResult) -> int:
    """dim2:由检查结果推导谱图质量。"""
    score = 30.0
    if checks.ms1_present:
        score += 35
    ratio = min(checks.strong_peak_count / max(4, min(checks.strong_peak_count, 20)), 1.0)
    # 强峰越多越接近 100;1 峰≈25%,满 12 峰≈100%
    peak_component = min(checks.strong_peak_count / 12.0, 1.0)
    score += 25 + 10 * peak_component
    if not checks.pass_checks:
        score = min(score, 55)
    return _clamp(score)


def formula_accuracy_score(candidate_counts: Dict[str, int], ref_counts: Optional[Dict[str, int]],
                           elements: Optional[List[str]] = None) -> Optional[int]:
    """dim3:候选分子式与参考分子式的元素占比相似度。无参考且无法校验时返回 None。"""
    if ref_counts:
        keys = set(candidate_counts) | set(ref_counts)
        union = sum(candidate_counts.get(k, 0) + ref_counts.get(k, 0) for k in keys)
        diff = sum(abs(candidate_counts.get(k, 0) - ref_counts.get(k, 0)) for k in keys)
        if union > 0:
            return _clamp(100.0 * (1.0 - diff / union))
        return None
    if elements:
        # 仅校验候选是否落在允许元素内
        bad = [e for e in candidate_counts if e not in set(elements)]
        return _clamp(90.0 if not bad else 40.0)
    return None


def peak_interpretability_score(annotations: List[PeakAnnotation]) -> int:
    """dim4:强峰按强度加权的可解释比例。"""
    total = sum(a.intensity for a in annotations) or 0.0
    if total <= 0:
        return _clamp(50.0)
    explained = sum(a.intensity for a in annotations if a.explainable)
    return _clamp(100.0 * explained / total)


def compute_sixdim(
    *,
    checks: ChecksResult,
    self_confidence: Optional[float],
    candidate_counts: Dict[str, int],
    ref_counts: Optional[Dict[str, int]],
    elements: Optional[List[str]],
    annotations: List[PeakAnnotation],
    knowledge_score: Optional[float],
) -> dict:
    dims = {}
    dims["大模型自评"] = _clamp(self_confidence) if self_confidence is not None else None
    dims["谱图质量"] = spectrum_quality_score(checks)
    dims["分子式准确度"] = formula_accuracy_score(candidate_counts, ref_counts, elements)
    dims["峰可解释性"] = peak_interpretability_score(annotations)
    dims["预测谱图吻合"] = None  # 无模型,占位
    dims["化学知识证据"] = _clamp(knowledge_score) if knowledge_score is not None else None

    avail = [v for v in dims.values() if v is not None]
    overall = _clamp(sum(avail) / len(avail)) if avail else None
    return {
        "dims": dims,
        "overall": overall,
        "status": {
            "预测谱图吻合": "not_implemented",
            "分子式准确度": "not_applicable" if dims["分子式准确度"] is None else "ok",
        },
    }
