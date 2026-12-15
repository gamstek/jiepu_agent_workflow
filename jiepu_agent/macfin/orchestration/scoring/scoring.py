"""Provisional, configurable evidence points. No labels, new tools or model calls.

Missing dimensions stay null and earn no points; coverage and the unverified
weight are reported separately. Scores rank retained candidates only and never
authorize a structure or reject a chemical family.
"""
import json
import math
from pathlib import Path

from ..assembly.assembly_scope import assembly_roles
from .branch_contrast import branch_support
from ..reporting.candidate_display import CandidateLabels
from .candidate_ranking import assign_tiers, score_value
from .kg_contrast import compare_kg_graphs, kg_context
from ..core.routing import usable_modification, usable_structure
from ..scaffold.scaffold_composition_evidence import modification_loss_index
from .structure_contrast import compare_tied_graphs

CONFIG_PATH=Path(__file__).resolve().parents[3]/"config/workflow_scoring.json"
DIMENSIONS={"model_self":"大模型自评","chemical_evidence":"化学知识证据",
    "predicted_spectrum":"预测谱图吻合","peak_explainability":"峰可解释性",
    "formula_accuracy":"分子式准确度","spectrum_quality":"谱图质量"}


def load_scoring_config(path=None):
    cfg=json.loads(Path(path or CONFIG_PATH).read_text(encoding="utf-8"))
    expected={"weights":set(DIMENSIONS),
        "chemical_points":{"rule_support","diagnostic_channels","composition_balance","core_consistency"},
        "quality_points":{"observed_ms1","input_metadata","strong_peak_count","computed_intensity_coverage"}}
    for key,keys in expected.items():
        values=cfg[key]
        if set(values)!=keys or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v<0 for v in values.values()) or abs(sum(values.values())-100)>1e-9:
            raise ValueError(key+"必须包含规定项目，非负且合计100")
    if set(cfg["assignment_factors"])!={"strong","medium","weak","unspecified"} or any(
        not isinstance(v,(int,float)) or not math.isfinite(v) or not 0<=v<=1 for v in cfg["assignment_factors"].values()):
        raise ValueError("峰归属系数须为0—1")
    for key in ("min_strong_peak_count","strong_threshold_pct","fallback_ppm_tolerance"):
        if not isinstance(cfg[key],(int,float)) or not math.isfinite(cfg[key]) or cfg[key]<=0:
            raise ValueError(key+"须为正数")
    if not isinstance(cfg.get("version"),str) or not cfg["version"]:raise ValueError("评分配置缺少version")
    for flag in ("graph_contrast", "kg_contrast", "branch_contrast"):
        if type(cfg.get(flag, False)) is not bool:
            raise ValueError(flag + " 必须是布尔值")
    margin = cfg.get("graph_min_margin", 0)
    if type(margin) not in (float, int) or not math.isfinite(margin) or not 0 <= margin <= 100:
        raise ValueError("graph_min_margin 必须为 0 到 100 之间的总分分差")
    return cfg


def _dimension(score,reason,refs=(),**details):
    return dict(score=None if score is None else round(max(0,min(100,float(score))),4),
        status="unavailable" if score is None else "available",reason=reason,
        evidence_refs=list(dict.fromkeys(refs)),**details)


def _check(candidate,suffix):
    checks=getattr(candidate,"consistency_checks",())+getattr(candidate,"evaluation_checks",())+getattr(candidate,"checks",())
    return next((c for c in checks if c.check_id.endswith(":"+suffix)),None)


def _quality(card,cfg,formula=None):
    spectrum=card.spectrum
    hypothesis=next((h for h in card.precursor_hypotheses if formula and h.hypothesis_id==formula.precursor_hypothesis_id),None)
    precursor=float(hypothesis.mz) if hypothesis else float(spectrum.precursor_mz) if spectrum.precursor_mz is not None else None
    products=[p for p in spectrum.peaks if precursor is None or float(p.mz)<precursor-.01]
    strong=sum(float(p.relative_intensity_pct)>cfg["strong_threshold_pct"] for p in products)
    total=sum(float(p.relative_intensity_pct) for p in products)
    computed=set(hypothesis.computed_peak_ids if hypothesis and card.formula_searches else card.coverage.computed_peak_ids)
    coverage=sum(float(p.relative_intensity_pct) for p in products if p.peak_id in computed)/total if total else 0
    factors=dict(observed_ms1=1 if card.isotope_observed.status=="available" else 0,
        input_metadata=1 if precursor is not None and spectrum.declared_adduct else 0,
        strong_peak_count=min(1,strong/cfg["min_strong_peak_count"]),computed_intensity_coverage=coverage)
    return _dimension(sum(cfg["quality_points"][k]*v for k,v in factors.items()),
        "输入可用性代理：实测MS1同位素可用性、声明字段、强峰数量和计算强度覆盖；不是信噪比或仪器质量测量",
        card.isotope_observed.evidence_refs,components=factors,strong_product_count=strong,
        observed_ms1_status=card.isotope_observed.status.value)


def _rule_refs(row, blocked=None):
    if (row.status != "proposed" or not row.assignment or row.evidence_layers.ion_formula != "pass"
            or row.evidence_layers.rule_applicability != "pass" or any(c.status == "fail" for c in row.checks)):
        return set()
    checked = {ref for check in row.checks if check.status == "pass" and check.target_id == row.peak_id
               and check.check_id.startswith(row.peak_id + ":rule-") for ref in check.evidence_refs}
    refs = checked & set(row.assignment.rule_refs)
    if blocked and row.peak_id in blocked:
        refs &= {c.rule_ref for c in row.assignment.rule_claims if c.rule_key not in blocked[row.peak_id]}
    return refs


def _audited_rules(state, scaffold, modification, eligible_refs, blocked=None):
    audits = [audit for audit in state.scaffold_assessment.peak_audits
              if scaffold and audit.target_id == scaffold.candidate_id] if state.scaffold_assessment else []
    if modification and modification.peak_audit and modification.peak_audit.target_id == modification.candidate_id:
        audits.append(modification.peak_audit)
    strict_peaks, expanded_peaks, refs = set(), set(), set()
    for audit in audits:
        if not audit.evidence_refs:
            continue
        for row in audit.rows:
            used = _rule_refs(row, blocked) & eligible_refs
            if used and row.mass_match_tier in ("strict", "expanded"):
                (strict_peaks if row.mass_match_tier == "strict" else expanded_peaks).add(row.peak_id)
                refs.update(used)
                refs.update(audit.evidence_refs)
    intensities = {p.peak_id: p.relative_intensity_pct for p in state.facts_result.fact_card.spectrum.peaks}
    def order(pid):
        return -intensities.get(pid, 0), pid
    return sorted(strict_peaks, key=order), sorted(expanded_peaks - strict_peaks, key=order), sorted(refs)


def _chemical(state,scaffold,modification,structure,cfg,eligible_rule_refs,blocked=None):
    strict, expanded, refs = _audited_rules(state, scaffold, modification, eligible_rule_refs, blocked)
    checks={"diagnostic_channels":_check(scaffold,"diagnostic_channels"),
        "composition_balance":_check(modification,"balance"),"core_consistency":_check(structure,"core_substructure")}
    usable_check = {k: bool(c and c.status == "pass" and c.evidence_refs) for k,c in checks.items()}
    factors = {k: int(passed) for k, passed in usable_check.items()}
    factors["rule_support"] = 1 if strict else cfg["assignment_factors"]["weak"] if expanded else 0
    # A reference hit is never a second vote for the same checked clause.
    factors["diagnostic_channels"] = int(usable_check["diagnostic_channels"] and len(strict) >= 2)
    allocated = {}
    if strict or expanded:
        allocated[(strict or expanded)[0]] = "rule_support"
    if factors["diagnostic_channels"]:
        allocated[strict[1]] = "diagnostic_channels"
    return _dimension(sum(cfg["chemical_points"][k]*v for k,v in factors.items()),
        "条款须绑定已审计碎片。诊断项另需独立严格峰；孤立参考表命中只作提示。"
        "组成平衡和图拓扑是候选检查，位点与裂解机制仍待验证。",
        refs+[r for c in checks.values() if c for r in c.evidence_refs],point_factors=factors,
        strict_rule_peak_ids=strict, expanded_rule_peak_ids=expanded, allocated_peak_ids=allocated,
        **({"kg_structure_mismatch": {p: sorted(keys) for p, keys in blocked.items()}} if blocked else {}),
        components={"rule_support":"strict" if strict else "expanded" if expanded else "not_recorded",
            **{k:c.status.value if c else "not_run" for k,c in checks.items()},
            "diagnostic_channels": "audited" if factors["diagnostic_channels"] else
                "reference_hit" if usable_check["diagnostic_channels"] else "unverified"})


def _peaks(modification,cfg,*,formula_audits=(),eligible_rule_refs=(),chemical=None,offers=(),blocked=None):
    audit=modification.peak_audit if modification else None
    if not audit:return _dimension(None,"没有该修饰方案的峰归属审计")
    rows=[r for r in audit.rows if r.is_strong and r.status!="precursor"]
    basis="strong_products"
    if not rows and audit.spectrum_profile.get("weak_fragmentation"):
        rows=[r for r in audit.rows if r.status!="precursor" and r.relative_intensity_pct>0]
        basis="weak_products_fallback"
    total=sum(float(r.relative_intensity_pct) for r in rows)
    if not total:return _dimension(None,"没有可评价的强碎片峰",audit.evidence_refs)
    factors=cfg["assignment_factors"]
    composition_ids, shared_refs = set(), set()
    evaluated_ids = {r.peak_id for r in rows}
    for peer in formula_audits or (audit,):
        matches = {r.peak_id for r in peer.rows if r.peak_id in evaluated_ids
                   and r.status == "composition_supported" and r.assignment
                   and r.mass_match_tier == "strict" and r.evidence_layers.ion_formula == "pass"
                   and r.evidence_layers.element_difference == "pass" and not any(c.status == "fail" for c in r.checks)}
        if matches and peer.evidence_refs:
            composition_ids.update(matches)
            shared_refs.update(peer.evidence_refs)
    rule_refs = set(eligible_rule_refs)
    rule_peaks = [(r.peak_id, r.mass_match_tier) for r in rows if _rule_refs(r, blocked) & rule_refs]
    established = {peak_id for peak_id, tier in rule_peaks if tier == "strict"}
    expanded = {peak_id for peak_id, tier in rule_peaks if tier == "expanded"}
    rule_factor = factors["weak"] if basis == "weak_products_fallback" else factors["strong"]
    intensity = {r.peak_id: float(r.relative_intensity_pct) for r in rows}
    allocated = chemical["allocated_peak_ids"] if chemical else {}
    # A large product can be worth more in the intensity budget. Keep the
    # larger of the two routes, including when one dimension is configured off.
    if chemical:
        established.update(set(chemical["strict_rule_peak_ids"]) & evaluated_ids)
        expanded.update(set(chemical["expanded_rule_peak_ids"]) & evaluated_ids)
        for pid, key in list(allocated.items()):
            factor = rule_factor if pid in established else factors["weak"]
            peak_value = cfg["weights"]["peak_explainability"] * intensity.get(pid, 0) * factor / total
            weight = cfg["chemical_points"][key] * chemical["point_factors"][key]
            if peak_value > cfg["weights"]["chemical_evidence"] * weight / 100:
                del allocated[pid]
                chemical["point_factors"][key] = 0
                chemical["components"][key] = "credited_in_peaks"
                chemical["score"] = round(chemical["score"] - weight, 4)
                shared_refs.update(chemical["evidence_refs"])
    credits = {}
    for pid in intensity:
        if pid in allocated:
            continue
        if pid in established:
            credits[pid] = dict(kind="audited_rule", factor=rule_factor)
        elif pid in expanded or pid in composition_ids:
            credits[pid] = dict(kind="expanded_rule" if pid in expanded else "composition", factor=factors["weak"])
    support = {}
    if basis == "strong_products":
        # Offers compete for a single intensity-weighted allowance. The higher
        # factor replaces the lower one. One chain has only one paid endpoint.
        for offer in offers:
            pid = offer["peak_id"]
            if pid not in intensity or pid in allocated or pid in expanded or pid in established:
                continue
            target = factors["medium"]
            # Do not silently award a missing shared-composition baseline.
            factor = target if pid in composition_ids else target - factors["weak"]
            if factor <= credits.get(pid, {}).get("factor", 0):
                continue
            credits[pid] = dict(kind=offer["kind"], factor=factor)
            support[pid] = offer
    # Allocate a diagnostic within the same peak budget, never in both
    # dimensions. If the chemical slot cannot hold it, keep it in peak points.
    used = [dict(o, factor=credits[pid]["factor"], intensity=intensity[pid], total_intensity=total)
            for pid, o in support.items()]
    for o in used:
        shared_refs.update(o["evidence_refs"])
    if chemical and used:
        available = [pid for pid, o in support.items() if o["kind"] != "methyl_pair"]
        cap = cfg["weights"]["chemical_evidence"] * cfg["chemical_points"]["diagnostic_channels"] / 100
        if available and cap and not chemical["point_factors"]["diagnostic_channels"]:
            pid = max(available, key=lambda k: (credits[k]["factor"], intensity[k], k))
            value = cfg["weights"]["peak_explainability"] * intensity[pid] * credits[pid]["factor"] / total
            if 0 < value <= cap:
                allocated[pid] = "diagnostic_channels"
                chemical["point_factors"]["diagnostic_channels"] = value / cap
                chemical["components"]["diagnostic_channels"] = credits.pop(pid)["kind"]
                chemical["score"] = round(chemical["score"] + cfg["chemical_points"]["diagnostic_channels"] * value / cap, 4)
                chemical["evidence_refs"] = sorted(set(chemical["evidence_refs"]) | set(support[pid]["evidence_refs"]))
            elif value > cap:
                chemical["components"]["diagnostic_channels"] = "credited_in_peaks"
    for item in used:
        item["allocated_to"] = allocated.get(item["peak_id"], "peak_explainability")
    earned = math.fsum(intensity[pid] * credit["factor"] for pid, credit in credits.items())
    return _dimension(100*earned/total,
        "同前体同分子式共享已审计的严格组成差量，避免按模型列举多少区分母核；逐母核计通过条款的严格峰。"
        "单峰择高。相对通道与成对差量上限medium，共享组成和弱谱按weak，缺共享基分只计差额。"
        "已拨入化学维度的峰不重复计分。条件支持不确认机理或位点。",
        (*audit.evidence_refs, *sorted(shared_refs)),strong_peak_count=sum(r.is_strong for r in rows),
        evaluated_peak_count=len(rows),evaluation_basis=basis,
        peak_credits=credits, branch_support=used, reserved_peak_ids=sorted(set(allocated) | {o["peak_id"] for o in used}),
        scored_rule_peak_ids=sorted(established - allocated.keys()),
        scored_composition_peak_ids=sorted(pid for pid, c in credits.items() if c["kind"] == "composition"),
        scored_expanded_rule_peak_ids=sorted(expanded - allocated.keys()),
        expanded_match_peak_ids=[r.peak_id for r in rows if r.mass_match_tier=="expanded"],
        unexplained_strong_peak_ids=list(audit.unexplained_strong_peak_ids))


def finalize_score(row,self_rating=None,self_source="S6模型自评"):
    """Can also combine S6's response with the precomputed score inputs."""
    result={**row,"dimensions":{k:dict(v) for k,v in row["dimensions"].items()}}
    score=score_value(self_rating)
    if not row.get("model_self_counts", True):
        result["dimensions"]["model_self"] = _dimension(None, "多结构比较只采用可追溯程序证据，原始自评单独展示",
            reported_score=float(score) if score is not None else None)
    else:
        result["dimensions"]["model_self"]=_dimension(float(score) if score is not None else None,
            self_source if score is not None else "模型未提供可比较的百分制自评；不从SMILES合法性派生自评")
    earned=sum(result["weights"][k]*v["score"]/100 for k,v in result["dimensions"].items() if v["score"] is not None)
    coverage=sum(result["weights"][k] for k,v in result["dimensions"].items() if v["score"] is not None)
    result.update(overall_score=round(earned,2),evidence_coverage_pct=round(coverage,4),
        missing_dimensions=[k for k,v in result["dimensions"].items() if v["score"] is None],
        calibrated=False,score_kind="provisional_evidence_points",
        missing_policy="缺失维度保持null，不给积分；总分不重新归一化，不把缺失当化学反证")
    return result


def score_candidates(state,*,selected_ids=None,assessments=None,configuration=None,predicted_results=None):
    cfg=configuration or load_scoring_config()
    report=state.validation_report
    selected=set(selected_ids if selected_ids is not None else report.selected_structure_ids if report else ())
    if not selected or not state.facts_result or not state.structure_candidates:return []
    assessments=assessments if assessments is not None else report.synthesis.candidate_assessments if report and report.synthesis else ()
    ratings={a.target_id:a for a in assessments if a.target_kind=="structure"}
    card=state.facts_result.fact_card
    scaffolds={c.candidate_id:c for c in state.scaffold_assessment.candidates} if state.scaffold_assessment else {}
    mods={c.candidate_id:c for c in state.modification_assessment.candidates} if state.modification_assessment else {}
    formulas={f.candidate_id:f for f in card.formula_candidates}
    out=[]
    branch_by_id = {}
    labels=CandidateLabels(state)
    prediction_evidence={e.evidence_id for e in card.evidence+state.evidence_registry if e.kind=="tool"
        and any(t in e.description.lower() for t in ("predict_spectrum","predict-spectrum","predicted_spectrum"))}
    eligible_rule_refs = {e.evidence_id for e in card.evidence+state.evidence_registry
                          if e.kind == "rule" and e.reference.startswith("skills/")}
    formula_audits = {}
    for mod in mods.values():
        scaffold = scaffolds.get(mod.scaffold_candidate_id)
        formula = formulas.get(scaffold.formula_candidate_id) if scaffold else None
        if formula and usable_modification(mod):
            formula_audits.setdefault((formula.formula, formula.precursor_hypothesis_id), []).append(mod.peak_audit)
    roles = assembly_roles(state.structure_candidates.candidates)
    entries = {}
    planned = []
    eligible = {}
    for structure in state.structure_candidates.candidates:
        if structure.candidate_id not in selected or not usable_structure(structure):continue
        mod=mods.get(structure.modification_candidate_id);sc=scaffolds.get(mod.scaffold_candidate_id) if mod else None
        formula=formulas.get(sc.formula_candidate_id) if sc else None
        planned.append((structure, mod, sc, formula))
        if formula and mod and usable_modification(mod):
            branch_by_id[structure.candidate_id] = formula.candidate_id
            entries.setdefault(formula.candidate_id, []).append((structure, mod, sc, formula))
        eligible[structure.candidate_id] = structure, mod, sc, formula
    kg, links, offers = {}, None, {}
    receipt = getattr(state.scaffold_assessment, "kg_decision_evidence", None)
    want_kg = bool(cfg.get("kg_contrast") and branch_by_id and receipt and (receipt.signals or receipt.screening_rows))
    want_branch = bool(cfg.get("branch_contrast") and any(len(group) > 1 for group in entries.values()))
    if want_kg or want_branch:
        # All contrasts operate on this immutable fact card in the same call.
        links = modification_loss_index(state.scaffold_assessment, card, set(branch_by_id.values()))
    if want_kg:
        kg = kg_context(state, {cid: (eligible[cid][0], eligible[cid][2]) for cid in branch_by_id}, links=links)
    if want_branch:
        offers = branch_support(state, entries, links, cfg)
    from rdkit import Chem
    for structure, mod, sc, formula in planned:
        cid = structure.candidate_id
        blocked = kg.get(cid, {}).get("blocked")
        quality=_quality(card,cfg,formula)
        tolerance=float(card.formula_search.ppm_tolerance) if card.formula_search else cfg["fallback_ppm_tolerance"]
        formula_score=_dimension(100*max(0,1-float(formula.ppm_abs)/tolerance),
            "前体ppm绝对误差线性计分：100×max(0,1−ppm/搜索容差)；目标来自当前推断分子式，不读取真实标签",
            formula.evidence_refs,ppm_abs=float(formula.ppm_abs),tolerance_ppm=tolerance) if formula else _dimension(None,"缺少可追溯目标分子式")
        predicted=_dimension(None,"预测谱验证未执行或无可追溯结果；不以谱库相似度替代")
        actual=(predicted_results or {}).get(cid,{})
        value=actual.get("similarity")
        if (actual.get("status")=="available" and actual.get("metric") in ("entropy_similarity","cosine")
                and isinstance(value,(int,float)) and math.isfinite(value) and 0<=value<=1
                and actual.get("evidence_refs") and set(actual["evidence_refs"])<=prediction_evidence):
            predicted=_dimension(100*value,"实测与实际预测谱的"+actual["metric"]+"相似度×100",actual["evidence_refs"])
        assessment=ratings.get(cid)
        mol = Chem.MolFromSmiles(structure.smiles)
        signals = offers.get(cid, ())
        chemical = _chemical(state,sc,mod,structure,cfg,eligible_rule_refs,blocked)
        row=dict(candidate_id=cid,**labels.metadata(cid),scoring_version=cfg["version"],
            assembly_role=roles[cid], canonical_smiles=Chem.MolToSmiles(mol) if mol else None,
            score_basis="audited_structure_evidence_v3" if (blocked or signals or kg.get(cid)) else "audited_structure_evidence_v1",
            weights=cfg["weights"], model_self_counts=len(selected)==1,
            dimensions=dict(model_self=_dimension(None,"等待模型自评"),chemical_evidence=chemical,
                predicted_spectrum=predicted,peak_explainability=_peaks(mod,cfg,
                    chemical=chemical, offers=signals, blocked=blocked,
                    formula_audits=formula_audits.get((formula.formula, formula.precursor_hypothesis_id), ()) if formula else (),
                    eligible_rule_refs=eligible_rule_refs),formula_accuracy=formula_score,spectrum_quality=quality))
        if hints := kg.get(cid, {}).get("conditional_channels"):
            row["dimensions"]["chemical_evidence"]["conditional_channels"] = hints
        if blocked:
            row["score_basis"] = "audited_structure_evidence_v3"
            row["dimensions"]["chemical_evidence"]["reason"] += "候选图与登记结构条件冲突的条款不参与该图评分。"
        out.append(finalize_score(row,assessment.model_self_rating_pct if assessment else None))
    if cfg.get("graph_contrast", False):
        audit = {}
        comparison = compare_tied_graphs(state, out, branch_by_id, cfg, links=links, audit=audit)
        for i, row in enumerate(out):
            cid = row["candidate_id"]
            if cid in audit.get("candidate_ids", ()):
                row["dimensions"]["peak_explainability"]["graph_review"] = audit
            if cid not in comparison:
                continue
            detail = comparison[cid]
            peaks = row["dimensions"]["peak_explainability"]
            detail["base_peak_score"] = peaks["score"]
            peaks["graph_contrast"] = detail
            peaks["score"] = min(100., round(peaks["score"] + detail["additional_peak_points"], 4))
            peaks["evidence_refs"] = sorted(set(peaks["evidence_refs"]).union(
                *(item["evidence_refs"] for item in detail["support"])))
            if detail["basis"] == "concordant_partitions":
                peaks["reason"] += "并列时多个不同元素分割支持同一候选子集，仅按弱线索比较。不能证明裂解路径或位点。"
            else:
                peaks["reason"] += "并列时按相同强峰在各图上的连通片段组成相容性比较。不能证明裂解路径或位点。"
            row["score_basis"] = "audited_structure_evidence_v3" if (kg.get(cid) or peaks.get("branch_support")) else "audited_structure_evidence_v2"
            assessment = ratings.get(cid)
            out[i] = finalize_score(row, assessment.model_self_rating_pct if assessment else None)
    if kg and cfg.get("graph_contrast"):
        comparison = compare_kg_graphs(state, out, branch_by_id, kg, cfg)
        for i, row in enumerate(out):
            cid = row["candidate_id"]
            if cid not in comparison:
                continue
            peaks = row["dimensions"]["peak_explainability"]
            detail = comparison[cid]
            peaks["kg_contrast"] = dict(detail, base_peak_score=peaks["score"])
            row["score_basis"] = "audited_structure_evidence_v3"
            if not detail["support"]:
                continue
            peaks["score"] = min(100., round(peaks["score"] + detail["additional_peak_points"], 4))
            peaks["evidence_refs"] = sorted(set(peaks["evidence_refs"]).union(
                *(item["evidence_refs"] for item in detail["support"])))
            peaks["reason"] += "同分支KG信号经实测强峰和候选图复核后提供差异支持，不确认位点。"
            assessment = ratings.get(cid)
            out[i] = finalize_score(row, assessment.model_self_rating_pct if assessment else None)
    assign_tiers(out, {c.candidate_id: c.modification_candidate_id for c in state.structure_candidates.candidates})
    return out
