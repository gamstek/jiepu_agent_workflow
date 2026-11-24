"""候选结构生成与组装。

v1:调用 DeepSeek LLM 产出候选结构(大模型,设计方案中小模型尚未接入);
用 RDKit 校验 SMILES、回填分子式/分子量、按 canonical SMILES 去重、
排序并给每个候选算六维评分。无 LLM key 时(离线)退化为"公式占位卡"。
"""
from __future__ import annotations

import hashlib
import os
from typing import Dict, List, Optional, Tuple

from .checks import ChecksResult, _parse_formula_counts
from .scoring import compute_sixdim
from .fragmentation import annotate_fragments
from .llm import chat_json
from .parser import SpectrumDoc

_MAX_CANDIDATES = 5
_MEMORY_ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "memory")


def _rdkit_data(smiles: str) -> Optional[Dict]:
    from rdkit import Chem
    from rdkit.Chem import Descriptors, rdMolDescriptors

    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return None
    formula = rdMolDescriptors.CalcMolFormula(mol)
    mw = round(Descriptors.MolWt(mol), 4)
    canon = Chem.MolToSmiles(mol)
    return {"formula": formula, "mw": mw, "canon": canon}


def _knowledge_score(formula: str) -> Tuple[Optional[int], List[str]]:
    """dim6:候选分子式在记忆库 EXPERIENCE 中的命中覆盖(简单基于文件名)。

    返回 (score 0-100 或 None, hits列表)。目录不可达时返回 None。
    """
    exp_dir = os.path.join(_MEMORY_ROOT, "EXPERIENCE")
    if not os.path.isdir(exp_dir):
        return None, []
    hits = []
    try:
        for name in os.listdir(exp_dir):
            if name.startswith("."):
                continue
            if formula in name:
                hits.append(name)
    except OSError:
        return None, []
    if not hits:
        return 50, []
    # 命中越多越高;3 条以上接近满分
    score = min(100, 60 + 20 * len(hits))
    return int(score), hits[:8]


def _llm_candidates(doc: SpectrumDoc, formula: Optional[str], elements: Optional[List[str]]) -> List[Dict]:
    if not doc.ms2:
        return []
    top = sorted(doc.ms2, key=lambda p: -p.intensity)[:30]
    peak_str = "; ".join(f"{p.mz:.3f}@{p.intensity:.0f}" for p in top)
    system = (
        "你是质谱解谱专家。根据给定 MS/MS 谱图和先验信息,提出若干候选化合物结构。"
        "只输出 JSON 数组,不要多余文字。"
    )
    user = (
        f"MS2 关键峰(m/z@intensity):{peak_str}\n"
        f"前置分子式:{formula or '无'};允许元素:{','.join(elements) if elements else '不限'}\n"
        "请提出最多 5 个候选结构,每个元素包含: smiles(有效 SMILES), name(化合物名,可空), "
        "rationale(一句推理,中文), self_confidence(0-100 整数,大模型自评)。"
        "要求:若给定分子式则候选分子式尽量一致;元素受允许元素约束。"
    )
    data = chat_json(user, system=system)
    if not isinstance(data, list):
        return []
    return [c for c in data if isinstance(c, dict)]


def generate_candidates(
    doc: SpectrumDoc,
    *,
    checks: ChecksResult,
    formula: Optional[str],
    elements: Optional[List[str]],
    predicted_formula: Optional[str],
    self_score_offset: int = 0,
) -> dict:
    ref_counts = _parse_formula_counts(predicted_formula or formula)
    if ref_counts is None:
        ref_counts = None

    raw = _llm_candidates(doc, formula, elements)
    scored: List[Dict] = []
    seen: set = set()
    for c in raw:
        smiles = (c.get("smiles") or "").strip()
        rd = _rdkit_data(smiles) if smiles else None
        if rd is None and smiles:
            continue
        canon = rd["canon"] if rd else None
        if canon and canon in seen:
            continue
        if canon:
            seen.add(canon)
        cformula = rd["formula"] if rd else formula
        ccounts = _parse_formula_counts(cformula) or {}
        ann = annotate_fragments(doc, cformula) if cformula else []
        kscore, khits = _knowledge_score(cformula) if cformula else (None, [])
        dims = compute_sixdim(
            checks=checks,
            self_confidence=c.get("self_confidence"),
            candidate_counts=ccounts,
            ref_counts=ref_counts,
            elements=elements,
            annotations=ann,
            knowledge_score=kscore,
        )
        ranked = {
            "smiles": smiles,
            "formula": cformula,
            "name": (c.get("name") or "").strip(),
            "mw": rd["mw"] if rd else None,
            "rationale": (c.get("rationale") or "").strip(),
            "self_confidence": c.get("self_confidence"),
            "score": dims["overall"],
            "sixdim": dims["dims"],
            "sixdim_status": dims["status"],
            "peak_annotations": [a.to_dict() for a in ann[:12]],
            "peak_explained_ratio": round((sum(a.intensity for a in ann if a.explainable) or 0.0) / (sum(a.intensity for a in ann) or 1.0), 4),
            "knowledge_hits": khits,
            "source": "llm" if rd else "formula-placeholder",
        }
        scored.append(ranked)

    # 若离线(无 LLM key)且给了公式,补一个"公式占位卡"(无结构),保证工作流可演示
    if not scored and formula and not os.environ.get("DEEPSEEK_API_KEY"):
        ccounts = _parse_formula_counts(formula) or {}
        ann = annotate_fragments(doc, formula)
        kscore, khits = _knowledge_score(formula)
        dims = compute_sixdim(
            checks=checks, self_confidence=None, candidate_counts=ccounts,
            ref_counts=None, elements=elements, annotations=ann, knowledge_score=kscore,
        )
        scored.append({
            "smiles": None, "formula": formula, "name": "未指定结构(离线占位)",
            "mw": None, "rationale": "缺少 LLM 服务,仅按分子式给出占位候选。",
            "self_confidence": None, "score": dims["overall"], "sixdim": dims["dims"],
            "sixdim_status": dims["status"], "peak_annotations": [a.to_dict() for a in ann[:12]],
            "peak_explained_ratio": round((sum(a.intensity for a in ann if a.explainable) or 0.0) / (sum(a.intensity for a in ann) or 1.0), 4),
            "knowledge_hits": khits, "source": "formula-placeholder",
        })

    # 按分排序
    def _rankkey(c):
        return (-(c["score"] if c["score"] is not None else -1), -(c["self_confidence"] or 0))
    scored.sort(key=_rankkey)
    for i, c in enumerate(scored[: _MAX_CANDIDATES]):
        c["rank"] = i + 1
        c["rank_label"] = f"{c['score']}%" if c["score"] is not None else "待定"
    return {"candidates": scored[: _MAX_CANDIDATES], "count": len(scored[: _MAX_CANDIDATES]),
            "llm_available": chat_json is not None and bool(os.environ.get("DEEPSEEK_API_KEY"))}
