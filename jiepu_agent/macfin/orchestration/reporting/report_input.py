"""S6-only projections. Domain state, calculations and report output stay intact."""
from collections import Counter
import json
import re

from ..llm.model_paths import model_view
from .report_compaction import compact_report_extras

VIEW_VERSION = "s6-input-3"


def _size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str))


def _json(value):
    return value.model_dump(mode="json")


def _pick(row, names):
    return {key: row[key] for key in names if key in row and row[key] not in (None, [], {})}


def _strings(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, str):
        yield value


def _checks(rows):
    """Keep IDs/status/provenance for passes; retain full reasons for other states."""
    result = []
    for row in rows:
        names = ["check_id", "status", "evidence_refs", "failure_scope"]
        if row.get("status") != "pass" or row.get("check_id", "").endswith(":diagnostic_channels"):
            names.append("reason")
        item = _pick(row, names)
        if item.get("failure_scope") == "candidate":
            item.pop("failure_scope")
        result.append(item)
    return result


def _analysis(row):
    if not row:
        return None
    # Do not cut evidence sentences: qualifiers and counterevidence are material.
    result = _pick(row, ("confidence_level", "model_self_rating_pct", "uncertainty"))
    for field in ("supports", "cautions"):
        unique = {json.dumps(s, ensure_ascii=False, sort_keys=True): s for s in row.get(field, ())}
        if unique:
            result[field] = list(unique.values())
    return result


def _formula_assessment(result):
    if not result:
        return None
    data = _json(result)
    view = _pick(data, ("stage_id", "status", "attempt_id", "active_formula_ids", "selection_records",
                        "rejected", "unresolved", "errors", "rule_refs", "requested_rule_topics", "evidence_refs"))
    view["checks"] = _checks(data["checks"])
    view["analysis"] = [dict(target_id=a["target_id"], target_kind=a["target_kind"], **_analysis(a))
                        for a in data.get("analysis", ())]
    # Full review records already occur in the unchanged top-level formula_review.
    view["review_records_ref"] = "formula_review.records"
    view["scope"] = "全部逐候选检查状态、取舍理由及缺口保留；pass的详细数值说明见候选字段和完整审计，不把通过约束当结构确证"
    return view


def _plans(payload):
    scaffolds = []
    for row in payload["scaffolds"]:
        item = _pick(row, ("candidate_id", "formula_candidate_id", "family_id", "subtype", "core_formula",
                           "applicability", "evidence_refs"))
        item["evaluation_checks"] = _checks(row["evaluation_checks"])
        item["analysis"] = _analysis(row.get("analysis"))
        scaffolds.append(item)
    modifications = []
    for row in payload["modifications"]:
        item = _pick(row, ("candidate_id", "scaffold_candidate_id", "core_formula"))
        item["modifications"] = [_pick(m, ("name", "count", "element_deltas", "position_candidates", "evidence_refs"))
                                 for m in row["modifications"]]
        admission = row["assembly_admission"]
        coverage = admission["peak_explanation_coverage"]
        item["assembly_admission"] = dict(
            _pick(admission, ("eligible", "scope", "evidence_limits")),
            peak_explanation_coverage=_pick(coverage, (
                "status", "strong_peak_count", "explained_strong_peak_count", "unexplained_strong_peak_ids",
                "count_coverage_pct", "intensity_coverage_pct", "annotation_error_count", "evidence_refs",
                "explained_weak_peak_ids", "strict_match_peak_ids", "expanded_match_peak_ids", "weak_combination_support")))
        item["consistency_checks"] = _checks(row["consistency_checks"])
        item["position_checks"] = _checks(row["position_checks"])
        item["analysis"] = _analysis(row.get("analysis"))
        modifications.append(item)
    return scaffolds, modifications


def _peak_view(state, payload):
    card = state.facts_result.fact_card
    mods = state.modification_assessment.candidates if state.modification_assessment else ()
    audits = [m.peak_audit for m in mods if m.peak_audit]
    if not audits and state.scaffold_assessment:
        audits = list(state.scaffold_assessment.peak_audits)
    relations = state.scaffold_assessment.fragment_relationships if state.scaffold_assessment else None
    all_paths = {p.path_id: p for p in relations.paths} if relations else {}
    path_ids = {p["path_id"] for p in (payload.get("fragment_relationships") or {}).get("paths", ())}
    mentioned_ids = set()
    mentioned_mz = set()
    for text in _strings([payload["scaffolds"], payload["modifications"], payload["formula_assessment"],
                          payload.get("upstream_model_questions", ())]):
        mentioned_ids.update(re.findall(r"(?<![A-Za-z0-9_])p\d+(?![A-Za-z0-9_])", text))
        mentioned_mz.update(round(float(m), 4) for m in re.findall(r"(?<![\d.])\d{2,4}\.\d{3,6}(?![\d.])", text))
    discussed = {p.peak_id for p in card.spectrum.peaks if p.peak_id in mentioned_ids or round(float(p.mz), 4) in mentioned_mz}
    assignments = [a for audit in audits for row in audit.rows
                   for a in (row.assignment, row.program_composition_assignment) if a]
    path_ids.update(a.path_id for a in assignments if a.path_id)
    paths = [all_paths[pid] for pid in all_paths if pid in path_ids]
    # Preserve referenced paths even if they lay beyond the previous first-12 view.
    protected = {pid for audit in audits for pid in audit.unexplained_strong_peak_ids} | discussed
    protected.update(p.peak_id for p in card.spectrum.peaks if p.relative_intensity_pct > 3)
    protected.update(a.peak_id for a in assignments)
    protected.update(pid for path in paths for pid in path.peak_ids if pid is not None)
    rows = []
    fragment_ids = {a.fragment_candidate_id for a in assignments if a.fragment_candidate_id}
    loss_ids = {a.loss_candidate_id for a in assignments if a.loss_candidate_id}
    observation_ids = {a.loss_observation_id for a in assignments if a.loss_observation_id}
    # A secondary contrast can cite weak products outside the default view.
    for score in payload.get("candidate_score_inputs", ()):
        dimension = score["dimensions"]["peak_explainability"]
        conditional = score["dimensions"].get("chemical_evidence", {}).get("conditional_channels", ())
        support = [*dimension.get("graph_contrast", {}).get("support", ()),
                   *dimension.get("kg_contrast", {}).get("support", ()),
                   *dimension.get("branch_support", ())]
        for item in (*support, *(s["corroboration"] for s in support if s.get("corroboration")), *conditional):
            protected.add(item["peak_id"])
            fragment_ids.add(item["fragment_id"])
            loss_ids.add(item["loss_id"])
            observation_ids.add(item["observation_id"])
    observation_ids.update(lid for path in paths for lid in path.loss_ids)
    formula_ids = {c.candidate_id: c.formula_candidate_id for c in state.scaffold_assessment.candidates} if state.scaffold_assessment else {}
    for mod in mods:
        formula_ids[mod.candidate_id] = formula_ids.get(mod.scaffold_candidate_id)
    for audit in audits:
        columns = ["peak_id", "status", "assignment", "evidence_layers", "mass_match_tier", "checks"]
        visible = [r for r in audit.rows if r.is_strong or r.assignment or r.peak_id in protected or r.status == "precursor"]
        with_program = any(r.program_composition_assignment for r in visible)
        if with_program:
            columns.append("program_composition_assignment")
        protected.update(r.peak_id for r in visible)
        rows.append(dict(target_id=audit.target_id, formula_candidate_id=formula_ids.get(audit.target_id),
            unexplained_strong_peak_ids=list(audit.unexplained_strong_peak_ids),
            spectrum_profile=audit.spectrum_profile, missing_peak_applicability=audit.missing_peak_applicability,
            annotation_errors=list(audit.annotation_errors), evidence_refs=list(audit.evidence_refs),
            columns=columns,
            rows=[[r.peak_id, r.status, _pick(_json(r.assignment), (
                "fragment_candidate_id", "path_id", "loss_candidate_id", "loss_observation_id", "region", "channel",
                "explanation_basis", "rule_refs", "rule_claims", "evidence_refs", "confidence_level")) if r.assignment else None,
                _pick(_json(r.evidence_layers), ("ion_formula", "element_difference", "rule_applicability", "mechanism", "region", "position")),
                r.mass_match_tier, _checks([_json(c) for c in r.checks])] + ([
                    _pick(_json(r.program_composition_assignment), ("fragment_candidate_id", "loss_candidate_id",
                        "loss_observation_id", "evidence_refs")) if r.program_composition_assignment else None
                ] if with_program else []) for r in visible],
            total_row_count=len(audit.rows), omitted_row_count=len(audit.rows)-len(visible),
            omitted_status_counts=dict(Counter(r.status for r in audit.rows if r not in visible))))
    composition_rows = []
    direct_ids = {r["candidate_id"] for r in payload.get("derived_precursor_losses", ())}
    for loss in card.formula_loss_candidates:
        if loss.candidate_id not in loss_ids:
            continue
        if loss.candidate_id not in direct_ids:
            composition_rows.append(_json(loss))
        fragment_ids.add(loss.to_fragment_id)
        if loss.from_fragment_id:
            fragment_ids.add(loss.from_fragment_id)
        observation_ids.add(loss.observation_id)
    relationship_view = dict(scope=relations.scope, paths=[_json(p) for p in paths],
        assignment_compositions=composition_rows, direct_compositions_ref="derived_precursor_losses", total_path_count=len(all_paths),
        omitted_path_count=len(all_paths)-len(paths)) if relations else None
    return rows, relationship_view, protected, fragment_ids, observation_ids


def _fact_view(state, payload, protected, fragment_ids, observation_ids):
    card = state.facts_result.fact_card
    active = set(state.formula_assessment.active_formula_ids) if state.formula_assessment else set()
    # Every relationship actually sent must resolve to its real fragments and
    # peaks, including evidence for competing parent formulas.
    external = {key: value for key, value in payload.items() if key not in (
        "fact_card", "evidence_sources", "allowed_evidence_ids", "peak_analysis", "formula_assessment")}
    strings = set(_strings(external))
    fragment_ids.update(f.candidate_id for f in card.fragment_formula_candidates if f.candidate_id in strings)
    observation_ids.update(n.observation_id for n in card.neutral_losses if n.observation_id in strings)
    observations = [n for n in card.neutral_losses if n.observation_id in observation_ids]
    direct_observation_ids = {n["observation_id"] for n in payload.get("precursor_losses", ())}
    protected.update(p.peak_id for p in card.spectrum.peaks if p.peak_id in strings)
    protected.update(n.to_peak_id for n in observations)
    protected.update(n.from_peak_id for n in observations if n.from_peak_id is not None)
    fragments = [f for f in card.fragment_formula_candidates if f.candidate_id in fragment_ids]
    protected.update(f.peak_id for f in fragments)
    peaks = [p for p in card.spectrum.peaks if p.peak_id in protected]
    searches = card.formula_searches or ((card.formula_search,) if card.formula_search else ())
    hypotheses = [_pick(_json(h), ("hypothesis_id", "mz", "adduct", "neutral_mass", "confirmed", "mass_convention", "reason", "evidence_refs"))
                  for h in card.precursor_hypotheses]
    return dict(view_version=VIEW_VERSION, view_kind="report_only_projection", fact_card_id=card.fact_card_id,
        input_hash=card.input_hash, spectrum_id=card.spectrum.spectrum_id,
        spectrum=payload["fact_card"]["spectrum"],
        input_fields=payload["fact_card"]["input_fields"],
        spectrum_profiles=payload["fact_card"]["spectrum_profiles"],
        errors=[_json(e) for e in card.errors],
        spectrum_metadata_ref="spectrum_metadata", observed_isotopes_ref="observed_isotopes",
        precursor_hypotheses=hypotheses,
        formula_inventory=[dict(candidate_id=f.candidate_id, formula=f.formula, precursor_hypothesis_id=f.precursor_hypothesis_id,
            active=f.candidate_id in active, origin=f.origin, mass_conflict=f.mass_conflict, window=f.window,
            ppm_abs=str(f.ppm_abs), dbe=str(f.dbe)) for f in card.formula_candidates],
        active_formula_details_ref="formula_candidates",
        formula_searches=[dict(_pick(_json(s), ("precursor_hypothesis_id", "elements", "ppm_tolerance", "total_found",
            "retained_count", "supplemented_count", "max_retained", "evidence_refs")), omitted_count=len(s.omitted)) for s in searches],
        peaks=dict(columns=["peak_id", "mz", "relative_intensity_pct"],
            rows=[[p.peak_id, str(p.mz), str(p.relative_intensity_pct)] for p in peaks],
            total_count=len(card.spectrum.peaks), omitted_count=len(card.spectrum.peaks)-len(peaks)),
        fragment_candidates=dict(columns=["candidate_id", "formula_candidate_id", "peak_id", "ion_formula", "charge",
            "theoretical_mz", "ppm_abs", "search_tolerance_ppm", "mass_match_tier", "evidence_refs"],
            rows=[[f.candidate_id, f.formula_candidate_id, f.peak_id, f.ion_formula, f.charge,
                str(f.theoretical_mz) if f.theoretical_mz is not None else None, str(f.ppm_abs),
                str(f.search_tolerance_ppm), f.mass_match_tier, list(f.evidence_refs)] for f in fragments],
            total_count=len(card.fragment_formula_candidates), omitted_count=len(card.fragment_formula_candidates)-len(fragments)),
        relation_observations=dict(columns=["observation_id", "precursor_hypothesis_id", "from_peak_id", "to_peak_id",
            "delta_da", "tolerance_mda", "match_status", "matches", "evidence_refs"],
            rows=[[n.observation_id, n.precursor_hypothesis_id, n.from_peak_id, n.to_peak_id, str(n.delta_da),
                str(n.tolerance_mda), n.match_status.value, [_json(m) for m in n.matches], list(n.evidence_refs)]
                for n in observations if n.observation_id not in direct_observation_ids],
            precursor_observations_ref="precursor_losses"),
        computation_summary=dict(status_counts=dict(Counter(c.status.value for c in card.fragment_computations)),
            computed_peak_count=len(card.coverage.computed_peak_ids), not_computed_peak_count=len(card.coverage.not_computed_peak_ids)),
        fragment_support=[dict(_pick(row, ("formula_candidate_id", "precursor_hypothesis_id", "matched_peak_count", "candidate_count",
            "strong_matched_peak_ids", "strict_strong_matched_peak_ids", "expanded_strong_matched_peak_ids",
            "strict_matched_peak_count", "expanded_matched_peak_count")),
            weak_matched_peak_count=len(row["weak_matched_peak_ids"]),
            evidence_refs=list(dict.fromkeys(e for c in card.fragment_computations if c.formula_candidate_id==row["formula_candidate_id"]
                                            for e in c.evidence_refs))) for row in payload["fact_card"]["fragment_summary"]["by_formula"]],
        predicted_isotopes=dict(status="theoretical_only_not_observed_evidence", formula_count=len(card.isotope_predicted),
            details_ref="fact_card_evidence.json#/isotope_predicted"),
        scope="仅S6视图：全部候选身份及活动状态保留；全部强峰、已归属/讨论峰、未解释强峰及暴露关系的端点保留；省略明细不等于无匹配、噪声或化学排除",
        details_ref="fact_card_evidence.json", model_can_fetch_omitted_details=False)


def project_report_input(payload, state, *, retry_level=0):
    """Compact model input only; mandatory assignments and validators stay intact."""
    # The character counts below are themselves visible in the request.
    payload = model_view(payload)
    fields = ("fact_card", "formula_assessment", "scaffolds", "modifications", "peak_analysis",
              "fragment_relationships", "evidence_sources", "allowed_evidence_ids", "derived_precursor_losses",
              "precursor_losses", "rules", "experience_retrievals", "experience_hits", "structures",
              "structure_validation_summary", "candidate_score_inputs")
    before = {key: _size(payload.get(key)) for key in fields}
    original_size = _size(payload)
    view = dict(payload)
    view["formula_assessment"] = _formula_assessment(state.formula_assessment)
    view["scaffolds"], view["modifications"] = _plans(payload)
    peak_rows, relations, protected, fragments, observations = _peak_view(state, view)
    view["peak_analysis"] = peak_rows
    if any("program_composition_assignment" in row["columns"] for row in peak_rows):
        view["program_composition_scope"] = (
            "program_composition_assignment是程序独立核验的组成，不计入模型归属覆盖率。"
            "同分子式同前体共享的严格差量对各亚型均成立。不能因某候选抄录更多组成关系就判定其亚型更可靠。"
            "比较亚型需独立区分证据，机制及位置未核实则明确保留。")
    view["fragment_relationships"] = relations
    budget_level=min(2,1+retry_level)
    compact_report_extras(view, state, protected, fragments, observations, budget_level)
    view["fact_card"] = _fact_view(state, view, protected, fragments, observations)
    if retry_level:
        view["timeout_repair_task"] = dict(previous_read_timeouts=retry_level,
            task="上次未收到模型回复，本次改用更小证据视图。综合全部候选并保留反对证据和不确定性，不重做枚举，不把省略明细当作不存在。",
            output_contract="仍覆盖全部report_targets及五个分析主题，逐句保留真实证据引用")
    known = {row["evidence_id"]: row for row in payload["evidence_sources"]}
    used = set()
    for text in _strings({key: value for key, value in view.items() if key not in ("evidence_sources", "allowed_evidence_ids")}):
        if text in known:
            used.add(text)
        used.update(ref for ref in re.findall(r"(?<![A-Za-z0-9_-])(?:call-|rule-|input-)[A-Za-z0-9_-]+", text) if ref in known)
    view["evidence_sources"] = [_pick(known[eid], ("evidence_id", "kind", "reference", "description")) for eid in sorted(used)]
    view["allowed_evidence_ids"] = sorted(used)
    after = {key: _size(view.get(key)) for key in fields}
    view["s6_input_view"] = dict(version=VIEW_VERSION, before_characters=before, after_characters=after,
        timeout_retry_level=retry_level, budget_level=budget_level, mode="compact_from_first_request",
        payload_before_characters=original_size, payload_after_characters=_size(view),
        full_evidence_source_count=len(known), sent_evidence_source_count=len(used),
        changed_categories=["fact_card", "formula_assessment", "scaffold_and_modification", "peak_and_path", "evidence_index",
            "derived_losses", "merged_rule_budget", "experience", "structure_and_score_metadata"],
        unchanged_categories=["original_state", "candidate_ids", "report_targets", "output_schema", "dimension_scores_and_weights", "validation_constraints"],
        boundary="这是发送视图，不改State和事实卡；引用仅来自本请求白名单。省略项不表示排除；详情路径只供审计，模型不能自动读取。pass只表示对应程序约束通过，不确认机理/位置/身份。字符数不是token数。")
    return view
