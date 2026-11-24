"""Provisional, configurable evidence points. No labels, new tools or model calls.

Missing dimensions stay null and earn no points; coverage and the unverified
weight are reported separately. Scores rank retained candidates only and never
authorize a structure or reject a chemical family.
"""
import json
import math
from pathlib import Path

from .candidate_ranking import score_value
from .candidate_display import CandidateLabels
from .routing import usable_structure

CONFIG_PATH=Path(__file__).resolve().parents[2]/"config/workflow_scoring.json"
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


def _chemical(card,state,scaffold,modification,structure,assessment,cfg):
    eligible={e.evidence_id for e in card.evidence+state.evidence_registry
              if e.kind=="rule" and e.reference.startswith("skills/")}
    cited=set()
    for candidate in (scaffold,modification,structure):
        if candidate is None:continue
        cited.update(getattr(candidate,"evidence_refs",()))
        for a in getattr(candidate,"peak_assignments",()):cited.update(a.rule_refs)
        if candidate.analysis:
            for s in candidate.analysis.supports:cited.update(s.evidence_refs)
    # Final wording must not earn extra chemistry points merely by citing more
    # rules. Only the S3-S5 evidence chain contributes to this dimension.
    # A file citation alone is not evidence that a particular rule supported
    # this assignment. Only explicit program-checked clauses earn this part.
    verified={ref for row in (modification.peak_audit.rows if modification and modification.peak_audit else ())
        if row.assignment and not any(check.status=="fail" for check in row.checks)
        for check in row.checks if check.status=="pass" for ref in check.evidence_refs}
    rules=sorted(cited&eligible&verified)
    checks={"diagnostic_channels":_check(scaffold,"diagnostic_channels"),
        "composition_balance":_check(modification,"balance"),"core_consistency":_check(structure,"core_substructure")}
    factors={"rule_support":1 if rules else 0}
    factors.update({k:1 if c and c.status=="pass" else 0 for k,c in checks.items()})
    strict_rule_support=any(r.mass_match_tier=="strict" and r.evidence_layers.rule_applicability=="pass"
        and not any(c.status=="fail" for c in r.checks)
        for r in (modification.peak_audit.rows if modification and modification.peak_audit else ()))
    if not strict_rule_support:
        for key in ("rule_support","diagnostic_channels"):
            factors[key]=min(factors[key],cfg["assignment_factors"]["weak"])
    return _dimension(sum(cfg["chemical_points"][k]*v for k,v in factors.items()),
        "按程序核对的Skill条款、母核诊断通道、组成平衡、结构母核一致性计分；缺少严格离子式支持的规则/通道积分上限为weak系数，仅引用文件不获得条款积分；仍非机制确证",
        rules+[r for c in checks.values() if c for r in c.evidence_refs],point_factors=factors,
        components={"rule_support":"recorded" if rules else "not_recorded",
            **{k:c.status.value if c else "not_run" for k,c in checks.items()}})


def _peaks(modification,cfg):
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
    earned=sum(float(r.relative_intensity_pct)*min(factors.get(r.assignment.confidence_level,factors["unspecified"]),
        factors["weak"] if r.status=="composition_supported" or r.mass_match_tier!="strict" or basis=="weak_products_fallback" else 1)
        for r in rows if r.assignment is not None and not any(c.status=="fail" for c in r.checks))
    return _dimension(100*earned/total,
        "优先强碎片峰强度加权，无强峰且弱谱代理成立时用弱碎片；仅组成关系、扩展/未分级质量命中或纯弱谱评价的系数不高于weak；非独立机理验证",
        audit.evidence_refs,strong_peak_count=sum(r.is_strong for r in rows),evaluated_peak_count=len(rows),evaluation_basis=basis,
        expanded_match_peak_ids=[r.peak_id for r in rows if r.mass_match_tier=="expanded"],
        unexplained_strong_peak_ids=list(audit.unexplained_strong_peak_ids))


def finalize_score(row,self_rating=None,self_source="S6模型自评"):
    """Can also combine S6's response with the precomputed score inputs."""
    result={**row,"dimensions":{k:dict(v) for k,v in row["dimensions"].items()}}
    score=score_value(self_rating)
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
    labels=CandidateLabels(state)
    prediction_evidence={e.evidence_id for e in card.evidence+state.evidence_registry if e.kind=="tool"
        and any(t in e.description.lower() for t in ("predict_spectrum","predict-spectrum","predicted_spectrum"))}
    for structure in state.structure_candidates.candidates:
        if structure.candidate_id not in selected or not usable_structure(structure):continue
        mod=mods.get(structure.modification_candidate_id);sc=scaffolds.get(mod.scaffold_candidate_id) if mod else None
        formula=formulas.get(sc.formula_candidate_id) if sc else None
        quality=_quality(card,cfg,formula)
        tolerance=float(card.formula_search.ppm_tolerance) if card.formula_search else cfg["fallback_ppm_tolerance"]
        formula_score=_dimension(100*max(0,1-float(formula.ppm_abs)/tolerance),
            "前体ppm绝对误差线性计分：100×max(0,1−ppm/搜索容差)；目标来自当前推断分子式，不读取真实标签",
            formula.evidence_refs,ppm_abs=float(formula.ppm_abs),tolerance_ppm=tolerance) if formula else _dimension(None,"缺少可追溯目标分子式")
        predicted=_dimension(None,"预测谱验证未执行或无可追溯结果；不以谱库相似度替代")
        actual=(predicted_results or {}).get(structure.candidate_id,{})
        value=actual.get("similarity")
        if (actual.get("status")=="available" and actual.get("metric") in ("entropy_similarity","cosine")
                and isinstance(value,(int,float)) and math.isfinite(value) and 0<=value<=1
                and actual.get("evidence_refs") and set(actual["evidence_refs"])<=prediction_evidence):
            predicted=_dimension(100*value,"实测与实际预测谱的"+actual["metric"]+"相似度×100",actual["evidence_refs"])
        assessment=ratings.get(structure.candidate_id)
        row=dict(candidate_id=structure.candidate_id,**labels.metadata(structure.candidate_id),scoring_version=cfg["version"],weights=cfg["weights"],
            dimensions=dict(model_self=_dimension(None,"等待模型自评"),chemical_evidence=_chemical(card,state,sc,mod,structure,assessment,cfg),
                predicted_spectrum=predicted,peak_explainability=_peaks(mod,cfg),formula_accuracy=formula_score,spectrum_quality=quality))
        out.append(finalize_score(row,assessment.model_self_rating_pct if assessment else None))
    return out
