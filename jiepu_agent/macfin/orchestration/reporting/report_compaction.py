"""Bound S6 evidence views; keep candidate coverage and numerical checks intact."""
from collections import Counter, defaultdict
import json
import re

from ..llm import is_stage_protocol
from ..llm.rule_context import complete_sections


def _pick(row, names):
    return {key: row[key] for key in names if key in row}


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
    return [_pick(r, ("check_id", "status", "evidence_refs", "failure_scope", "reason")
                  if r.get("status") != "pass" else ("check_id", "status", "evidence_refs")) for r in rows]


def _complete_excerpt(text, terms, budget):
    """Keep applicability/exception sections with any selected rule, never slice prose."""
    if len(text) <= budget:
        return text, False
    blocks = list(dict.fromkeys(b.strip() for b in re.split(r"(?m)(?=^#{1,4} )", text) if b.strip()))
    guards = [b for b in blocks if re.search(r"适用|限制|边界|注意|例外|scope|limit|caution|exception",
                                            b.splitlines()[0], re.I)]
    guard_size = len("\n\n".join(guards))
    if guard_size > budget:
        return "", True
    remaining = [b for b in blocks if b not in guards]
    selected, _, _ = complete_sections("\n\n".join(remaining), terms,
                                       max(0, budget-guard_size-(2 if guards else 0)))
    chosen = set(guards + ([b.strip() for b in re.split(r"(?m)(?=^#{1,4} )", selected) if b.strip()] if selected else []))
    excerpt = "\n\n".join(b for b in blocks if b in chosen)
    # Guard text alone may describe a prohibition; it is still useful and is
    # explicitly marked partial, never treated as the full original rule.
    return excerpt, True


def _rules(view, state, retry_level):
    budget = (12000, 8000, 5000)[min(retry_level, 2)]
    per_file = (4000, 2800, 2000)[min(retry_level, 2)]
    cited = set()
    terms = ["适用", "限制", "例外", "不可区分", "条件"]
    for result in (state.scaffold_assessment, state.modification_assessment):
        if not result:
            continue
        for candidate in result.candidates:
            if getattr(candidate, "subtype", None):
                terms.append(candidate.subtype)
            terms.extend(m.name for m in getattr(candidate, "modifications", ()))
            for assignment in candidate.peak_assignments:
                cited.update(assignment.rule_refs)
                for text in _strings(assignment.model_dump(mode="json")):
                    terms.extend(re.findall(r"\b[A-Z]{1,5}-\d+\b", text))
            if candidate.analysis:
                for claim in candidate.analysis.supports + candidate.analysis.cautions:
                    cited.update(claim.evidence_refs)
    original = list({r["evidence_id"]: r for r in view.get("rules", ())}.values())
    ordered = sorted(enumerate(original), key=lambda pair: (pair[1]["evidence_id"] not in cited, pair[0]))
    selected = {}; deferred = []; partial = []; used = 0
    for _, rule in ordered:
        rid = rule["evidence_id"]
        if is_stage_protocol(rule["source"]):
            deferred.append(dict(evidence_id=rid, reason="同一阶段协议已在system提示词中，不重复正文"))
            continue
        excerpt, omitted = _complete_excerpt(rule["excerpt"], terms, min(per_file, budget-used))
        if not excerpt:
            deferred.append(dict(evidence_id=rid, reason="合并后规则预算；未发送正文不表示规则不适用"))
            continue
        selected[rid] = dict(rule, excerpt=excerpt)
        used += len(excerpt)
        if omitted:
            partial.append(rid)
    view["rules"] = [selected[r["evidence_id"]] for r in original if r["evidence_id"] in selected]
    view["report_rule_selection"] = dict(total_character_budget=budget, sent_characters=used,
        original_count=len(original), sent_count=len(selected), partial_excerpt_ids=partial, deferred=deferred,
        scope="只解释本次完整发送条款；未发送条款不可据空缺作化学否决，上游已有引用不等于本次可扩展解释")
    manifest = dict(view.get("context_manifest") or {})
    for key in ("injected", "inherited_rules"):
        manifest[key] = [dict(row, characters=len(selected[row["evidence_id"]]["excerpt"]),
                              report_excerpt_reselected=row["evidence_id"] in partial)
                         for row in manifest.get(key, ()) if row["evidence_id"] in selected]
    manifest["report_rule_selection_ref"] = "report_rule_selection"
    view["context_manifest"] = manifest


def _losses(view, state, protected, fragments, observations, retry_level):
    card = state.facts_result.fact_card
    fragment_map = {f.candidate_id: f for f in card.fragment_formula_candidates}
    relations = state.scaffold_assessment.fragment_relationships if state.scaffold_assessment else None
    pool = [dict(r.model_dump(mode="json"), evidence_refs=list(dict.fromkeys((*r.evidence_refs, *relations.evidence_refs))))
            for r in relations.formula_loss_candidates if r.from_fragment_id is None] if relations else []
    referenced = set()
    for score in view.get("candidate_score_inputs", ()):
        peak = score["dimensions"]["peak_explainability"]
        support = [*peak.get("branch_support", ()), *peak.get("graph_contrast", {}).get("support", ()),
                   *peak.get("kg_contrast", {}).get("support", ())]
        for item in support + [s["corroboration"] for s in support if s.get("corroboration")]:
            referenced.add(item["loss_id"])
    for result in (state.scaffold_assessment, state.modification_assessment):
        if result:
            audits = list(getattr(result, "peak_audits", ()))
            for candidate in result.candidates:
                referenced.update(a.loss_candidate_id for a in candidate.peak_assignments if a.loss_candidate_id)
                if getattr(candidate, "peak_audit", None):
                    audits.append(candidate.peak_audit)
                if candidate.analysis:
                    for text in _strings(candidate.analysis.model_dump(mode="json")):
                        referenced.update(re.findall(r"floss-[0-9a-f]{12}", text))
            referenced.update(a.loss_candidate_id for audit in audits for row in audit.rows
                              for a in (row.assignment, row.program_composition_assignment)
                              if a and a.loss_candidate_id)
    groups = defaultdict(list)
    for row in pool:
        fragment = fragment_map.get(row["to_fragment_id"])
        if fragment:
            groups[(row["formula_candidate_id"], fragment.peak_id)].append(row)
    def rank(row):
        return (row.get("library_match_status") != "available", float(row["error_mda"]), row["candidate_id"])
    for rows in groups.values():
        rows.sort(key=rank)
    selected_ids = {r["candidate_id"] for r in pool if r["candidate_id"] in referenced}
    # One real alternative per protected peak/parent plus every actual assignment
    # is mandatory, even when this exceeds the soft row budget.
    selected_ids.update(rows[0]["candidate_id"] for (_, pid), rows in groups.items() if pid in protected)
    soft_limit = (48, 24, 16)[min(retry_level, 2)]
    for row in sorted(pool, key=rank):
        if len(selected_ids) >= soft_limit:
            break
        selected_ids.add(row["candidate_id"])
    selected = [r for r in pool if r["candidate_id"] in selected_ids]
    columns = ("candidate_id", "observation_id", "formula_candidate_id", "from_fragment_id",
               "to_fragment_id", "loss_formula", "exact_mass", "error_mda", "library_match_status", "evidence_refs")
    view["derived_precursor_losses"] = dict(columns=list(columns),
        rows=[[r.get(key) for key in columns] for r in selected])
    view["derived_loss_selection"] = dict(total_count=len(pool), sent_count=len(selected),
        soft_row_budget=soft_limit, mandatory_overflow=max(0, len(selected)-soft_limit),
        omitted_count=len(pool)-len(selected),
        by_formula=[dict(formula_candidate_id=fid, total_count=sum(len(rows) for (parent, _), rows in groups.items() if parent == fid),
            sent_count=sum(r["formula_candidate_id"] == fid for r in selected)) for fid in dict.fromkeys(r["formula_candidate_id"] for r in pool)],
        scope="保留所有已归属差量及强峰/讨论峰逐母式代表关系；其余仅预算省略，不表示唯一组成、无匹配或化学排除")
    for row in selected:
        fragments.add(row["to_fragment_id"])
        observations.add(row["observation_id"])
    source = view.get("precursor_losses", ())
    kept = [r for r in source if r["observation_id"] in observations or r["to_peak_id"] in protected]
    for row in source:
        if len(kept) >= (32, 16, 8)[min(retry_level, 2)]:
            break
        if row not in kept:
            kept.append(row)
    view["precursor_loss_selection"] = dict(total_count=len(source), sent_count=len(kept),
        omitted_count=len(source)-len(kept), scope="已引用观测及受保护峰不省略，其他观测仍保存在完整事实卡")
    view["precursor_losses"] = [_pick(r, ("observation_id", "precursor_hypothesis_id", "from_peak_id", "to_peak_id",
        "delta_da", "tolerance_mda", "match_status", "matches", "evidence_refs")) for r in kept]


def _repeated_data(view, retry_level):
    # Keep exactly the numerical inputs finalize_score reads. Final scores and
    # full feature/audit records are independently generated from original State.
    view["candidate_score_inputs"] = [dict(candidate_id=r["candidate_id"], weights=r["weights"],
        model_self_counts=r.get("model_self_counts", True), assembly_role=r.get("assembly_role"),
        ranking_tier=r.get("ranking_tier"),
        dimensions={key: _pick(value, ("score", "status", "reason", "evidence_refs"))
                    for key, value in r["dimensions"].items()}) for r in view.get("candidate_score_inputs", ())]
    structures = []; definitions = []
    for row in view.get("structures", ()):
        item = _pick(row, ("candidate_id", "modification_candidate_id", "smiles", "generation_source", "computed_formula",
                           "smiles_validity", "formula_match", "stereo_ambiguity", "evidence_refs", "analysis"))
        item["checks"] = _checks(row.get("checks", ()))
        features = row.get("structure_features")
        if features:
            item["structure_features"] = _pick(features, ("version", "counts", "report_counts", "atom_indices",
                "core_counts", "added_modifications", "expected_counts", "consistency_status", "evidence_refs", "scope", "reasons"))
            definition = features.get("definitions", {})
            if definition not in definitions:
                definitions.append(definition)
            item["structure_features"]["definitions_ref"] = "structure_feature_definitions["+str(definitions.index(definition))+"]"
        structures.append(item)
    view["structures"] = structures
    view["structure_feature_definitions"] = definitions
    for attempt in view.get("structure_validation_summary", ()):
        for candidate in attempt.get("candidates", ()):
            candidate["checks"] = _checks(candidate.get("checks", ()))
    experiences = []
    for row in view.get("experience_retrievals", ()):
        item = _pick(row, ("stage", "status", "reason", "snapshot_sha256", "evidence_refs", "hit_sha256s"))
        item["backend_status_counts"] = dict(Counter(str(c.get("tool"))+":"+str(c.get("status")) for c in row.get("backend_calls", ())))
        experiences.append(item)
    view["experience_retrievals"] = experiences
    budget = (6000, 3000, 1500)[min(retry_level, 2)]
    terms = [s.get("subtype", "") for s in view.get("scaffolds", ())]
    hits = []; seen = set(); omitted = []
    for row in view.get("experience_hits", ()):
        identity = row.get("sha256") or json.dumps(row, ensure_ascii=False, sort_keys=True)
        if identity in seen:
            continue
        seen.add(identity)
        item = _pick(row, ("category", "title", "path", "sha256", "source_evidence_refs",
                           "experience_kind", "validation_status", "smiles_checks", "truncated"))
        excerpt, partial = _complete_excerpt(row.get("excerpt", ""), terms, min(1500, budget))
        budget -= len(excerpt)
        item.update(excerpt=excerpt, excerpt_omitted_or_partial=partial,
                    scope="历史线索，不是本谱实测或确证；未发送段落不能自行读取")
        if partial:
            omitted.append(row.get("sha256"))
        hits.append(item)
    view["experience_hits"] = hits
    view["experience_projection"] = dict(partial_or_omitted_sha256s=omitted,
        note="每条经验身份/来源保留一次，原召回过程及全文见日志；省略不是反证")


def compact_report_extras(view, state, protected, fragments, observations, retry_level=0):
    _losses(view, state, protected, fragments, observations, retry_level)
    _rules(view, state, retry_level)
    _repeated_data(view, retry_level)
