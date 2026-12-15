"""Shared, formula-bound targets for one optional S3 follow-up."""

from collections import defaultdict
from typing import Annotated, Literal

from pydantic import ConfigDict, Field

from ..core.schemas import Contract, PeakAssignment, Text
from .scaffold_evidence_matrix import comparison_lookup


LOCAL_REVIEW_TASK = "scaffold_local_review"
MAX_PEAK_GROUPS = 16
LOCAL_REVIEW_INSTRUCTIONS = (
    "局部复核只处理本包的候选和漏用峰，保留已有首选、已有归属和歧义。"
    "逐个处理 candidate_targets，将有观测支持的竞争解释放入 candidates，将证据仍不足的放入 pending_candidates 并说明缺口。"
    "有适用条件的歧义规则可与已绑定峰一起支持保留弱备选，说明条件尚待核对。"
    "各亚型均按同一标准比较。channel_binding 区分参考绝对 m/z 命中与当前前体严格差量吻合；"
    "片间连边和已对齐的前体差量若由多类共享，只支持条件性组成。"
    "rule_ion_matches 的 subtypes 明示规则离子可出现的亚型，离子式吻合仅为其中一个适用条件。"
    "unverified_comparison_subtypes 表示这些备选缺少可比较的参考记录，不能从缺记录推定某关系特异。"
    "comparison_conditions 未核实实验可比性时，强度筛查标记和参考缺峰仅作适用性备注。"
    "接受备选时复制候选分子式编号、精确亚型，support_peak_id 必须取自 retention_anchor_peak_ids，按 retention_anchors 的条目说明依据。"
    "空白锚点列表的候选应留待核验。程序绑定所选峰的原始观测和证据编号。"
    "说明该峰怎样支持该候选及主要限制，confidence_level 取 weak 或 medium。"
    "模板元素可行或单纯组成差量本身不足以确认母核；弱匹配只在说明条件与局限后作为假设。"
    "peak_targets 按分子式、前体及观测峰绑定。为仍未归属的候选补同组可核对的 loss_candidate_id，"
    "同组同一种可用关系可同时列多个 candidate_ids。能从前体直接核验时优先用直接关系。"
    "差量是组成关系，禁止据此推断裂解机理、来源环或位点。允许留空。"
)
KG_RANKING_REVIEW_INSTRUCTIONS = (
    "若给出 kg_ranking_evidence，先核对其中已入列候选的区分证据。"
    "该项允许有条件地调整原首选。只有 can_promote=true 且结合其它已核验证据确实改变排序时才提交 kg_promotion，"
    "逐字复制 supported_candidate_id、rule_key、peak_id，并说明比较依据。"
    "其余对照保留原顺序。在 kg_observation_reviews 逐条说明实际采用的 KG 观测，复制同分支的规则、峰和观测编号。"
    "说明该记录的原始观测及它怎样限制或支持本谱解释。仅阅读、未用于判断的记录填 unused 或省略。"
    "标准品观测与本谱的实测峰及严格组成差量分别说明。"
)


class LocalScaffoldCandidate(Contract):
    formula_candidate_id: Text
    subtype: Text
    support_peak_id: Text
    reason: Annotated[Text, Field(max_length=600)]
    confidence_level: Literal["weak", "medium"]


class LocalScaffoldPeak(Contract):
    formula_candidate_id: Text
    peak_id: Text
    loss_candidate_id: Text
    candidate_ids: Annotated[tuple[Text, ...], Field(min_length=1, max_length=3)]


class LocalPendingScaffold(Contract):
    formula_candidate_id: Text
    subtype: Text
    reason: Annotated[Text, Field(max_length=600)]


class ScaffoldLocalReview(Contract):
    candidates: Annotated[tuple[LocalScaffoldCandidate, ...], Field(max_length=2)] = ()
    pending_candidates: Annotated[tuple[LocalPendingScaffold, ...], Field(max_length=4)] = ()
    peak_assignments: Annotated[tuple[LocalScaffoldPeak, ...], Field(max_length=MAX_PEAK_GROUPS * 3)] = ()


class KGScaffoldPromotion(Contract):
    supported_candidate_id: Text
    rule_key: Text
    peak_id: Text
    reason: Annotated[Text, Field(max_length=600)]


class KGObservationReview(Contract):
    rule_key: Text
    formula_candidate_id: Text
    precursor_hypothesis_id: Text
    peak_id: Text
    observation_id: Text
    status: Literal["used", "unused"]
    reason: Annotated[Text, Field(max_length=300)]


class ScaffoldKGRankingReview(ScaffoldLocalReview):
    model_config = ConfigDict(title="ScaffoldLocalReview")
    kg_promotion: KGScaffoldPromotion | None = None
    kg_observation_reviews: Annotated[tuple[KGObservationReview, ...], Field(max_length=16)] = ()


def kg_observation_audit(reviews, findings):
    """Record only model reviews that bind to a KG row actually sent on this branch."""
    fields = ("rule_key", "formula_candidate_id", "precursor_hypothesis_id", "peak_id", "observation_id")
    bound = {tuple(row[field] for field in fields[:-1]) + (observation["observation_id"],)
             for row in findings for observation in row["observations"]}
    seen, accepted = set(), []
    for review in reviews:
        key = tuple(getattr(review, field) for field in fields)
        if key in bound and key not in seen:
            accepted.append(review.model_dump(mode="json"))
            seen.add(key)
    return dict(reviews=accepted, unreviewed=[dict(zip(fields, key, strict=True)) for key in sorted(bound - seen)])


def validated_kg_promotion(promotion, findings, first_id, ranked_ids):
    if promotion is None or promotion.supported_candidate_id == first_id or promotion.supported_candidate_id not in ranked_ids:
        return None
    return next((row for row in findings
                 if row.get("can_promote") is True and row.get("observations")
                 and row.get("competing_candidate_id") == first_id
                 and row.get("supported_candidate_id") == promotion.supported_candidate_id
                 and row["rule_key"] == promotion.rule_key and row["peak_id"] == promotion.peak_id), None)


def scaffold_peak_review(candidates, audits, composition_evidence):
    by_candidate = {audit.target_id: audit for audit in audits}
    gaps = defaultdict(list)
    intensities = {}
    for candidate in candidates:
        audit = by_candidate.get(candidate.candidate_id)
        if not audit:
            continue
        for row in audit.rows:
            if row.is_strong and row.status == "unexplained" and row.assignment is None and not row.program_composition_assignment:
                key = candidate.formula_candidate_id, row.peak_id
                gaps[key].append(candidate.candidate_id)
                intensities[key] = row.relative_intensity_pct
    targets = []
    for group in composition_evidence:
        key = group.formula_candidate_id, group.peak_id
        if key not in gaps:
            continue
        direct = tuple(row for row in group.alternatives if row.source_kind == "precursor")
        alternatives = direct or group.alternatives
        targets.append(dict(formula_candidate_id=group.formula_candidate_id,
            precursor_hypothesis_id=group.precursor_hypothesis_id, peak_id=group.peak_id,
            observed_mz=str(group.observed_mz), intensity_pct=str(intensities[key]),
            candidate_ids=gaps[key], alternatives=[row.model_dump(mode="json") for row in alternatives]))
    targets.sort(key=lambda row: (-len(row["candidate_ids"]), -intensities[row["formula_candidate_id"], row["peak_id"]],
                                  row["formula_candidate_id"], row["peak_id"]))
    return targets[:MAX_PEAK_GROUPS]


def review_lookup(card, screen, payload, scope, request, *, matrix=None, sources=()):
    """Inspect one existing review target, using the full branch-bound source records."""
    branches = {f["candidate_id"]: f["precursor_hypothesis_id"] for f in payload["formula_candidates"]}
    visible = set(scope.get("peak_ids", ()))
    if matrix:
        comparison = comparison_lookup(matrix, request, visible, sources, payload)
        if comparison:
            return comparison
    for target in request["peak_targets"]:
        fid, hid, peak = (target[k] for k in ("formula_candidate_id", "precursor_hypothesis_id", "peak_id"))
        alternatives = target["alternatives"]
        if branches.get(fid) != hid or peak not in visible or len(alternatives) < 2:
            continue
        # The ledger already checked the chemistry. Verify its source IDs again
        # before exposing the original observations for these alternatives.
        observations = {r.observation_id: r for r in card.neutral_losses
                        if r.precursor_hypothesis_id == hid and r.to_peak_id == peak}
        ions = {r.candidate_id: r for r in card.fragment_formula_candidates if r.formula_candidate_id == fid}
        losses = {r.candidate_id: r for r in card.formula_loss_candidates if r.formula_candidate_id == fid}
        selected, fragments = {}, {}
        for alt in alternatives:
            loss = losses.get(alt["loss_candidate_id"])
            obs = observations.get(alt["observation_id"])
            ion = ions.get(alt["fragment_candidate_id"])
            source = ions.get(alt["from_fragment_id"])
            if (not loss or not obs or not ion or ion.peak_id != peak or loss.observation_id != obs.observation_id
                    or loss.to_fragment_id != ion.candidate_id or loss.from_fragment_id != alt["from_fragment_id"]
                    or obs.from_peak_id != alt["from_peak_id"]
                    or (loss.from_fragment_id is None) != (obs.from_peak_id is None)
                    or (loss.from_fragment_id and (not source or source.peak_id != obs.from_peak_id))):
                break
            selected[obs.observation_id] = obs.model_dump(mode="json")
            fragments[ion.candidate_id] = ion.model_dump(mode="json")
            if source:
                fragments[source.candidate_id] = source.model_dump(mode="json")
        else:
            return dict(query=dict(op="trace_peak", formula_candidate_id=fid, precursor_hypothesis_id=hid,
                                   peak_id=peak, loss_ids=[a["loss_candidate_id"] for a in alternatives]),
                        loss_observations=list(selected.values()), fragments=list(fragments.values()))

    for target in request["candidate_targets"]:
        fid, hid, subtype = (target[k] for k in ("formula_candidate_id", "precursor_hypothesis_id", "subtype"))
        if branches.get(fid) != hid:
            continue
        if matrix and any((g["formula_candidate_id"], g["precursor_hypothesis_id"]) == (fid, hid)
                          for g in matrix):
            continue  # No differing reference in this group. Don't re-query a shared hit.
        compare_peaks = dict.fromkeys([*target["retention_anchor_peak_ids"], *target["support_peak_ids"]])
        for current in request["candidates"]:
            if current["formula_candidate_id"] != fid or current["subtype"] == subtype:
                continue
            pair = [current["subtype"], subtype]
            rows = [r for r in screen["rows"] if r["formula_candidate_id"] == fid
                    and r.get("precursor_hypothesis_id", hid) == hid and r["subtype"] in pair]
            if len(rows) != 2 or {r["subtype"] for r in rows} != set(pair):
                continue
            rows.sort(key=lambda r: pair.index(r["subtype"]))
            # Project one observed peak, not a prefix of either candidate's
            # table. Prefer a peak with reference entries on both sides.
            matches = []
            for peak in compare_peaks:
                if peak not in visible:
                    continue
                sides = [dict(subtype=row["subtype"],
                              reference_hits=[hit for hit in row["diagnostic_hits"] if hit["peak_id"] == peak])
                         for row in rows]
                support = sum(bool(side["reference_hits"]) for side in sides)
                if support:
                    matches.append((support, peak, sides))
            if matches:
                _, peak, sides = max(matches, key=lambda entry: entry[0])
                return dict(query=dict(op="compare_scaffolds", formula_candidate_id=fid,
                                       precursor_hypothesis_id=hid, subtypes=pair, peak_id=peak),
                            scaffolds=sides, evidence_refs=payload["scaffold_screen"]["evidence_refs"])
    return None


def peak_review_assignments(proposals, targets):
    """Resolve only explicitly requested candidate, peak and relation tuples."""
    visible = {(row["formula_candidate_id"], row["peak_id"]): row for row in targets}
    selected = defaultdict(dict)
    for proposal in proposals:
        target = visible.get((proposal.formula_candidate_id, proposal.peak_id))
        if not target or not set(proposal.candidate_ids) <= set(target["candidate_ids"]):
            continue
        relation = next((row for row in target["alternatives"]
                         if row["loss_candidate_id"] == proposal.loss_candidate_id), None)
        if relation is None:
            continue
        assignment = PeakAssignment(peak_id=proposal.peak_id, fragment_candidate_id=relation["fragment_candidate_id"],
            loss_candidate_id=relation["loss_candidate_id"], loss_observation_id=relation["observation_id"],
            channel="逐峰复核的严格组成差量", explanation_basis="composition_relation",
            evidence_refs=tuple(relation["evidence_refs"]))
        for candidate_id in proposal.candidate_ids:
            selected[candidate_id].setdefault(assignment.peak_id, assignment)
    return {candidate_id: tuple(rows.values()) for candidate_id, rows in selected.items()}
