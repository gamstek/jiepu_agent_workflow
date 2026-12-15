"""Bounded S6 evidence packet and checks on model-authored interpretation."""
import re
from ..core.routing import usable_structure,assembly_admission
from ..llm.context_policy import skill_eligibility,rule_eligibility
from ..core.schemas import Stage,MAX_REPORT_ASSESSMENTS
from .report_facts import program_facts,validate_report_facts,STAGE_DEFINITIONS,stage_execution
from ..llm.shared_context import compact_fact_card
from ..scoring.candidate_ranking import score_value
from ..scoring.scoring import score_candidates,finalize_score
from ..kg.rule_checks import unsupported_diagnostic_statement
from ..spectrum.precursors import hypothesis_context
from .report_input import project_report_input
from ..scaffold.legacy_scaffold_table import recorded_request_payload


def extended_review_note(state):
    """One-line note when S4 exhaustion tried the extended-window review."""
    trigger=state.formula_review_trigger
    if (trigger and trigger.source_stage==Stage.MODIFICATION
            and any(p.reason.startswith("程序预核算") for p in state.formula_review_request)):
        return "S4三次无可用修饰且无模型分子式提案；已尝试扩展窗口复核（前体5ppm仍失败，扩展窗口仅作暂定假设，不记通过）"
    return None


def bound_assessment_targets(required, optional):
    """Reserve primary targets before admitting optional upstream assessments."""
    primary=list({(t["target_id"],t["target_kind"]):t for t in required}.values())
    if len(primary)>MAX_REPORT_ASSESSMENTS:
        raise ValueError("required report targets exceed assessment budget")
    combined=dict.fromkeys((t["target_id"],t["target_kind"]) for t in primary+optional)
    rows=[dict(target_id=target,target_kind=kind) for target,kind in combined]
    return rows[:MAX_REPORT_ASSESSMENTS],rows[MAX_REPORT_ASSESSMENTS:]


def asserts_missing_complementary_candidates(text):
    """Detect only unqualified absence claims, not all natural-language meaning.

    A warning not to claim absence, or a lack of validated mechanism/site evidence,
    does not deny that numeric candidates exist. Do not waive another conflicting
    clause merely because the sentence also acknowledges an existing candidate.
    """
    noun=r"互补(?:数值)?(?:离子)?对(?:候选)?|互补(?:数值)?(?:离子)?候选|互补离子"
    patterns=(rf"(?:缺少|缺乏|缺失|未检出|不存在)\s*(?:任何|全部|所有|可用的)?\s*(?:{noun})",
              rf"(?:{noun})\s*(?:均|全部|完全)?\s*(?:缺失|不存在|未检出|为零)")
    for pattern in patterns:
        for match in re.finditer(pattern,text):
            prefix=re.split(r"[。；;，,！？!?]",text[:match.start()])[-1]
            if re.search(r"(?:不能|不可|不得|不应|不宜|不要|并非|不是|勿|避免)[^。；;，,]{0,24}$",prefix):
                continue
            if re.search(r"(?:其他|其余|另外的)\s*$",prefix):
                continue
            if re.match(r"(?:的)?[^。；;，,]{0,12}(?:机理|机制|定位|独立验证|实测验证|确证)",text[match.end():]):
                continue
            return True
    return False


def inherited_rule_excerpts(records,evidence,limit=4,*,terms=(),adduct="",capabilities=(),include_program_tables=False):
    """Reuse actual upstream rule excerpts, not the entire skill library."""
    known={e.evidence_id:e for e in evidence if e.kind=="rule"}
    selected={}
    for record in reversed(records):
        if record.get("stage") not in ("S2","S3","S4","S5"):continue
        payload=recorded_request_payload(record)
        tables=record.get("scaffold_program_rule_tables",()) if include_program_tables else ()
        for rule in (*tables,*payload.get("rules",())):
            eid=rule["evidence_id"];e=known.get(eid)
            if e and e.reference.startswith("skills/") and rule["source"]==e.reference:
                name=e.reference.split('/')[1]
                if not rule_eligibility(e.reference,Stage.REPORT,terms,adduct,capabilities)[0]:continue
                selected.setdefault(eid,(e,rule["excerpt"]))
                if len(selected)>=limit:return list(selected.values())
    return list(selected.values())


def abstention_packet(state, input_ev):
    """Failure explanation only: no repeated full card, memory or rule bodies."""
    card = state.facts_result.fact_card
    active = set(state.formula_assessment.active_formula_ids) if state.formula_assessment else set()
    formulas = [f for f in card.formula_candidates if f.candidate_id in active]
    scaffolds = state.scaffold_assessment.candidates if state.scaffold_assessment else ()
    mods = state.modification_assessment.candidates if state.modification_assessment else ()
    evidence = {e.evidence_id: e for e in card.evidence + state.evidence_registry + (input_ev,)}
    return dict(task="abstention_summary", input_evidence_id=input_ev.evidence_id,
        program_verdict=dict(decision="abstain", selected_structure_ids=[], exit_reason=state.termination_reason),
        stage_definitions=STAGE_DEFINITIONS, program_facts=program_facts(state),
        stage_summaries=stage_execution(state),
        formula_inventory=dict(total_in_fact_card=len(card.formula_candidates),active_count=len(active),
            supplemental_count=sum(f.origin=="fragment_hypothesis" for f in card.formula_candidates),
            explanation="活动候选为空不表示原始枚举候选不存在；旧S3/R结果为空可能是复核清空，不表示历史未执行"),
        spectrum_metadata=dict(spectrum_id=card.spectrum.spectrum_id, precursor_mz=str(card.spectrum.precursor_mz),
            mass_convention=card.spectrum.mass_convention, declared_adduct=card.spectrum.declared_adduct),
        observed_isotopes=card.isotope_observed.model_dump(mode="json"),
        precursor_hypotheses=[h.model_dump(mode="json") for h in card.precursor_hypotheses],
        formula_candidates=[dict(candidate_id=f.candidate_id, formula=f.formula, ppm_abs=str(f.ppm_abs),
            exact_mass=str(f.exact_mass), dbe=str(f.dbe), precursor_hypothesis_id=f.precursor_hypothesis_id,
            mass_conflict=f.mass_conflict, window=f.window, evidence_refs=f.evidence_refs) for f in formulas],
        formula_mass_conflicts=[dict(formula=f.formula, ppm_abs=str(f.ppm_abs)) for f in formulas if f.mass_conflict],
        formula_review=dict(count=state.formula_review_count,
            trigger=state.formula_review_trigger.model_dump(mode="json") if state.formula_review_trigger else None,
            **({"note": extended_review_note(state)} if extended_review_note(state) else {}),
            requests=[p.model_dump(mode="json") for p in state.formula_review_request],
            records=[r.model_dump(mode="json") for r in state.formula_assessment.review_records] if state.formula_assessment else []),
        scaffolds=[dict(candidate_id=c.candidate_id, subtype=c.subtype, formula_candidate_id=c.formula_candidate_id,
            checks=[t.model_dump(mode="json") for t in c.evaluation_checks if t.status != "pass"]) for c in scaffolds],
        modifications=[dict(candidate_id=c.candidate_id, scaffold_candidate_id=c.scaffold_candidate_id,
            failed_checks=[t.model_dump(mode="json") for t in c.consistency_checks if t.status != "pass"],
            unexplained_strong_peak_ids=c.peak_audit.unexplained_strong_peak_ids if c.peak_audit else ()) for c in mods],
        structures=[], report_targets=[], allowed_assessment_targets=[], rules=[],
        missing_fields=[m.model_dump(mode="json") for m in card.missing_fields],
        unresolved=[dict(stage=r.stage_id.value, question=u.question[:600], missing_evidence=u.missing_evidence)
            for r in (state.formula_assessment,state.scaffold_assessment,state.modification_assessment,state.structure_candidates) if r
            for u in r.unresolved[:6]],
        attempt_failures=[dict(stage=a.stage_id.value, attempt=a.attempt_number, errors=[dict(error_type=e.error_type,
            message=e.message[:400]) for e in a.errors]) for a in state.attempt_history if a.errors][-6:],
        allowed_evidence_ids=sorted(evidence), evidence_sources=[dict(evidence_id=input_ev.evidence_id,kind="input",reference=input_ev.reference)],
        reference_namespaces=dict(evidence_refs="只引用allowed_evidence_ids中的call-/rule-/input-编号；headline_evidence_refs同样遵守",
            program_fact_assertions=[f["fact_id"] for f in program_facts(state)],
            instruction="stage:/modification:/scaffold:/formula:是程序状态编号，只能填program_fact_assertions，不得填evidence_refs；总结执行状态时可用input_evidence_id标识本次运行并另列程序断言"),
        scope="仅总结已有程序结果与停止原因，不复述完整规则/历史记忆，不作新结构判断或置信度评分")


def report_packet(state,decision,selected,checks,rules,manifest,input_evidence,*,score_inputs=None):
    card=state.facts_result.fact_card
    active=set(state.formula_assessment.active_formula_ids) if state.formula_assessment else set()
    formulas=[f.model_dump(mode="json") for f in card.formula_candidates if f.candidate_id in active]
    scaffolds=state.scaffold_assessment.candidates if state.scaffold_assessment else ()
    modifications=state.modification_assessment.candidates if state.modification_assessment else ()
    structures=state.structure_candidates.candidates if state.structure_candidates else ()
    experiences=[];experience_hits={}
    for result in (state.formula_assessment,state.scaffold_assessment,state.modification_assessment,state.structure_candidates):
        if not result or not result.experience_retrieval:continue
        retrieval=result.experience_retrieval
        experiences.append(dict(stage=result.stage_id.value,status=retrieval.status,reason=retrieval.reason,
            snapshot_sha256=retrieval.snapshot_sha256,evidence_refs=retrieval.evidence_refs,
            hit_sha256s=[h.sha256 for h in retrieval.hits],backend_calls=[c.model_dump(mode="json") for c in retrieval.backend_calls]))
        for hit in retrieval.hits:
            row=experience_hits.setdefault(hit.sha256,dict(**hit.model_dump(mode="json"),source_evidence_refs=[]))
            row["source_evidence_refs"]=list(dict.fromkeys(row["source_evidence_refs"]+list(retrieval.evidence_refs)))
    structure_attempts=[]
    for attempt in state.attempt_history:
        if attempt.stage_id!=Stage.ASSEMBLY:continue
        result=attempt.result
        structure_attempts.append(dict(attempt=attempt.attempt_number,formula_review_round=attempt.formula_review_round,outcome=attempt.outcome,
            errors=[e.model_dump(mode="json") for e in attempt.errors],candidates=[dict(candidate_id=c.candidate_id,
                modification_candidate_id=c.modification_candidate_id,computed_formula=c.computed_formula,
                smiles_validity=c.smiles_validity.value,formula_match=c.formula_match.value,
                checks=[t.model_dump(mode="json") for t in c.checks],evidence_refs=c.evidence_refs)
                for c in result.candidates] if result else []))
    deferred={}
    for stage,current in ((Stage.SCAFFOLD,scaffolds),(Stage.MODIFICATION,modifications)):
        last=next((a for a in reversed(state.attempt_history) if a.stage_id==stage and a.outcome in ("completed","partial") and a.result),None)
        current_ids={c.candidate_id for c in current}
        deferred[stage.value]=[c.model_dump(mode="json") for c in last.result.candidates if c.candidate_id not in current_ids] if last else []
    valid=[c for c in structures if c.candidate_id in selected and usable_structure(c)]
    targets=([dict(target_id=c.candidate_id,target_kind="structure") for c in valid] or
        [dict(target_id=c.candidate_id,target_kind="scaffold") for c in scaffolds] or
        [dict(target_id=f["candidate_id"],target_kind="formula") for f in formulas])[:MAX_REPORT_ASSESSMENTS]
    used_mods={c.modification_candidate_id for c in valid}
    preferred_mods=[c for c in modifications if not valid or c.candidate_id in used_mods]
    used_scaffolds={c.scaffold_candidate_id for c in preferred_mods}
    preferred_scaffolds=[c for c in scaffolds if c.candidate_id in used_scaffolds]
    used_formulas={c.formula_candidate_id for c in preferred_scaffolds}
    optional=[dict(target_id=f["candidate_id"],target_kind="formula") for f in formulas if f["candidate_id"] in used_formulas]
    optional += [dict(target_id=c.candidate_id,target_kind="scaffold") for c in preferred_scaffolds]
    optional += [dict(target_id=c.candidate_id,target_kind="modification") for c in preferred_mods]
    optional += [dict(target_id=c.candidate_id,target_kind="scaffold") for c in scaffolds]
    optional += [dict(target_id=c.candidate_id,target_kind="modification") for c in modifications]
    optional += [dict(target_id=f["candidate_id"],target_kind="formula") for f in formulas]
    allowed_targets,omitted_targets=bound_assessment_targets(targets,optional)
    evidence=card.evidence+state.evidence_registry+tuple(e for e,_ in rules)+(input_evidence,)
    relations=state.scaffold_assessment.fragment_relationships if state.scaffold_assessment else None
    audits=[m.peak_audit for m in modifications if m.peak_audit]
    if not audits and state.scaffold_assessment:audits=list(state.scaffold_assessment.peak_audits)
    peak_ids={r.peak_id for a in audits for r in a.rows if r.is_strong or r.assignment}
    peak_map={p.peak_id:p for p in card.spectrum.peaks}
    packet = dict(fact_card=compact_fact_card(card),
        precursor_interpretation=hypothesis_context(card,active),
        spectrum_metadata=dict(precursor_mz=str(card.spectrum.precursor_mz),declared_adduct=card.spectrum.declared_adduct,
            mass_convention=card.spectrum.mass_convention,mass_field=card.spectrum.mass_field,
            collision_energy=card.spectrum.collision_energy_description),
        observed_isotopes=card.isotope_observed.model_dump(mode="json"),formula_candidates=formulas,
        input_evidence_id=input_evidence.evidence_id,
        library_retrieval=state.retrieval_result.model_dump(mode="json") if state.retrieval_result else None,
        program_verdict=dict(decision=decision,selected_structure_ids=list(selected),exit_reason=state.termination_reason,
            checks=[c.model_dump(mode="json") for c in checks],confidence_calibration="unavailable"),
        candidate_score_inputs=score_inputs if score_inputs is not None else score_candidates(state,selected_ids=selected,assessments=()),
        program_facts=program_facts(state),stage_definitions=dict(STAGE_DEFINITIONS),
        report_targets=targets,allowed_assessment_targets=allowed_targets,
        assessment_budget=dict(max_items=MAX_REPORT_ASSESSMENTS,required_count=len(targets),allowed_count=len(allowed_targets),
            omitted_targets=omitted_targets,reason="程序展示预算；未纳入自评不等于化学否决，其他层结果仍见正文"),
        formula_assessment=state.formula_assessment.model_dump(mode="json",exclude={"experience_retrieval"}) if state.formula_assessment else None,
        input_consistency_warnings=[c.model_dump(mode="json") for c in state.formula_assessment.checks
            if c.target_id=="input_consistency"] if state.formula_assessment else [],
        experience_retrievals=experiences,experience_hits=list(experience_hits.values()),
        template_coverage=[c.model_dump(mode="json") for c in state.scaffold_assessment.template_coverage] if state.scaffold_assessment else [],
        conclusion_layers=dict(formula=dict(status="candidates" if formulas else "unavailable",candidate_ids=[f["candidate_id"] for f in formulas]),
            scaffold=dict(status="hypotheses" if scaffolds else "unavailable",candidate_ids=[c.candidate_id for c in scaffolds]),
            modification=dict(status="hypotheses" if modifications else "unavailable",candidate_ids=[c.candidate_id for c in modifications]),
            structure=dict(status="program_valid_candidates" if valid else "no_program_valid_structure",candidate_ids=[c.candidate_id for c in valid]),
            interpretation="各层独立表述证据与不确定性；结构生成/校验失败不自动否定上游假设，模板未知不等于化学否决"),
        candidate_branches=dict(S4=[b.model_dump(mode="json") for b in state.modification_assessment.branches] if state.modification_assessment else [],
            S5=[b.model_dump(mode="json") for b in state.structure_candidates.branches] if state.structure_candidates else []),
        deferred_hypotheses=deferred,
        core_definition_attempts=[dict(attempt=a.attempt_number,outcome=a.outcome,
            candidates=[dict(candidate_id=c.candidate_id,subtype=c.subtype,
                checks=[t.model_dump(mode="json") for t in c.evaluation_checks if t.status=="fail"],
                analysis=c.analysis.model_dump(mode="json") if c.analysis else None)
                for c in a.result.candidates if any(t.status=="fail" for t in c.evaluation_checks)])
            for a in state.attempt_history if a.stage_id==Stage.SCAFFOLD and a.result
            and any(t.status=="fail" for c in a.result.candidates for t in c.evaluation_checks)],
        structure_validation_summary=structure_attempts,
        scaffolds=[dict(candidate_id=c.candidate_id,formula_candidate_id=c.formula_candidate_id,family_id=c.family_id,
            subtype=c.subtype,core_formula=c.core_formula,applicability=c.applicability,
            evaluation_checks=[t.model_dump(mode="json") for t in c.evaluation_checks],
            evidence_refs=c.evidence_refs,analysis=c.analysis.model_dump(mode="json") if c.analysis else None) for c in scaffolds],
        modifications=[dict(candidate_id=c.candidate_id,scaffold_candidate_id=c.scaffold_candidate_id,
            core_formula=c.core_formula,modifications=[m.model_dump(mode="json") for m in c.modifications],
            assembly_admission=assembly_admission(c),
            consistency_checks=[t.model_dump(mode="json") for t in c.consistency_checks],
            position_checks=[t.model_dump(mode="json") for t in c.position_checks],analysis=c.analysis.model_dump(mode="json") if c.analysis else None) for c in modifications],
        structures=[c.model_dump(mode="json") for c in valid],
        formula_mass_conflicts=[f.model_dump(mode="json") for f in card.formula_candidates if f.mass_conflict],
        formula_review=dict(count=state.formula_review_count, requests=[p.model_dump(mode="json") for p in state.formula_review_request],
            **({"note": extended_review_note(state)} if extended_review_note(state) else {}),
            records=[r.model_dump(mode="json") for r in state.formula_assessment.review_records] if state.formula_assessment else []),
        peak_analysis=[dict(target_id=a.target_id,unexplained_strong_peak_ids=a.unexplained_strong_peak_ids,
            spectrum_profile=a.spectrum_profile,missing_peak_applicability=a.missing_peak_applicability,
            rows=[dict(peak_id=r.peak_id,mz=str(peak_map[r.peak_id].mz),relative_intensity_pct=str(r.relative_intensity_pct),
                status=r.status,assignment=r.assignment.model_dump(mode="json") if r.assignment else None,
                **({"program_composition_assignment": r.program_composition_assignment.model_dump(mode="json")}
                   if r.program_composition_assignment else {}),
                mass_match_tier=r.mass_match_tier,fragment_ppm_abs=str(r.fragment_ppm_abs) if r.fragment_ppm_abs is not None else None,
                search_tolerance_ppm=str(r.search_tolerance_ppm) if r.search_tolerance_ppm is not None else None,
                evidence_layers=r.evidence_layers.model_dump(mode="json"))
                for r in a.rows if r.peak_id in peak_ids][:35]) for a in audits[:3]],
        fragment_relationships=dict(scope=relations.scope,paths=[p.model_dump(mode="json") for p in relations.paths[:12]]) if relations else None,
        precursor_losses=[n.model_dump(mode="json") for n in card.neutral_losses if n.from_peak_id is None],
        derived_precursor_losses=[dict(f.model_dump(mode="json"),evidence_refs=relations.evidence_refs)
            for f in relations.formula_loss_candidates if f.from_fragment_id is None] if relations else [],
        complementary_ions=[c.model_dump(mode="json") for c in card.complementary_ions],
        program_evidence_availability=dict(spectral_library=dict(status=state.retrieval_result.search.status if state.retrieval_result else "not_run",
                match_count=len(state.retrieval_result.search.matches) if state.retrieval_result else 0),
            complementary_candidates=dict(status=card.complementary_search.status.value if card.complementary_search else "not_run",count=len(card.complementary_ions)),
            direct_loss_compositions=dict(status="not_run" if not relations else "unavailable" if card.spectrum.declared_adduct not in ("[M+H]+","[M-H]-") else
                "available" if any(f.from_fragment_id is None for f in relations.formula_loss_candidates) else "no_match")),
        coverage=dict(total=len(card.spectrum.peaks),computed=len(card.coverage.computed_peak_ids),not_computed=len(card.coverage.not_computed_peak_ids)),
        missing_fields=[m.model_dump(mode="json") for m in card.missing_fields],
        upstream_model_questions=[dict(stage=r.stage_id.value,source="unverified_model_question",question=u.question,missing_evidence=u.missing_evidence)
            for r in (state.formula_assessment,state.scaffold_assessment,state.modification_assessment,state.structure_candidates) if r for u in r.unresolved],
        attempt_failures=[dict(stage=a.stage_id.value,attempt=a.attempt_number,formula_review_round=a.formula_review_round,
            errors=[e.model_dump(mode="json") for e in a.errors]) for a in state.attempt_history if a.errors][-8:],
        rules=[dict(evidence_id=e.evidence_id,source=e.reference,excerpt=text) for e,text in rules],
        allowed_evidence_ids=sorted({e.evidence_id for e in evidence}),
        evidence_sources=[dict(evidence_id=e.evidence_id,kind=e.kind,reference=e.reference,description=e.description) for e in evidence],
        context_manifest=manifest)
    read_timeouts=sum(a.stage_id==Stage.REPORT and any("ReadTimeout" in e.message for e in a.errors)
                      for a in state.attempt_history)
    return project_report_input(packet,state,retry_level=min(2,read_timeouts))


def normalize_program_references(synthesis,payload):
    """Reclassify known program IDs only when a genuine evidence ref remains.

    Unknown IDs, contradictory assertions and evidence-free claims are never
    repaired by inventing citations. The raw model response stays unchanged.
    """
    facts={f["fact_id"]:f["value"] for f in payload.get("program_facts",())}
    data=synthesis.model_dump(mode="json")
    assertions={a["fact_id"]:a["value"] for a in data.get("program_fact_assertions",[])}
    if any(fid in facts and value!=facts[fid] for fid,value in assertions.items()):
        return synthesis,[]
    allowed=set(payload["allowed_evidence_ids"])
    repairs=[]
    def visit(value,path):
        if isinstance(value,dict):
            for key,items in value.items():
                if key in ("evidence_refs","headline_evidence_refs") and isinstance(items,list):
                    program=[ref for ref in items if ref in facts]
                    remaining=[ref for ref in items if ref not in facts]
                    if program and remaining and set(remaining)<=allowed:
                        value[key]=remaining
                        for ref in program:assertions[ref]=facts[ref]
                        repairs.append(dict(field="/".join(map(str,(*path,key))),reclassified_program_ids=program))
                else:visit(items,(*path,key))
        elif isinstance(value,list):
            for i,item in enumerate(value):visit(item,(*path,i))
    visit(data,())
    if not repairs:return synthesis,[]
    data["program_fact_assertions"]=[dict(fact_id=fid,value=value) for fid,value in assertions.items()]
    return type(synthesis).model_validate(data),repairs


def _complete_subtypes(payload, retained):
    """A named branch may have full coverage while another branch has gaps."""
    subtypes = {s["candidate_id"]: s.get("subtype") for s in payload.get("scaffolds", ())}
    mods = {m["candidate_id"]: m for m in payload.get("modifications", ())}
    complete = {}
    for structure in payload.get("structures", ()):
        if structure["candidate_id"] not in retained:
            continue
        mod = mods.get(structure.get("modification_candidate_id"), {})
        subtype = subtypes.get(mod.get("scaffold_candidate_id"))
        if not subtype:
            continue
        coverage = mod.get("assembly_admission", {}).get("peak_explanation_coverage", {})
        n = coverage.get("strong_peak_count")
        verified = (isinstance(n, int) and n > 0 and coverage.get("explained_strong_peak_count") == n
                    and coverage.get("count_coverage_pct") == 100 and coverage.get("intensity_coverage_pct") == 100
                    and not coverage.get("unexplained_strong_peak_ids") and not coverage.get("annotation_error_count"))
        complete[subtype] = complete.get(subtype, True) and verified
    return {k for k, ok in complete.items() if ok}


def _claims_full_coverage(text, complete_subtypes=()):
    for sentence in re.split(r"[。；;\n]", text):
        # Only a prefixed, single-branch statement can inherit a local scope.
        scoped = re.match(r"\s*([a-zA-Z0-9_-]+)\s*分支", sentence)
        local = bool(scoped and scoped[1] in complete_subtypes and not re.search(
            r"分支|候选|结构|母核|亚型|其他|其它|其余|整体|所有|全谱|全部|总体|[a-zA-Z]{4,}", sentence[scoped.end():]))
        for clause in re.split(r"[，,]", sentence):
            if re.search(r"尚未|不能|不得|不应|并非|不是|不代表|不意味着|无法|未能", clause):
                continue
            if re.search(r"(?:全部|所有)(?:的)?强峰.{0,12}(?:已解释|得到解释|已归属|通过验证|解释完成)|"
                         r"(?:没有|无|不存在)未解释强峰", clause):
                return True
            if not local and re.search(r"(?:强峰|峰解释).{0,8}覆盖率.{0,5}100\s*%", clause):
                return True
    return False


def validate_synthesis(synthesis,payload):
    validate_report_facts(synthesis,payload)
    admissions={m["candidate_id"]:m.get("assembly_admission",{}) for m in payload.get("modifications",())}
    structure_gaps={c["candidate_id"]:admissions.get(c.get("modification_candidate_id"),{}).get("peak_explanation_coverage",{}).get(
        "unexplained_strong_peak_ids",[]) for c in payload.get("structures",())}
    retained=set(payload.get("program_verdict",{}).get("selected_structure_ids",()))
    if any(structure_gaps.get(cid) for cid in retained):
        global_texts=[synthesis.headline,*[s.text for section in synthesis.sections for s in section.statements]]
        complete = _complete_subtypes(payload, retained)
        if any(_claims_full_coverage(text, complete) for text in global_texts):
            raise ValueError("保留结构仍有未解释强峰，候选生成及结构校验通过不能表述为全部强峰已解释")
    for assessment in synthesis.candidate_assessments:
        if structure_gaps.get(assessment.target_id) and any(_claims_full_coverage(s.text) for s in assessment.supports):
            raise ValueError("该结构候选仍有未解释强峰，不能宣称峰解释覆盖率100%")
    sources={e["evidence_id"]:e["reference"] for e in payload.get("evidence_sources",())
             if e.get("kind")=="rule" and e["reference"].startswith("skills/")}
    statements=[s for section in synthesis.sections for s in section.statements]
    statements += [s for a in synthesis.candidate_assessments for s in a.supports+a.cautions]
    for statement in statements:
        if unsupported_diagnostic_statement(statement.text,statement.evidence_refs,sources):
            raise ValueError("引用的diagnostic-ions条款未支持137.023x直接推出A环双羟基；核对DI-1的153.0182条件，或明确列为未验证的其他通道假设")
    structures={c["candidate_id"]:c for c in payload.get("structures",())}
    for assessment in synthesis.candidate_assessments:
        features=structures.get(assessment.target_id,{}).get("structure_features") if assessment.target_kind=="structure" else None
        if not features:continue
        actual=features["counts"].get("hydroxy")
        for statement in assessment.supports:
            for clause in re.split(r"[。；;]",statement.text):
                if re.search(r"未核对|尚未|不能确认|不确定",clause):continue
                match=re.search(r"(?:整体|总共|合计|全分子|总数)[^，,。；;]{0,12}?(\d+)\s*(?:个|×)?\s*(?:羟基|OH)",clause,re.I)
                if match and actual is not None and int(match[1])!=actual:
                    raise ValueError(f"完整候选结构的羟基数量与工具记录矛盾：程序={actual}；附加修饰不是整体数量")
    selected=payload.get("program_verdict",{}).get("selected_structure_ids",())
    scores={a.target_id:score_value(a.model_self_rating_pct) for a in synthesis.candidate_assessments
            if a.target_kind=="structure" and a.target_id in selected}
    if payload.get("candidate_score_inputs"):
        scores={r["candidate_id"]:finalize_score(r,scores.get(r["candidate_id"]))["overall_score"]
                for r in payload["candidate_score_inputs"]}
    if len(selected)>1 and all(scores.get(cid) is not None for cid in selected) and len(set(scores.values()))>1:
        if re.search(rf"(?:{len(selected)}\s*个|全部|所有)(?:结构)?候选(?:均|全部|都)?并列",synthesis.headline):
            raise ValueError("结构候选实际自评分不同，不能声称全部并列；先突出最高分候选，再说明其他保留候选")
    if {s.topic for s in synthesis.sections}!={"分子式","母核","取代基与位置","碎片与路径","结构与风险"}:
        raise ValueError("综合分析必须包含五个不同主题，未执行阶段应明确说明缺失")
    required={(t["target_id"],t["target_kind"]) for t in payload["report_targets"]}
    allowed={(t["target_id"],t["target_kind"]) for t in payload.get("allowed_assessment_targets",payload["report_targets"])}
    received=[(t.target_id,t.target_kind) for t in synthesis.candidate_assessments]
    if len(received)!=len(set(received)) or not required<=set(received) or not set(received)<=allowed:
        raise ValueError("综合分析候选引用无效；必须覆盖report_targets，额外自评仅可引用allowed_assessment_targets，且不得重复。"
                         +f" missing={sorted(required-set(received))}; unknown={sorted(set(received)-allowed)}")
    known=set(payload["allowed_evidence_ids"])
    refs=set(synthesis.headline_evidence_refs)
    for section in synthesis.sections:
        for claim in section.statements:refs.update(claim.evidence_refs)
    for assessment in synthesis.candidate_assessments:
        for claim in assessment.supports+assessment.cautions:refs.update(claim.evidence_refs)
    if not refs<=known:
        extra="；program_fact:执行状态ID应填program_fact_assertions，不能填evidence_refs" if any(
            r.startswith("program_fact:") for r in refs-known) else ""
        raise ValueError("综合分析引用未知证据："+", ".join(sorted(refs-known))+extra)
    # Narrow presence consistency check, not an assessment of chemical meaning.
    # A numeric pair may be uninformative, but it must not be called missing.
    if payload.get("complementary_ions"):
        texts=[s.text for section in synthesis.sections for s in section.statements]
        texts += [s.text for a in synthesis.candidate_assessments for s in a.supports+a.cautions]
        for text in texts:
            if asserts_missing_complementary_candidates(text):
                raise ValueError("互补关系数值候选已存在，不能笼统写缺失；可明确说明候选存在，但定位/机制支持未验证")
