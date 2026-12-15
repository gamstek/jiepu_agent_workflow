"""Last-resort views of an over-budget S3 full review. Never mutate the evidence ledger."""

import json
from collections import Counter
from decimal import Decimal, InvalidOperation

from .scaffold_evidence_plan import STRONG_PEAK_PCT


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, (tuple, list)):
        for item in value:
            yield from _strings(item)


def _tables(payload):
    required = payload.get("scaffold_required_records", {})
    relationships = payload.get("fragment_relationships", {})
    peaks = [*payload.get("peaks", ()), *required.get("peaks", ())]
    fragments = [*payload.get("fragment_formula_candidates", ()), *required.get("fragments", ())]
    observations = [*payload.get("precursor_losses", ()), *required.get("observations", ())]
    losses = [*relationships.get("formula_loss_candidates", ()), *required.get("strict_relations", ())]
    return peaks, fragments, observations, losses


def assignment_scope(payload):
    """Bound later validation (also after JSON repair) to the actual assignment tables."""
    peaks, fragments, observations, losses = _tables(payload)
    for branch in payload.get("candidate_evidence_comparison", ()):
        losses.extend(branch.get("precursor_products", ()))
    paths = payload.get("fragment_relationships", {}).get("paths", ())
    # A folded peak can still have a visible direct precursor assignment.
    visible = {r["peak_id"] for r in peaks}
    visible.update({p[0] for p in payload.get("other_peaks", ())} & {r["peak_id"] for r in fragments})
    observation_ids = {r["observation_id"] for r in observations}
    observation_ids.update(r["observation_id"] for r in losses if r.get("observation_id"))
    return dict(peak_ids=sorted(visible),
                fragment_candidate_ids=sorted({r["candidate_id"] for r in fragments}),
                loss_observation_ids=sorted(observation_ids),
                loss_candidate_ids=sorted({r["candidate_id"] for r in losses}),
                path_ids=sorted({r["path_id"] for r in paths if r.get("path_id")}))


def _precursors(payload, losses):
    """Prefer a confirmed active hypothesis, otherwise keep the original input order."""
    hypotheses = (payload.get("precursor_interpretation", {}).get("hypotheses")
                  or payload.get("fact_card", {}).get("precursor_hypotheses")
                  or payload.get("precursor_hypotheses", ()))
    by_formula = {r["candidate_id"]: r.get("precursor_hypothesis_id")
                  for r in payload.get("formula_candidates", ())}
    active_formulas = set(by_formula)
    for hypothesis in hypotheses:
        for formula in hypothesis.get("formula_candidate_ids", ()):
            if (not active_formulas or formula in active_formulas) and not by_formula.get(formula):
                by_formula[formula] = hypothesis["hypothesis_id"]
    for row in (*payload.get("scaffold_required_records", {}).get("strong_peak_coverage", ()), *losses):
        if row.get("formula_candidate_id") and row.get("precursor_hypothesis_id"):
            by_formula[row["formula_candidate_id"]] = row["precursor_hypothesis_id"]
    active = [hid for hid in dict.fromkeys(by_formula.values()) if hid]
    ordered = [h["hypothesis_id"] for h in hypotheses if not active or h["hypothesis_id"] in active]
    ordered.extend(h for h in active if h not in ordered)
    primary = next((h["hypothesis_id"] for h in hypotheses if h.get("confirmed")
                    and h["hypothesis_id"] in ordered), ordered[0] if ordered else None)
    return by_formula, primary, ordered


def _protected(payload, fragments, observations, losses):
    """Close explicit references over both endpoints, including competing KG mechanisms."""
    required = payload.get("scaffold_required_records", {})
    refs = set()
    for source in (payload, required, payload.get("fragment_relationships", {})):
        for key in ("paths", "complementary_ions", "diagnostic_rule_catalog", "program_rule_execution",
                    "ranking_gap_review", "scaffold_reference_repair_task", "scaffold_repair_task", "candidate_evidence_matrix",
                    "formula_candidates", "formula_review"):
            refs.update(_strings(source.get(key)))
    for row in payload.get("scaffold_screen", {}).get("rows", ()):
        refs.update(_strings(row.get("direct_unit_loss_matches")))
    by_id = {r["candidate_id"]: r for r in losses}
    for group in required.get("strong_peak_coverage", ()):
        for peak in group["peaks"]:
            if peak.get("is_strong"):
                refs.add(peak["peak_id"])
                # Keep a witness if a strong peak relies entirely on fragment
                # steps, even without a path row in the bounded path preview.
                edges = [by_id[lid] for lid in peak.get("strict_loss_ids", ()) if lid in by_id]
                if edges and all(r.get("from_fragment_id") for r in edges):
                    refs.add(edges[0]["candidate_id"])
    for row in losses:
        if row["candidate_id"] in refs or row.get("observation_id") in refs:
            refs.update(_strings(row))
    for row in observations:
        if row["observation_id"] in refs:
            refs.update(_strings(row))
    for row in fragments:
        if row["candidate_id"] in refs:
            refs.add(row["peak_id"])
    return refs


def _omit_references(rows, folded):
    for row in rows:
        for field in ("diagnostic_hits", "weak_diagnostic_hits", "contrasting_channels"):
            if field in row:
                row[field] = [r for r in row[field] if r.get("peak_id") not in folded]
        if row.get("observation_status") == "available" and not row.get("diagnostic_hits"):
            row["observation_status"] = "budget_omitted"


def _project(payload, level):
    # Project the same normalized values as the JSON encoder. Rebuild each level
    # from the full input so L2 never inherits stale L1 counters or references.
    view = json.loads(json.dumps(payload, ensure_ascii=False, default=str))
    required = view.get("scaffold_required_records", {})
    relationships = view.get("fragment_relationships", {})
    peaks, fragments, observations, losses = _tables(view)
    by_formula, primary, branches = _precursors(view, losses)
    protected = _protected(view, fragments, observations, losses)
    peak_rows = {r["peak_id"]: r for r in peaks}
    intensities = {pid: Decimal(str(r["relative_intensity_pct"])) for pid, r in peak_rows.items()
                   if pid not in protected and not r.get("is_strong") and "relative_intensity_pct" in r}
    folded = {pid for pid, pct in intensities.items() if pct < 1 and "mz" in peak_rows[pid]}
    fragment_peaks = {r["candidate_id"]: r["peak_id"] for r in fragments}
    obs = {r["observation_id"]: r for r in observations}
    secondary = set(branches) - {primary} if level == "L2" else set()
    omitted, retained, direct = Counter(), Counter(), Counter()
    drop_losses = set()
    # A direct loss may itself be weak. Keep that arithmetic and its endpoints
    # available even when the peak is displayed only in the compact peak list.
    all_losses = {r["candidate_id"]: r for r in losses}
    for branch in view.get("candidate_evidence_comparison", ()):
        for product in branch.get("precursor_products", ()):
            all_losses.setdefault(product["candidate_id"], product)
    for row in all_losses.values():
        hid = row.get("precursor_hypothesis_id") or by_formula.get(row.get("formula_candidate_id"))
        if not row.get("from_fragment_id") and row.get("source_kind") != "fragment":
            direct[hid] += 1
            continue
        observation = obs.get(row.get("observation_id"), {})
        endpoints = {fragment_peaks.get(row.get(key)) for key in ("from_fragment_id", "to_fragment_id")}
        endpoints.update((observation.get("from_peak_id"), observation.get("to_peak_id"),
                          row.get("assignment_fields", {}).get("peak_id")))
        if row["candidate_id"] not in protected and (hid in secondary or folded.intersection(endpoints)):
            drop_losses.add(row["candidate_id"])
            omitted[hid] += 1
        else:
            retained[hid] += 1
    if (level == "L1" and not folded) or (level == "L2" and not secondary):
        return None, dict(reason="no_eligible_rows")

    needed = protected.copy()
    for row in losses:
        if row["candidate_id"] not in drop_losses:
            needed.update(_strings(row))
    needed.update(_strings(view.get("candidate_evidence_comparison")))
    drop_obs = {oid for oid, row in obs.items() if oid not in needed and row.get("from_peak_id")
                and (row.get("precursor_hypothesis_id") in secondary
                     or folded.intersection((row["from_peak_id"], row.get("to_peak_id"))))}
    drop_frags = {fid for fid, pid in fragment_peaks.items() if pid in folded and fid not in needed}
    if secondary:
        # Peak IDs are shared across hypotheses. Scope fragment rows by their
        # own formula so omitting a weak alternative never changes the primary.
        drop_frags.update(r["candidate_id"] for r in fragments
                          if by_formula.get(r.get("formula_candidate_id")) in secondary
                          and r["peak_id"] in intensities and intensities[r["peak_id"]] <= STRONG_PEAK_PCT
                          and r["candidate_id"] not in needed)
    for source, field, column, dropped in (
            (view, "peaks", "peak_id", folded), (required, "peaks", "peak_id", folded),
            (view, "fragment_formula_candidates", "candidate_id", drop_frags),
            (required, "fragments", "candidate_id", drop_frags),
            (required, "observations", "observation_id", drop_obs),
            (relationships, "formula_loss_candidates", "candidate_id", drop_losses),
            (required, "strict_relations", "candidate_id", drop_losses)):
        if field in source and dropped:
            source[field] = [r for r in source[field] if r[column] not in dropped]
    if folded:
        view.setdefault("other_peaks", []).extend(
            [pid, r["mz"], r["relative_intensity_pct"]] for pid, r in peak_rows.items() if pid in folded)
        _omit_references(required.get("raw_diagnostic_evidence", ()), folded)
        _omit_references(view.get("scaffold_screen", {}).get("rows", ()), folded)
    for group in required.get("strong_peak_coverage", ()):
        for peak in group["peaks"]:
            for key, dropped in (("strict_loss_ids", drop_losses), ("strict_fragment_ids", drop_frags)):
                if key in peak:
                    peak[key] = [value for value in peak[key] if value not in dropped]
    if counts := view.get("fact_card", {}).get("fragment_candidates_scope"):
        counts["sent_active_candidate_count"] = len(view.get("fragment_formula_candidates", ()))
    if selection := relationships.get("relation_selection"):
        shown = relationships.get("formula_loss_candidates", ())
        coverage = {(r["formula_candidate_id"], r["assignment_fields"]["peak_id"]) for r in shown}
        selection.update(provided_count=len(shown),
                         selected_characters=len(json.dumps(shown, ensure_ascii=False, separators=(",", ":"))))
        for row in selection.get("weak_combination_peak_groups", ()):
            row["provided"] = (row["formula_candidate_id"], row["peak_id"]) in coverage
    # Reject an unfamiliar reference layout rather than leaving dangling IDs.
    if not (drop_frags | drop_losses | drop_obs).isdisjoint(_strings(view)):
        return None, dict(reason="unresolved_reference")
    summary = [dict(precursor_hypothesis_id=h, direct=direct[h], fragment=retained[h], omitted=omitted[h])
               for h in branches]
    scope = "other_peaks为[峰ID,m/z,相对强度%]。原统计含省略项，分支摘要按去重差量计。仅引用可见明细，预算省略不作反证。"
    if secondary:
        scope += "次前体保留强峰、直接差量及必要路径和条款依据。"
    view["budget_projection"] = dict(level=level, primary_precursor_hypothesis_id=primary, branches=summary, scope=scope)
    return view, dict(folded_peak_ids=sorted(folded), primary_precursor_hypothesis_id=primary,
                      branches=summary, omitted_loss_count=len(drop_losses), omitted_fragment_count=len(drop_frags),
                      omitted_observation_count=len(drop_obs))


def review_projections(payload):
    """Construct L2 only when the caller has measured and rejected L1."""
    for level in ("L1", "L2"):
        try:
            view, details = _project(payload, level)
        except (AttributeError, KeyError, InvalidOperation, ValueError, TypeError) as exc:
            view, details = None, dict(reason="unsupported_layout", error_type=type(exc).__name__)
        yield view, dict(level=level, **details)
