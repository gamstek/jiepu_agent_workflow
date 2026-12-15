"""Operator-supplied family counterevidence; never a model-controlled veto.

This validates the binding and provenance of a human review, not its chemical
truth. No unreviewed chemical exclusion rules are enabled by default.
"""
import hashlib
import json
import os
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, StringConstraints
from ..core.schemas import Contract, Text


class FamilyReview(Contract):
    review_id: Text
    input_hash: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    family_id: Text
    formula_candidate_ids: Annotated[tuple[Text, ...], Field(min_length=1)]
    peak_ids: Annotated[tuple[Text, ...], Field(min_length=1)]
    evidence_refs: Annotated[tuple[Text, ...], Field(min_length=1)]
    rule_refs: Annotated[tuple[Text, ...], Field(min_length=1)]
    reviewer: Text
    reason: Text
    decision: Literal["reviewed_family_contradiction"]


class FamilyReviews(Contract):
    schema_version: Literal["1"] = "1"
    reviews: tuple[FamilyReview, ...] = ()


def load_reviews(path=None):
    path=path or os.getenv("WORKFLOW_FAMILY_REVIEW")
    return FamilyReviews.model_validate_json(Path(path).read_text(encoding="utf-8-sig")) if path else FamilyReviews()


def review_hash(reviews):
    return hashlib.sha256(reviews.model_dump_json().encode()).hexdigest()


def family_review_check(input_hash, active_formula_ids, scaffolds, peak_ids, evidence_ids, rule_ids, reviews):
    """Require review of the entire active formula scope before excluding a family."""
    bundle=FamilyReviews.model_validate(reviews)
    valid, rejected=[],[]
    for r in bundle.reviews:
        reasons=[]
        if r.input_hash!=input_hash:reasons.append("input_hash与当前谱图不一致")
        if set(r.formula_candidate_ids)!=set(active_formula_ids) or len(set(r.formula_candidate_ids))!=len(r.formula_candidate_ids):
            reasons.append("反证未覆盖全部活动分子式，不能排除整个家族")
        if not set(r.peak_ids)<=set(peak_ids):reasons.append("引用未知峰")
        if not set(r.evidence_refs)<=set(evidence_ids):reasons.append("引用未知工具证据")
        if not set(r.rule_refs)<=set(rule_ids):reasons.append("引用未加载的领域规则；阶段协议不充当化学反证")
        if reasons:rejected.append(dict(review_id=r.review_id,reasons=reasons))
        else:valid.append(r)
    rows=[]
    for sc in scaffolds:
        matched=[r for r in valid if r.family_id==sc["family_id"]]
        rows.append(dict(scaffold_candidate_id=sc["candidate_id"],family_id=sc["family_id"],
            status="fail" if matched else "unknown",review_ids=[r.review_id for r in matched],
            reason="；".join(f"人工审阅 {r.review_id} / {r.reviewer}: {r.reason}" for r in matched) if matched else
                "没有绑定当前输入、全部活动分子式及有效领域证据的人工家族反证；不作家族否决"))
    return dict(rows=rows,rejected_reviews=rejected,
        scope="仅核验外部人工反证的适用范围与引用；不自动证明化学结论；默认无反证")
