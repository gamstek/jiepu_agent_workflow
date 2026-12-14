"""Rank available evidence and preserve ties between unresolved structures."""
from decimal import Decimal,InvalidOperation
import re


def score_value(value):
    if value is None:return None
    try:
        score=Decimal(str(value))
    except (InvalidOperation,ValueError):return None
    return score if score.is_finite() and 0<=score<=100 else None


def rank_structures(structures,selected_ids,assessments,*,program_scores=None):
    selected=set(selected_ids)
    ratings={a.target_id:a for a in assessments if a.target_kind=="structure" and a.target_id in selected}
    rows=[]
    for candidate in structures:
        if candidate.candidate_id not in selected:continue
        assessment=ratings.get(candidate.candidate_id)
        self_score=score_value(assessment.model_self_rating_pct) if assessment else None
        score=score_value(program_scores.get(candidate.candidate_id)) if program_scores is not None else self_score
        rows.append(dict(candidate=candidate,assessment=assessment,score=score,self_score=self_score))
    # Missing ratings are not zero. Preserve generation order for equal/unknown scores.
    return sorted(rows,key=lambda r:(r["score"] is None,-r["score"] if r["score"] is not None else 0))


def structure_comparison(score_rows):
    """Use the same score values as the prediction export."""
    scores = {row["candidate_id"]: value for row in score_rows
              if (value := score_value(row["overall_score"])) is not None}
    best = max(scores.values(), default=None)
    result = dict(top_candidate_ids=[cid for cid, score in scores.items() if score == best],
                program_score_before_synthesis=float(best) if best is not None else None,
                position_evidence_status="unverified",
                instruction="同分候选保持并列。分数只能比较可追溯证据；不能从图示位置、有效性、模型自评或同分异构体中推断已确认位点。")
    matches = {}
    for row in score_rows:
        audit = row.get("dimensions", {}).get("peak_explainability", {}).get("graph_contrast")
        if audit:
            matches[row["candidate_id"]] = [s["peak_id"] for s in audit["support"]]
    if matches:
        result["graph_compatible_peaks"] = matches
        result["instruction"] += ("graph_compatible_peaks仅列同一前体下有区分度的实测峰，含多峰一致的弱线索。"
            "有限断键后的连通子图组成相容只作排序线索，不改变模型归属率。空列表不排除其他途径，不推断具体位点。")
    return result


def check_position_conclusions(synthesis, *, top_candidate_ids=()):
    """Catch explicit claims of confirmed sites where no position verifier ran."""
    statements = [synthesis.headline, *[s.text for section in synthesis.sections for s in section.statements]]
    statements.extend(s.text for a in synthesis.candidate_assessments for s in a.supports + a.cautions)
    location = r"(?:位置|位点|定位)"
    confirmed = r"(?:已(?:经)?(?:被)?(?:确证|确认|确定|证实)|唯一确定|无歧义)"
    for statement in statements:
        for clause in re.split(r"[。；;，,\n]", statement):
            if re.search(r"尚未|未经|没有|不能|不可|无法|未能|不足以|不等于|不代表|并非|未获|待验证|不支持", clause):
                continue
            if re.search(rf"{location}.{{0,10}}{confirmed}|{confirmed}.{{0,10}}{location}", clause):
                raise ValueError("现有结构候选缺少独立位点验证；请保留具体连接位置为待核验假设")
            if len(top_candidate_ids) > 1 and re.search(r"唯一(?:的)?(?:首选(?:结构|候选)|结构首选|最高分)", clause):
                raise ValueError("多个结构的程序证据分并列最高；请保留并列结论")


def score_text(score):
    return format(score.normalize(),"f")+"%" if score is not None else "未评分"
