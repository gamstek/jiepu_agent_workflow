"""Bounded model views aligned to target peaks; the full evidence is unchanged."""
import json
from collections import defaultdict

from .fragment_paths import topology_summary

RELATION_ROW_BUDGET=48
RELATION_CHARACTER_BUDGET=24000
PATH_VIEW_LIMIT=16


def bound_relation(row,fragments):
    result=dict(row)
    fragment=fragments[row["to_fragment_id"]]
    result["source_kind"]="precursor" if row["from_fragment_id"] is None else "fragment"
    result["assignment_fields"]=dict(peak_id=fragment.peak_id,fragment_candidate_id=fragment.candidate_id,
        loss_candidate_id=row["candidate_id"],loss_observation_id=row["observation_id"],
        explanation_basis="composition_relation",region="unknown")
    return result


def _scope_paths(data, card, active):
    hypotheses = {f.precursor_hypothesis_id for f in getattr(card, "formula_candidates", ()) if f.candidate_id in active}

    def in_scope(row, formula_ids):
        return ((not active or not formula_ids or not active.isdisjoint(formula_ids))
                and (not hypotheses or row.get("precursor_hypothesis_id") in hypotheses))

    # Filter before clipping: S4 can retain fewer formulas than S3.
    data["paths"] = [p for p in data["paths"] if in_scope(p, p["formula_candidate_ids"])][:PATH_VIEW_LIMIT]
    # Keep the detailed execution counters in the tool log and workflow state.
    if stats := data.get("search_stats"):
        data["search_stats"] = {key: stats[key] for key in (
            "expanded", "expansion_limit_reached", "paths_found", "stop_reason", "topology_complete"
        ) if stats.get(key) is not None}
    if data.get("branch_topology"):
        topology = [t for t in data["branch_topology"]
                    if in_scope(t, (t["formula_candidate_id"],) if t["formula_candidate_id"] else ())]
        data.update(topology_summary(topology), branch_topology=topology)
    if len(data["ambiguous_endpoint_pairs"]) > PATH_VIEW_LIMIT:
        data["ambiguous_endpoint_count"] = len(data["ambiguous_endpoint_pairs"])
        data["ambiguous_endpoint_pairs"] = data["ambiguous_endpoint_pairs"][:PATH_VIEW_LIMIT]
    visible = {tuple(pair) for pair in data["ambiguous_endpoint_pairs"]}
    for row in data.get("branch_topology", ()):
        row["ambiguous_endpoint_pairs"] = [pair for pair in row["ambiguous_endpoint_pairs"] if tuple(pair) in visible]


def relation_view(relations,card=None,active_formula_ids=(),*,row_budget=RELATION_ROW_BUDGET,character_budget=RELATION_CHARACTER_BUDGET):
    data=relations.model_dump(mode="json")
    active=set(active_formula_ids)
    _scope_paths(data, card, active)
    if card is None:
        rows=(r for r in data["formula_loss_candidates"] if not active or r["formula_candidate_id"] in active)
        data["formula_loss_candidates"]=sorted(rows,key=lambda r:(r["from_fragment_id"] is not None,r["error_mda"]))[:row_budget]
        return data
    fragments={f.candidate_id:f for f in card.fragment_formula_candidates}
    peaks={p.peak_id:p for p in card.spectrum.peaks}
    formula_ids=list(active_formula_ids) or list(dict.fromkeys(r["formula_candidate_id"] for r in data["formula_loss_candidates"]))
    rows=[r for r in data["formula_loss_candidates"] if r["formula_candidate_id"] in formula_ids and r["to_fragment_id"] in fragments]
    grouped=defaultdict(list)
    for row in rows:grouped[(row["formula_candidate_id"],fragments[row["to_fragment_id"]].peak_id)].append(row)
    def rank(row):
        source=fragments.get(row["from_fragment_id"])
        return (row["from_fragment_id"] is not None,row["library_match_status"]!="available",
                -float(peaks[source.peak_id].relative_intensity_pct) if source else -100,float(row["error_mda"]),row["candidate_id"])
    for options in grouped.values():options.sort(key=rank)
    precursor_limit=max((float(h.mz) for h in getattr(card,"precursor_hypotheses",())),default=float(card.spectrum.precursor_mz))
    strong=sorted((p for p in peaks.values() if p.relative_intensity_pct>3 and float(p.mz)<precursor_limit-.01),
                  key=lambda p:(-float(p.relative_intensity_pct),p.peak_id))
    # Cover one edge per strong-peak/formula group before spending rows on
    # alternatives. Round-robin formulas so abundant candidates cannot crowd out
    # another formula's strong peak. A precursor edge is first when available.
    groups=[(fid,p.peak_id) for p in strong for fid in formula_ids if (fid,p.peak_id) in grouped]
    # Reserve two distinct weak products per formula before alternative edges
    # for an already represented strong peak exhaust the existing row budget.
    weak=sorted((p for p in peaks.values() if 0<p.relative_intensity_pct<=3),
                key=lambda p:(-float(p.relative_intensity_pct),p.peak_id))
    weak_groups=[]
    for fid in formula_ids:
        weak_groups.extend([(fid,p.peak_id) for p in weak if (fid,p.peak_id) in grouped][:2])
    ordered=[grouped[g][0] for g in groups]
    ordered += [grouped[g][0] for g in weak_groups]
    ordered += [r for g in groups for r in grouped[g][1:]]
    ordered += sorted(rows,key=rank)
    selected=[];seen=set();size=2
    for row in ordered:
        if len(selected)>=row_budget:break
        if row["candidate_id"] in seen:continue
        item=bound_relation(row,fragments);length=len(json.dumps(item,ensure_ascii=False,separators=(",",":")))
        extra=length+(1 if selected else 0)
        if size+extra>character_budget:continue
        selected.append(item);seen.add(row["candidate_id"]);size+=extra
    provided={(r["formula_candidate_id"],r["assignment_fields"]["peak_id"]) for r in selected}
    data["formula_loss_candidates"]=selected
    deferred=[dict(formula_candidate_id=fid,peak_id=pid) for fid,pid in groups if (fid,pid) not in provided]
    missing=[dict(formula_candidate_id=fid,peak_id=p.peak_id) for p in strong for fid in formula_ids if (fid,p.peak_id) not in grouped]
    data["relation_selection"]=dict(row_budget=row_budget,character_budget=character_budget,selected_characters=size,
        total_active_candidates=len(rows),provided_count=len(selected),
        coverage_list_budget=48,deferred_strong_count=len(deferred),deferred_strong_peaks=deferred[:48],
        strong_peaks_without_candidates_count=len(missing),strong_peaks_without_candidates=missing[:48],
        weak_combination_peak_groups=[dict(formula_candidate_id=fid,peak_id=pid,provided=(fid,pid) in provided) for fid,pid in weak_groups],
        scope="优先强峰覆盖，再为每个母式选最多2个不同弱峰的基础关系，然后补替代边；不增加行数/字符预算。assignment_fields须整体引用；预算省略不等于化学否决，关系仍需审计")
    return data
