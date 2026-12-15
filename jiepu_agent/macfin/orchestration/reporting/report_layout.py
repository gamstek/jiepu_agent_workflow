"""Presentation of recorded conclusions and formula choices; no new inference."""

BATCH_FIELDS = ("molecular_formula", "mother_core", "substituent_count", "substituent_position", "smiles")


def legacy_batch_result(prediction):
    """The original five-field text export; rich predictions live separately."""
    primary = prediction.get("primary_candidate") or {}
    return {key: primary.get(key) or "" for key in BATCH_FIELDS}


def peak_evidence_lines(state, labels, ranking=()):
    """Four-column evidence view, bound to a candidate rather than mixed IDs."""
    card = state.facts_result.fact_card if state.facts_result else None
    if not card:
        return ["尚无谱图事实卡，暂不能列出逐峰证据。"]
    fragments = {f.candidate_id:f for f in card.fragment_formula_candidates}
    formulas = {f.candidate_id:f for f in card.formula_candidates}
    losses = {n.observation_id:n for n in card.neutral_losses}
    derived = {f.candidate_id:f for f in card.formula_loss_candidates}
    scaffolds = {c.candidate_id:c for c in state.scaffold_assessment.candidates} if state.scaffold_assessment else {}
    mods = {c.candidate_id:c for c in state.modification_assessment.candidates} if state.modification_assessment else {}
    choices = []
    if ranking:
        structure = ranking[0]["candidate"]
        mod = mods.get(structure.modification_candidate_id)
        scaffold = scaffolds.get(mod.scaffold_candidate_id) if mod else None
        if mod and mod.peak_audit and scaffold:
            choices.append((labels.label("structure",structure.candidate_id),scaffold.formula_candidate_id,mod.peak_audit))
    if not choices:
        for mod in mods.values():
            scaffold = scaffolds.get(mod.scaffold_candidate_id)
            if scaffold and mod.peak_audit:
                choices.append((labels.label("modification",mod.candidate_id),scaffold.formula_candidate_id,mod.peak_audit))
    if not choices:
        # Without an S4 audit, show each recorded scaffold separately.
        for audit in (state.scaffold_assessment.peak_audits if state.scaffold_assessment else ()):
            scaffold = scaffolds.get(audit.target_id)
            if scaffold:
                choices.append((labels.label("scaffold",scaffold.candidate_id),scaffold.formula_candidate_id,audit))
    if not choices:
        choices.append(("已有谱峰，尚无可用归属方案",None,None))

    def cell(value):
        return str(value).replace("|","／").replace("\n"," ")

    def ion_label(formula, charge):
        sign = "⁺" if charge>0 else "⁻"
        return formula + (str(abs(charge)) if abs(charge)!=1 else "") + sign

    def with_ppm(formula, charge, peak, theoretical=None, absolute=None):
        if theoretical is not None:
            ppm = (float(peak.mz)-float(theoretical))/float(theoretical)*1e6
            error = f"{ppm:+.1f}".replace("-","−")
        else:
            error = "绝对误差"+f"{float(absolute):.1f}" if absolute is not None else "未核算"
        return ion_label(formula,charge)+"（"+error+"）"

    lines = []
    relations = state.scaffold_assessment.fragment_relationships if state.scaffold_assessment else None
    paths = {p.path_id:p for p in relations.paths} if relations else {}
    for name, fid, audit in choices:
        lines += ["", "**"+name+"**"]
        if audit and audit.annotation_errors:
            lines += ["本方案存在待修复归属；表中通过的单峰记录不表示整个方案已通过。"]
        lines += ["", "| m/z | I% | 离子式（ppm） | 归属 |", "|---|---|---|---|"]
        rows = {r.peak_id:r for r in audit.rows} if audit else {}
        parent = formulas.get(fid)
        hypothesis = next((h for h in card.precursor_hypotheses if parent and h.hypothesis_id==parent.precursor_hypothesis_id),None)
        for peak in sorted(card.spectrum.peaks,key=lambda p:p.mz,reverse=True):
            row = rows.get(peak.peak_id)
            assignment = (row.assignment or row.program_composition_assignment) if row else None
            fragment = fragments.get(assignment.fragment_candidate_id) if assignment else None
            formula_text, detail = "—", "尚无归属记录"
            if row and row.status=="precursor" and parent and hypothesis:
                adduct = hypothesis.adduct
                detail = adduct+"（条件前体附近峰）"
                if adduct in ("[M+H]+","[M-H]-"):
                    from ..spectrum.calculations import formula_counts,format_formula
                    counts = formula_counts(parent.formula)
                    charge = 1 if adduct=="[M+H]+" else -1
                    counts["H"] = counts.get("H",0)+charge
                    if counts["H"]>=0:
                        formula_text = with_ppm(format_formula(counts),charge,peak,parent.theoretical_precursor_mz)
            elif assignment and fragment and fragment.formula_candidate_id==fid and fragment.peak_id==peak.peak_id:
                formula_text = with_ppm(fragment.ion_formula,fragment.charge,peak,fragment.theoretical_mz,fragment.ppm_abs)
                detail = "**"+assignment.channel+"**" if row.is_strong else assignment.channel
                extra = []
                loss = derived.get(assignment.loss_candidate_id)
                observation = losses.get(assignment.loss_observation_id or (loss.observation_id if loss else None))
                if loss and observation:
                    extra.append(f"Δm={float(observation.delta_da):.4f}Da，元素差量{loss.loss_formula}（误差{float(loss.error_mda):.2f}mDa）")
                if observation and observation.matches:
                    extra.append("中性丢失库命中："+"、".join(f"{m.formula}（{m.rule_ref}）" for m in observation.matches))
                path = paths.get(assignment.path_id)
                if path:
                    deltas = [f"{float(losses[lid].delta_da):.4f}" for lid in path.loss_ids if lid in losses]
                    if deltas:extra.append("丢失链："+" → ".join(deltas)+"Da")
                if assignment.rule_claims:
                    extra.append("规则条款："+"、".join(c.rule_key for c in assignment.rule_claims))
                if row.program_composition_assignment:
                    if row.assignment:
                        extra.append("程序独立核验组成关系 " + row.program_composition_assignment.loss_candidate_id)
                    else:
                        extra.append("程序补录组成；模型峰归属待核验")
                elif assignment.explanation_basis=="composition_relation":
                    extra.append("组成关系已核对；机制、环来源及位置未确认")
                if row.mass_match_tier=="expanded":extra.append("扩展质量窗匹配")
                if any(c.status=="fail" for c in row.checks):extra.append("归属检查待修复")
                if extra:detail += "（"+"；".join(extra)+"）"
            elif row:
                detail = "未纳入本轮碎片计算" if row.status=="not_computed" else "已按20 ppm搜索，范围内无匹配；不构成结构否决"
                candidates = [f for f in card.fragment_formula_candidates if f.formula_candidate_id==fid and f.peak_id==peak.peak_id]
                if candidates:
                    formula_text = "候选："+"；".join(with_ppm(f.ion_formula,f.charge,peak,f.theoretical_mz,f.ppm_abs) for f in candidates)
            mz = f"{float(peak.mz):.4f}"
            if row and row.is_strong and row.status!="precursor":mz="**"+mz+"**"
            lines.append("| "+" | ".join(cell(v) for v in (mz,f"{float(peak.relative_intensity_pct):g}",formula_text,detail))+" |")
    return lines


def fallback_conclusion(state, labels):
    """Keep an actual chemical result first when model synthesis is unavailable."""
    card = state.facts_result.fact_card if state.facts_result else None
    active = set(state.formula_assessment.active_formula_ids) if state.formula_assessment else set()
    formulas = [f for f in card.formula_candidates if f.candidate_id in active] if card else []
    parts = []
    if len(formulas) == 1:
        f = formulas[0]
        parts.append(f"分子式候选为 **{f.formula}（理论中性单同位素质量 {float(f.exact_mass):.4f}，DBE = {f.dbe}，偏差 {float(f.ppm_abs):.2f} ppm）**。")
        if f.mass_conflict:
            h = next((h for h in card.precursor_hypotheses if h.hypothesis_id == f.precursor_hypothesis_id), None)
            convention = {"neutral_mass": "中性质量解释", "ion_mz": "离子m/z解释"}.get(
                getattr(h, "mass_convention", None), "当前质量解释") if h else "当前质量解释"
            parts.append(f"在{convention}下，{f.formula}前体偏差 {float(f.ppm_abs):.2f} ppm，保留为暂定假设；"
                         "不判质量通过，也不否定独立成立的碎片、组成或母核证据。")
    elif formulas:
        parts.append("当前保留的分子式候选为 **" + "、".join(dict.fromkeys(f.formula for f in formulas)) + "**，尚未唯一确定。")
    if state.scaffold_assessment and state.scaffold_assessment.candidates:
        parts.append("母核保留 " + "、".join(dict.fromkeys(labels.core_name(c) for c in state.scaffold_assessment.candidates))
                     + " 的分析假设；缺少完整综合分析，暂不据此指定唯一首选。")
    if parts:
        parts.append("以下依据已有记录展示，综合分析未完成；不确定性与风险见末节。")
    return "".join(parts) or "本轮尚未得到可用的分子式或母核结论，停止原因与缺失证据见末节。"


def formula_details_lines(state, presenter, labels):
    """Show the per-candidate table after formula prose, without input notices."""
    card = state.facts_result.fact_card if state.facts_result else None
    if not card:
        return ["", "尚无事实卡，不能展示候选筛选依据。"]
    result = state.formula_assessment
    active = set(result.active_formula_ids) if result else set()
    hypotheses = {h.hypothesis_id: h for h in card.precursor_hypotheses}
    convention_names = {"ion_mz": "离子m/z解释", "neutral_mass": "中性质量解释"}
    lines = ["", "#### 候选分子式取舍依据"]
    searches = list(card.formula_searches) or ([card.formula_search] if card.formula_search else [])
    lines += ["", "|候选分子式|质量解释|偏差 ppm|处理结果|程序检查结果|模型取舍理由|反对证据／待核对项|", "|---|---|---|---|---|---|---|"]
    records = {r.candidate_id:r for r in result.selection_records} if result else {}
    rejected = {r.candidate_id:r for r in result.rejected} if result else {}
    assessments = {a.target_id:a for a in result.analysis if a.target_kind=="formula"} if result else {}
    status_names = {"retained":"保留", "program_rejected":"程序检查未通过",
        "model_rejected":"模型判为排除", "not_selected":"未选中，未作化学否决"}
    def cell(value):
        return str(value).replace("|", "／").replace("\n", " ")
    def cited(text,refs):
        return labels.text(text)+("（依据："+presenter.refs(refs)+"）" if refs else "")
    check_names={"precursor_ppm":"前体质量", "closed_shell_integer_dbe":"DBE整数性",
        "neutral_nitrogen_rule":"氮规则", "hydrogen_valence_bound":"氢数上限",
        "observed_isotope_comparison":"实测同位素核对"}
    legacy_placeholders={"S2选择保留；不表示结构确证", "本轮选择保留；不表示结构确证",
        "S2保留质量冲突假设；precursor_ppm仍失败，未确证"}
    for f in card.formula_candidates:
        record = records.get(f.candidate_id)
        checks = [c for c in (result.checks if result else ()) if c.target_id == f.candidate_id]
        failed = [c for c in checks if c.status=="fail"]
        rejection = rejected.get(f.candidate_id)
        if record:
            disposition=record.disposition
        elif f.candidate_id in active:
            disposition="retained"
        elif failed:
            disposition="program_rejected"
        elif rejection:
            disposition="model_rejected"
        else:
            disposition="not_selected"
        status=status_names[disposition]
        if disposition=="retained" and f.mass_conflict:status="保留（暂定假设；前体质量冲突）"
        if f.window=="extended":status+="；窗口=扩展"
        program=[];program_refs=[];pending=[]
        for check in checks:
            name=check_names.get(check.check_id.rsplit(":",1)[-1],"程序约束")
            if check.status in ("pass","fail"):
                outcome="通过" if check.status=="pass" else "未通过"
                # New records already describe pass/fail numerically. Prefix
                # legacy scope-only reasons so their status is still explicit.
                program.append(check.reason if "通过" in check.reason else name+outcome+"："+check.reason)
                program_refs.extend(check.evidence_refs)
            else:
                pending.append(cited(name+"未完成判定："+check.reason,check.evidence_refs))
        program_text=cited("；".join(program),tuple(dict.fromkeys(program_refs))) if program else "尚无已完成的程序检查记录"
        assessment = assessments.get(f.candidate_id)
        supports=tuple(s for s in assessment.supports if s.evidence_refs) if assessment else ()
        if disposition=="program_rejected":
            model_text="程序检查未通过，未进入模型选择；排除原因见程序检查结果"
            if not failed and record:program_text=cited(record.reason,record.evidence_refs)
        elif disposition=="model_rejected":
            selection=rejection or record
            model_text=cited(selection.reason,selection.evidence_refs) if selection else "模型判为排除，但未记录具体理由"
        elif disposition=="retained":
            if supports:
                model_text="；".join(cited(s.text,s.evidence_refs) for s in supports)
            elif record and record.reason not in legacy_placeholders and "未记录具体" not in record.reason and record.evidence_refs:
                model_text=cited(record.reason,record.evidence_refs)
            else:
                model_text="模型选择继续分析，但未记录具体保留理由"
        else:
            model_text=record.reason if record and "未执行模型选择" in record.reason else "模型本轮未选中，未记录具体取舍理由；不作化学否决"
        if assessment:
            pending.extend(cited(s.text,s.evidence_refs) for s in assessment.cautions)
            if assessment.uncertainty:pending.append(labels.text(assessment.uncertainty))
        pending_text="；".join(dict.fromkeys(pending)) or "未登记额外缺口；不表示结构已确证"
        h = hypotheses[f.precursor_hypothesis_id]
        lines.append("|" + "|".join(cell(v) for v in (f.formula, convention_names.get(h.mass_convention,h.mass_convention),
            f"{float(f.ppm_abs):.2f}",status,program_text,model_text,pending_text)) + "|")
    for search in searches:
        for omitted in search.omitted:
            h = hypotheses.get(omitted.precursor_hypothesis_id)
            convention = convention_names.get(h.mass_convention,h.mass_convention) if h else "未指定"
            lines.append("|" + "|".join(cell(v) for v in (omitted.formula, convention,
                f"{float(omitted.neutral_ppm_abs):.2f}（中性质量）", "未进入后续分析", "未执行后续程序约束检查",
                "未进入模型选择",omitted.reason)) + "|")
    return lines
