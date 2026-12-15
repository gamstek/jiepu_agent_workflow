"""Rank available evidence and preserve ties between unresolved structures."""
from collections import Counter
from decimal import Decimal,InvalidOperation
from itertools import combinations
import re


def score_value(value):
    if value is None:return None
    try:
        score=Decimal(str(value))
    except (InvalidOperation,ValueError):return None
    return score if score.is_finite() and 0<=score<=100 else None


def _order(score, role):
    return score is None, -score if score is not None else 0, role == "exploratory"


def rank_structures(structures,selected_ids,assessments,*,program_scores=None,tiers=None):
    selected=set(selected_ids)
    ratings={a.target_id:a for a in assessments if a.target_kind=="structure" and a.target_id in selected}
    rows=[]
    for candidate in structures:
        if candidate.candidate_id not in selected:continue
        assessment=ratings.get(candidate.candidate_id)
        self_score=score_value(assessment.model_self_rating_pct) if assessment else None
        score=score_value(program_scores.get(candidate.candidate_id)) if program_scores is not None else self_score
        rows.append(dict(candidate=candidate,assessment=assessment,score=score,self_score=self_score,
                         ranking_tier=(tiers or {}).get(candidate.candidate_id)))
    return sorted(rows,key=lambda r:_order(r["score"], r["ranking_tier"]))


def assign_tiers(rows, parents):
    """Only demote a diversity sample if its own branch has an equal or better representative."""
    best = {}
    for row in rows:
        mid = parents[row["candidate_id"]]
        if row["assembly_role"] != "exploratory":
            best[mid] = max(best.get(mid, 0), row["overall_score"])
    for row in rows:
        mid = parents[row["candidate_id"]]
        role = row["assembly_role"]
        if role != "exploratory" or mid not in best:
            row["ranking_tier"] = "primary"
        else:
            row["ranking_tier"] = "promoted" if row["overall_score"] > best[mid] else "exploratory"


def top_pools(rows):
    """Keep the scientific tie distinct from the shortlist used for registration."""
    scores = [(score_value(r["overall_score"]), r) for r in rows]
    best = max((score for score, _ in scores if score is not None), default=None)
    tied = [r for score, r in scores if score == best and best is not None]
    main = [r for r in tied if r.get("ranking_tier", r.get("assembly_role")) != "exploratory"]
    # When an exploratory graph strictly beats every primary, it wins on evidence.
    return main or tied, tied, best


def ring_counts(subtype, positions):
    """Per-group ring distributions on the *proposed* graph only."""
    if positions.get("status") != "mapped_from_smiles":
        return None
    result = {}
    for name, sites in positions["named_positions"].items():
        counts = Counter()
        for site in sites:
            if subtype in ("chalcone", "dihydrochalcone"):
                ring = "primed" if "'" in site else "unprimed"
            else:
                ring = "B" if "'" in site else "A" if site in ("5", "6", "7", "8") else "C"
            counts[ring] += 1
        result[name] = dict(counts)
    return result


def _pair_kind(a, b):
    if not all(c.get("mother_core") and c["mother_core"] != "unknown" for c in (a, b)):
        return "unmapped"
    if a["mother_core"] != b["mother_core"]:
        return "cross_scaffold"
    if any(c.get("substituent_counts") is None for c in (a, b)):
        return "unmapped"
    if a["substituent_counts"] != b["substituent_counts"]:
        return "cross_count"
    left, right = (c.get("structure_positions", {}) for c in (a, b))
    rings = [ring_counts(a["mother_core"], positions) for positions in (left, right)]
    if None in rings:
        return "unmapped"
    if rings[0] != rings[1]:
        return "cross_ring"
    return "same_ring_position" if left["named_positions"] != right["named_positions"] else "other_isomer"


def tie_diagnostics(rows):
    pairs = Counter(_pair_kind(a, b) for a, b in combinations(rows, 2))
    return dict(size=len(rows), pair_counts=dict(pairs), position_evidence_status="unverified")


def structure_comparison(score_rows):
    """Use the same score values as the prediction export."""
    unique = {}
    for row in sorted(score_rows, key=lambda r: _order(score_value(r["overall_score"]), r.get("ranking_tier"))):
        unique.setdefault(row.get("canonical_smiles") or row["candidate_id"], row)
    main, tied, best = top_pools(unique.values())
    result = dict(top_candidate_ids=[r["candidate_id"] for r in main],
                evidence_top_candidate_ids=[r["candidate_id"] for r in tied],
                program_score_before_synthesis=float(best) if best is not None else None,
                position_evidence_status="unverified",
                instruction="evidence_top_candidate_ids 是证据并列集合。探索图超过本分支代表才优先登记，其余仍保留。"
                            "登记集合缩小不能声称证据唯一，不从图示位置、有效性或自评推断已确认位点。")
    matches = {}
    branch_signals = {}
    kg = {}
    channels = {}
    for row in score_rows:
        peak = row.get("dimensions", {}).get("peak_explainability", {})
        audit = peak.get("graph_contrast")
        if peak.get("branch_support"):
            branch_signals[row["candidate_id"]] = [dict(kind=s["kind"], peak_id=s["peak_id"],
                loss_id=s["loss_id"], supporting_peak=s.get("corroboration", {}).get("peak_id"))
                for s in peak["branch_support"]]
        if audit:
            matches[row["candidate_id"]] = [s["peak_id"] for s in audit["support"]]
        detail = peak.get("kg_contrast", {})
        if detail.get("support"):
            kg[row["candidate_id"]] = [s["peak_id"] for s in detail["support"]]
        chemistry = row.get("dimensions", {}).get("chemical_evidence", {})
        for check in chemistry.get("conditional_channels", ()):
            key = (check["formula_candidate_id"], check["precursor_hypothesis_id"], check["peak_id"], check["rule_key"])
            entry = channels.setdefault(key, {**{k: v for k, v in check.items() if k != "graph_matches"},
                                               "graph_matches": {}})
            entry["graph_matches"][row["candidate_id"]] = check["graph_matches"]
    if branch_signals:
        result["branch_signals"] = branch_signals
        result["instruction"] += "branch_signals为同参考物通道或成对组成差量，仅支持比较，不能证明具体裂解路径和位置。"
    if matches:
        result["graph_compatible_peaks"] = matches
        result["instruction"] += ("graph_compatible_peaks仅列同一前体下有区分度的实测峰，含多峰一致的弱线索。"
            "有限断键后的连通子图组成相容只作排序线索，不改变模型归属率。空列表不排除其他途径，不推断具体位点。")
    if kg:
        result["kg_compatible_peaks"] = kg
        result["instruction"] += "kg_compatible_peaks为同分支核验后有区分度的强峰，仅作条件性排序，不确认裂解路径或位点。"
    if channels:
        result["conditional_channels"] = list(channels.values())
        result["instruction"] += "conditional_channels仅核对候选图与条件是否相容，未列或null未知，弱峰保留作线索，不据此确证、否决或另行加分。"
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
