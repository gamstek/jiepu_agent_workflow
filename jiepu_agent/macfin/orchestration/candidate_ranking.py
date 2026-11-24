"""Display validated structures by actual S6 self-ratings, without new scores."""
from decimal import Decimal,InvalidOperation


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


def score_text(score):
    return format(score.normalize(),"f")+"%" if score is not None else "未评分"
