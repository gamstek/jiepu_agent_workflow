"""Run actual nodes, stream events, and save reproducible artifacts without secrets."""
import json
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path

from .audit_log import RunAudit, compact_json
from ..spectrum.calculations import ToolRunner,search_configuration
from ..llm.model_client import JsonModelClient
from .real_nodes import RealNodes
from .recovery import ENGINE_VERSION,checkpoint_saver,fingerprint,read_json,run_lease
from .schemas import Stage
from .state import Capability, ComponentVersion, StageRuntime, WorkflowEvent, WorkflowState,WorkflowPolicy
from ..llm.experience import memory_configuration
from .workflow import Workflow, WorkflowInterrupted
from ..spectrum.family_review import load_reviews
from ..llm.context_policy import workflow_catalog
from ..reporting.evidence_display import EvidencePresenter,build_evidence_index,clean
from ..llm.shared_context import compact_fact_card
from .routing import assembly_admission
from ..spectrum.peak_coverage import peak_coverage
from ..scoring.candidate_ranking import score_text
from ..reporting.candidate_display import CandidateLabels,candidate_progress
from ..scoring.scoring import score_candidates,load_scoring_config,DIMENSIONS
from ..reporting.prediction_records import build_prediction_record,ranked_predictions,save_prediction_record
from ..reporting.report_layout import fallback_conclusion,formula_details_lines,peak_evidence_lines,legacy_batch_result

STAGE_NAMES = {Stage.FACTS: "事实整理", Stage.FORMULA: "分子式与加合物", Stage.RETRIEVAL: "谱库检索", Stage.SCAFFOLD: "母核",
               Stage.MODIFICATION: "取代基与位置", Stage.ASSEMBLY: "组装与RDKit校验", Stage.REPORT: "校验报告"}


def write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(compact_json(payload), encoding="utf-8")
    temporary.replace(path)


def write_fact_card_artifacts(directory,card):
    """Keep the shared model summary and lossless evidence separately reviewable."""
    write_json(Path(directory)/"fact_card_summary.json",compact_fact_card(card))
    write_json(Path(directory)/"fact_card_evidence.json",card.model_dump(mode="json"))


def library_report_lines(state, full=False, presenter=None):
    result=state.retrieval_result
    if result is None:return ["", "### 谱库检索", "尚未执行谱库检索；查看上游停止阶段。"]
    search=result.search
    labels=dict(matched="存在匹配候选",no_match="已检索，未命中",unavailable="数据源不可用",partial="检索范围不完整",error="检索发生错误")
    presenter=presenter or EvidencePresenter(state)
    lines=["", "### 谱库检索",f"状态：{labels[search.status]}；证据：{presenter.refs(result.evidence_refs)}。",
        "相似度为平方根强度余弦分数，不是结构正确率；只覆盖已列本地来源。"]
    for source in search.sources:
        lines.append(f"- {source.name}：{source.status}；检查{source.inspected_records}条，有效{source.valid_records}条；{source.reason}。")
        if full:lines.append(f"  来源：{source.path}；SHA256：{source.sha256 or '无'}；拒绝记录{source.rejected_records}；截断={source.truncated}。")
    for match in search.matches:
        lines.append(f"- 候选 {match.name} [{match.source} / {match.record_id}]：score={match.score:.4f}；匹配峰{match.matched_peak_count}；前体偏差{match.precursor_ppm_abs} ppm；分子式核对={match.formula_consistency}。")
    return lines


def experience_report_lines(state,full=False,presenter=None):
    presenter=presenter or EvidencePresenter(state)
    lines=["", "### 历史经验召回", "策略：只读召回，不写回卡片。" if state.policy.memory_read else "策略：已禁用历史经验召回。"]
    for result in (state.formula_assessment,state.scaffold_assessment,state.modification_assessment,state.structure_candidates):
        if not result or not result.experience_retrieval:continue
        retrieval=result.experience_retrieval
        lines.append(f"- {result.stage_id.value}：{retrieval.status}，{len(retrieval.hits)}条；证据：{presenter.refs(retrieval.evidence_refs)}。")
        if full:
            lines.append(f"  快照：{retrieval.snapshot_sha256}；{retrieval.reason}。")
            lines.extend(f"  - {h.category}/{h.title}：{h.experience_kind}，SHA256={h.sha256}；本次未独立验证历史断言。" for h in retrieval.hits)
    if state.policy.memory_read:lines.append("历史经验和旧成功标签仅作候选线索，不计为本谱实测验证；没有自动重建语义索引或更新使用次数。")
    return lines


def input_warning_lines(state,presenter):
    warnings=[c for c in state.formula_assessment.checks if c.target_id=="input_consistency"] if state.formula_assessment else []
    if not warnings:return []
    return ["", "### 输入一致性待核对", "以下是提示，不自动改写输入，也不单独构成化学否决。"]+[
        "- "+c.reason+"；证据："+presenter.refs(c.evidence_refs)+"。" for c in warnings]


def formula_review_lines(state):
    records=state.formula_assessment.review_records if state.formula_assessment else ()
    if not records:return []
    labels={"pending":"待核算","admitted":"已追加事实卡","not_admitted":"本项未纳入","proposal_invalid":"提案约定未通过",
        "precheck_insufficient":"预核算支持不足","budget_deferred":"预算内未核算","tool_error":"本项计算出错"}
    lines=["", "### 分子式复核处理记录",
        f"统一候选池共{len(records)}项，正式纳入核算已处理{sum(r.admission_attempted for r in records)}项；预算未处理{sum(r.status=='budget_deferred' for r in records)}项。未处理不表示排除，预核算与正式纳入核算分别记录。",
        "", "|分子式|前体分支|已预核算|已正式核算|处理结果|说明|", "|---|---|---|---|---|---|"]
    for r in records:
        result=labels[r.status]
        if r.status=="admitted":
            result+="，S2保留" if r.selected_by_s2 else "，程序适用检查未通过" if r.program_eligible is False else "，S2未选"
        reason=r.reason
        if r.mass_conflict:reason+="；前体质量冲突仍保留"
        if r.unmatched_support_peak_ids:reason+="；未支持所列峰："+",".join(r.unmatched_support_peak_ids)
        lines.append("|"+"|".join((clean(r.formula),clean(r.precursor_hypothesis_id),"是" if r.prechecked else "否",
            "是" if r.admission_attempted else "否",clean(result),clean(reason,180)))+"|")
    return lines


def precursor_report_lines(state):
    card=state.facts_result.fact_card if state.facts_result else None
    if not card:return []
    active=set(state.formula_assessment.active_formula_ids) if state.formula_assessment else set()
    conflicts=[f for f in card.formula_candidates if f.mass_conflict and f.candidate_id in active]
    if len(card.precursor_hypotheses)==1 and card.spectrum.mass_convention=="ion_mz" and not conflicts:return []
    labels={"ion_mz":"按离子m/z解释","neutral_mass":"按中性质量解释"}
    lines=["", "### 前体质量解释", f"原始 {card.spectrum.mass_field}={card.spectrum.precursor_mz}；加合物 {card.spectrum.declared_adduct}。原值保留，条件换算不代表实测确证。"]
    for h in card.precursor_hypotheses:
        formulas="、".join(f.formula for f in card.formula_candidates if f.candidate_id in active and f.precursor_hypothesis_id==h.hypothesis_id)
        lines.append(f"- {h.hypothesis_id}：{labels[h.mass_convention]}；条件前体m/z={h.mz}；中性质量={h.neutral_mass}；S2保留：{formulas or '无／尚未选择'}。")
    for f in conflicts:
        lines.append(f"- **质量冲突候选 {f.formula}**：相对所绑定前体解释的误差为 {f.ppm_abs} ppm；仅作碎片支持的额外假设，未通过5 ppm质量检查。理论前体m/z={f.theoretical_precursor_mz}，不是实测值，需核对原始数据。")
    if state.formula_review_count:
        lines.append(f"分子式重新评估 {state.formula_review_count} 次；原始数据保留，未自动修改质量或放宽常规质量门槛。")
    return lines


def candidate_peak_risk_lines(state):
    mods=state.modification_assessment.candidates if state.modification_assessment else ()
    scopes=[assembly_admission(c) for c in mods]
    scopes=[s for s in scopes if s["eligible"] and (s["peak_explanation_coverage"]["status"]=="partial"
        or s["scope"]=="weak_spectrum_candidate_generation" or s["peak_explanation_coverage"]["expanded_match_peak_ids"])]
    if not scopes:return []
    lines=["", "### 候选结构的峰证据范围", "以下方案允许生成待验证结构；结构合法性、分子式和母核检查不代表全部谱峰已解释，尚未确证。"]
    for scope in scopes:
        c=scope["peak_explanation_coverage"]
        lines.append(f"- {scope['candidate_id']}：强峰解释 {c['explained_strong_peak_count']}/{c['strong_peak_count']}，"
            f"强峰强度覆盖率 {c['intensity_coverage_pct'] if c['intensity_coverage_pct'] is not None else '不适用'}；未解释：{', '.join(c['unexplained_strong_peak_ids']) or '无'}。")
        if c["spectrum_profile"].get("weak_fragmentation"):
            lines.append(f"  - 弱碎裂代理成立；已核对弱峰 {c['explained_weak_peak_count']} 个，组合证据入口{'通过' if c['weak_combination_support']['eligible'] else '未通过'}；不能据缺峰排除候选或确证位点。")
        if c["expanded_match_peak_ids"]:
            lines.append("  - 扩展质量窗匹配峰："+", ".join(c["expanded_match_peak_ids"])+"；误差>5ppm且≤本次碎片搜索上限20ppm，属于候选支持，不能称为严格质量确证。")
    return lines


def composition_coverage_lines(state, labels):
    """Compare each branch without counting independent annotations as model coverage."""
    audits = [c.peak_audit for c in state.modification_assessment.candidates
              if c.peak_audit] if state.modification_assessment else []
    kind = "modification"
    if not audits and state.scaffold_assessment:
        audits = state.scaffold_assessment.peak_audits
        kind = "scaffold"
    if not any(row.program_composition_assignment for audit in audits for row in audit.rows):
        return []
    lines = ["", "#### 强峰归属与程序补录",
             "各列按峰号去重。程序补录只核验组成，不计入模型归属覆盖率。"
             "同分子式、同前体的共有差量不能区分母核亚型或确定位点。",
             "", "|方案|强碎片峰|模型已归属|仅程序补录组成|其余未归属|", "|---|---:|---:|---:|---:|"]
    for audit in audits:
        strong = {r.peak_id for r in audit.rows if r.is_strong and r.status != "precursor"}
        assigned = set(peak_coverage(audit)["explained_strong_peak_ids"])
        program = {r.peak_id for r in audit.rows if r.program_composition_assignment} & (strong - assigned)
        name = labels.label(kind, audit.target_id).replace("|", "／").replace("\n", " ")
        lines.append(f"|{name}|{len(strong)}|{len(assigned)}|{len(program)}|{len(strong - assigned - program)}|")
    return lines


def program_composition_lines(state, presenter, heading):
    assessment = state.scaffold_assessment
    if not assessment or not assessment.program_composition_evidence:
        return []
    lines = ["", f"{heading} 程序严格核验的组成关系",
        "以下关系以列出的分子式和前体分支为条件。多条备选并列保留。母核、环位置和裂解机理由独立证据判断。"]
    for group in assessment.program_composition_evidence:
        lines.append(f"- `{group.peak_id}`（m/z {group.observed_mz}） · "
            f"`{group.formula_candidate_id}` / `{group.precursor_hypothesis_id}` · {len(group.alternatives)} 条关系")
        for item in group.alternatives:
            source = "条件前体" if item.from_peak_id is None else f"`{item.from_peak_id}`"
            lines.append(f"  - {source}（m/z {item.source_mz}）→ `{item.fragment_ion_formula}`（`{item.fragment_candidate_id}`），"
                f"差量 `{item.loss_formula}`，误差 {item.error_mda} mDa。"
                f"关系 `{item.loss_candidate_id}`，观测 `{item.observation_id}`，依据 {presenter.refs(item.evidence_refs)}。")
    return lines


def render_audit_report(state, tool_calls=(),scoring_config=None):
    presenter=EvidencePresenter(state,tool_calls)
    report = state.validation_report
    card = state.facts_result.fact_card if state.facts_result else None
    formulas = {f.candidate_id: f for f in card.formula_candidates} if card else {}
    active = state.formula_assessment.active_formula_ids if state.formula_assessment else ()
    scaffolds = state.scaffold_assessment.candidates if state.scaffold_assessment else ()
    mods = state.modification_assessment.candidates if state.modification_assessment else ()
    structures = state.structure_candidates.candidates if state.structure_candidates else ()
    selected = [r["candidate"] for r in ranked_predictions(state,scoring_config)]
    title = "候选结构报告（未确证）" if selected else "部分结果／弃权报告"
    lines = [f"## {title}", "", "运行引擎：LangGraph 六阶段分析＋谱库检索。", "",
             report.exit_reason if report else "流程未完成。"]
    lines+=input_warning_lines(state,presenter)+precursor_report_lines(state)+formula_review_lines(state)+candidate_peak_risk_lines(state)+["", "### 分子式候选"]
    for fid in active:
        f = formulas[fid]
        lines.append(f"- `{f.formula}`：ppm={f.ppm_abs}，DBE={f.dbe}；证据：{presenter.refs(f.evidence_refs)}")
    if not active:
        lines.append("没有保留下可用分子式，已计算的候选见事实卡。")
    if card and card.formula_search:
        s=card.formula_search
        lines += ["", "### 事实卡计算范围",f"- 元素={s.elements}；容差={s.ppm_tolerance} ppm；每元素上限={s.max_atoms_per_element}；DBE={s.min_dbe}～{s.max_dbe}。",
            f"- 枚举发现{s.total_found}个公式，保留{s.retained_count}个，截断{len(s.omitted)}个；截断不等于化学否决。",
            f"- 原始峰{len(card.spectrum.peaks)}个；计算{len(card.coverage.computed_peak_ids)}个；未计算{len(card.coverage.not_computed_peak_ids)}个。",
            f"- 实测同位素={card.isotope_observed.status.value}；互补搜索={card.complementary_search.status.value}：{card.complementary_search.reason}",
            "- 逐峰逐母式的available/no_match/not_run见事实卡fragment_computations；有子式候选不等于机理已解释。"]
    family_checks=[c for a in state.attempt_history if a.stage_id==Stage.MODIFICATION and a.result
                   for c in getattr(a.result,"family_checks",())]
    if family_checks:
        lines += ["", "### 家族反证检查（含回溯前历史）"]
        lines += [f"- {c.target_id} / {c.status.value}：{c.reason}；证据：{presenter.refs(c.evidence_refs)}" for c in family_checks]
    if state.formula_assessment:
        lines += ["", "### 分子式程序检查（含适用条件）", "|候选|检查|状态|记录|", "|---|---|---|---|"]
        for check in state.formula_assessment.checks:
            lines.append(f"|{check.target_id}|{check.check_id.split(':')[-1]}|{check.status.value}|{check.reason}|")
        if state.formula_assessment.selection_records:
            labels=dict(retained="保留",program_rejected="程序条件检查未通过",model_rejected="模型提出排除",not_selected="本轮未选，非化学否决")
            lines += ["", "### S2逐候选去向"]
            lines += [f"- {r.candidate_id}：{labels[r.disposition]}；{r.reason}；证据：{presenter.refs(r.evidence_refs)}。"
                      for r in state.formula_assessment.selection_records]
    if state.scaffold_assessment and state.scaffold_assessment.template_coverage:
        lines += ["", "### 母核模板覆盖"]
        lines += [f"- {r.formula_candidate_id}：{r.status}，组合模板{r.template_count}个；{r.reason}。"
                  for r in state.scaffold_assessment.template_coverage]
    if state.scaffold_assessment and state.scaffold_assessment.pending_candidates:
        lines += ["", "### 待核验母核组合"]
        labels = {"eligible": "存在已登记的组成方案", "template_gap": "模板覆盖有缺口"}
        lines += [f"- `{r.formula_candidate_id}` / `{r.precursor_hypothesis_id}` / {r.subtype}。{labels[r.status]}。"
                  f"证据 {presenter.refs(r.evidence_refs)}。" for r in state.scaffold_assessment.pending_candidates]
    lines += program_composition_lines(state, presenter, "###")
    lines += ["", "### 母核与修饰假设"]
    for c in scaffolds:
        lines.append(f"- {c.family_id} / {c.subtype or '未定'}；候选ID `{c.candidate_id}`；证据：{presenter.refs(c.evidence_refs)}")
        lines.append(f"  - 工具适用性：{c.applicability}；评价：{c.tool_verdict}。")
        lines += [f"  - {check.status.value}：{check.reason}" for check in c.evaluation_checks]
    for c in mods:
        description = "; ".join(f"{m.name} × {m.count}，位置候选：{', '.join(m.position_candidates) or '未确定'}" for m in c.modifications)
        lines.append(f"- 修饰候选 `{c.candidate_id}`：母核公式 `{c.core_formula}`；{description or '未指定修饰'}")
        lines += [f"  - {check.status.value}：{check.reason}" for check in c.consistency_checks+c.position_checks]
    relations = state.scaffold_assessment.fragment_relationships if state.scaffold_assessment else None
    if relations and card:
        peak_map = {p.peak_id:p for p in card.spectrum.peaks}
        def peak_label(pid):
            return f"{pid}({peak_map[pid].mz})" if pid else "条件前体（质量见绑定假设）"
        lines += ["", "### 连续丢失与分支路径（候选）", relations.scope]
        for path in relations.paths[:12]:
            labels = " → ".join(peak_label(pid) for pid in path.peak_ids)
            losses = " / ".join("或".join(terms) for terms in path.possible_loss_formulas)
            branch = f"{path.precursor_hypothesis_id or '前体未指定'} / {','.join(path.formula_candidate_ids) or '仅库匹配'}"
            lines.append(f"- `{path.path_id}`（{branch}）{labels}，逐步候选为 {losses}，重复丢失为 {','.join(path.repeated_loss_formulas) or '无'}。")
        lines += [f"- 分支节点：{', '.join(peak_label(p) for p in relations.branch_peak_ids) or '未检出'}。",
                  f"- 汇合节点：{', '.join(peak_label(p) for p in relations.convergence_peak_ids) or '未检出'}。",
                  "- 不同路径可有相同净质量差；上述均为质量/规则支持的路径假设，未当作实测反应顺序。"]
    audits = [m.peak_audit for m in mods if m.peak_audit]
    if not audits and state.scaffold_assessment:
        audits = list(state.scaffold_assessment.peak_audits)
    if card:
        peak_map = {p.peak_id:p for p in card.spectrum.peaks}
        fragment_map = {f.candidate_id:f for f in card.fragment_formula_candidates}
        for audit in audits:
            lines += ["", f"### 逐峰归属审计：{audit.target_id}",
                      f"强峰阈值：>{audit.strong_threshold_pct}%；未解释强峰：{', '.join(audit.unexplained_strong_peak_ids) or '无'}。",
                      "proposed为规则引用假设；composition_supported仅为已复核组成关系，机制、环来源及位置仍未确认。",
                      "|峰号|m/z|相对强度%|状态|离子式|来源侧／通道假设|规则|证据层级|", "|---|---|---|---|---|---|---|---|"]
            for row in audit.rows:
                p, a = peak_map[row.peak_id], row.assignment or row.program_composition_assignment
                fragment = fragment_map.get(a.fragment_candidate_id) if a else None
                channel = ((a.region+" / "+a.channel).replace("|","／").replace("\n"," ")) if a else "尚未归属"
                label={"not_computed":"未纳入本轮计算","unexplained":"已计算，尚未解释","proposed":"归属假设","composition_supported":"组成关系已核对","precursor":"声明前体附近"}[row.status]
                confidence={"strong":"强","medium":"中","weak":"弱"}.get(a.confidence_level,"未评分") if a else "未评分"
                layers=row.evidence_layers
                detail=f"离子式={layers.ion_formula.value}；差量={layers.element_difference.value}；规则={layers.rule_applicability.value}；机制={layers.mechanism.value}；来源={layers.region.value}；位置={layers.position.value}"
                if row.assignment:
                    detail+=f"；质量级别={row.mass_match_tier}，实际{row.fragment_ppm_abs}ppm/搜索窗{row.search_tolerance_ppm}ppm"
                if row.program_composition_assignment:
                    loss_id = row.program_composition_assignment.loss_candidate_id
                    if row.assignment:
                        detail += f"；程序独立核验组成关系 {loss_id}"
                    else:
                        label = "程序补录组成"
                        detail = f"严格组成关系 {loss_id}；模型峰归属待核验"
                lines.append(f"|{p.peak_id}|{p.mz}|{float(p.relative_intensity_pct):.3f}|{label}|{fragment.ion_formula if fragment else ''}|{channel}；归属自评：{confidence}|{presenter.refs(a.rule_refs) if a else ''}|{detail}|")
            lines += ["- 归属检查记录："+message for message in audit.annotation_errors]
    lines += ["", "### 结构候选"]
    for c in selected:
        lines += [f"- `{c.smiles}`", f"  - RDKit合法性：{c.smiles_validity.value}；计算公式：{c.computed_formula}；公式一致：{c.formula_match.value}。"]
        lines += [f"  - {item}" for item in c.stereo_ambiguity]
        lines += [f"  - {check.status.value}：{check.reason}" for check in c.checks]
    if not selected:
        lines.append("当前没有满足程序校验的可交付结构，不把未验证SMILES当作有效候选。")
    lines += ["", "### 验证范围与缺失项", "- 无实测同位素包络核对，理论模式不能证明吻合。",
              "- 预测谱、在线谱库、独立真值评分和置信度校准未执行；本地谱库检查见独立记录。候选顺序不代表校准概率。",
              "- 母核/修饰模板是有限范围；未覆盖的候选保持needs_review，仍可进入通用分析。通用母核定义、元素平衡等检查逐项记录，不等于家族确证。位点和修饰连接拓扑未全面程序验证。",
              "- 未提供的仪器、碰撞能或保留时间单位不用于推断实验条件。"]
    if card:
        lines += [f"- 输入{len(card.spectrum.peaks)}峰，预定碎片计算覆盖{len(card.coverage.computed_peak_ids)}峰；其余峰原样保留。",
                  "- 碎片式为受元素约束的候选，质量匹配不等于裂解机制已证实。"]
        lines += [f"- {m.field}：{m.reason}" for m in card.missing_fields]
    for result in (state.formula_assessment, state.scaffold_assessment, state.modification_assessment, state.structure_candidates):
        if result:
            lines += [f"- 未确定：{u.question}" for u in result.unresolved]
    failures = [a for a in state.attempt_history if a.errors]
    for attempt in failures:
        lines += [f"- {attempt.stage_id.value} 尝试{attempt.attempt_number}：{e.error_type}：{e.message[:400]}" for e in attempt.errors]
    lines += ["", f"母核家族回溯次数：{state.backtrack_count}；分子式回溯次数：{state.formula_review_count}；各阶段与工具明细可导出，未写入长期Memory。"]
    lines += library_report_lines(state,full=True,presenter=presenter)
    lines += experience_report_lines(state,full=True,presenter=presenter)
    lines += presenter.appendix(all_entries=True)
    prediction=build_prediction_record(state,scoring_config)
    batch=legacy_batch_result(prediction)
    lines += ["", "<batch_result>" + json.dumps(batch, ensure_ascii=False,separators=(",",":")) + "</batch_result>"]
    return "\n".join(lines)


def report_outcome_line(state):
    """Readable conclusion; technical exit reasons stay in state and audit logs."""
    report=state.validation_report
    if report is None:return "流程尚未完成。"
    if report.selected_structure_ids:
        return "结论：已保留通过当前程序检查的候选结构，尚未确证。"
    reason=state.termination_reason or report.exit_reason
    stage=reason.partition(":")[0].strip()
    descriptions={
        "S1":"基础事实整理尚未完成，暂无法给出完整结构。",
        "S2":"分子式筛选尚未形成可用结果，暂无法给出完整结构。",
        "R":"谱库检查尚未完成，以下保留已有分析结果。",
        "S3":"母核分析尚未通过必要检查，暂无法给出完整结构。",
        "S4":"取代基与碎片解释尚未通过完整检查，暂未得到可交付结构。",
        "S5":"尚未获得通过结构校验的候选，保留已有分析结果。",
        "S6":"综合分析暂未完成，以下保留已有程序结果。",
    }
    return "结论："+descriptions.get(stage,"本轮未得到可交付结构，保留已有分析与证据。")


def render_report(state, tool_calls=(),scoring_config=None):
    """Human-facing conclusion and analysis; exhaustive checks are a separate file."""
    presenter=EvidencePresenter(state,tool_calls)
    labels=CandidateLabels(state)
    report=state.validation_report
    card=state.facts_result.fact_card if state.facts_result else None
    selected=set(report.selected_structure_ids) if report else set()
    title="候选结构报告（未确证）" if selected else "部分结果／弃权报告"
    synthesis=report.synthesis if report else None
    summary_lines=["## "+title,"", "### 结论先行", "",
        labels.text(synthesis.headline) if synthesis else fallback_conclusion(state,labels)]
    if not selected and report:
        summary_lines += ["", report_outcome_line(state)]
    summary_lines += [line.replace("### ", "#### ", 1) if line.startswith("### ") else line
                      for line in input_warning_lines(state, presenter)]
    lines=[]
    prediction=None
    scores=score_candidates(state,configuration=scoring_config)
    score_map={r["candidate_id"]:r for r in scores}
    ranking=ranked_predictions(state,scoring_config,scores=scores)
    if synthesis or ranking:
        if ranking and ranking[0]["score"] is not None:
            leaders=ranking[:1]
            prediction=build_prediction_record(state,scoring_config,score_rows=scores)
            tied = len(prediction["evidence_top_candidate_ids"])
            pool = len(prediction["tied_top_candidate_ids"])
            label="首选候选"
            if tied > 1:
                label="并列候选中的首条记录"
                lines += [f"**{tied} 个结构并列最高分。** 分数无法区分这些结构。"
                          f"探索图须超过本分支代表才能优先登记。在 {pool} 个登记候选中按生成顺序记录 Top-1。", ""]
            for row in leaders:
                c,a=row["candidate"],row["assessment"]
                detail=score_map[c.candidate_id]
                lines += [f"**{label}：{labels.label('structure',c.candidate_id)}，六维证据分 {float(row['score']):.2f}/100。**",
                    f"模型自评：{score_text(row['self_score'])}；评分证据覆盖率：{detail['evidence_coverage_pct']:g}%。",
                    f"SMILES：`{c.smiles}`"]
                if detail['compound_name']:lines.append("名称来自已有谱库条目的结构映射，不表示本样品已确证；来源见candidate_scores.json。")
                if a:lines.append("不确定性："+labels.text(a.uncertainty))
            summary_lines += [""]+lines
            lines=[]
            primary=prediction["primary_candidate"]
            heading = "本次 Top-1 登记结果" if tied > 1 else "本次用于Top-1记录的唯一首选"
            lines += ["", heading, "", "|字段|预测值|", "|---|---|",
                f"|分子式|{primary['molecular_formula']}|",
                f"|骨架类别|{primary['mother_core_name']}（{primary['mother_core']}）|",
                f"|取代基数量|{primary['substituent_count']}|",
                f"|取代基位置|{primary['substituent_position']}|",
                f"|完整SMILES|`{primary['canonical_smiles']}`|"]
            lines.append("")
            lines.append("以上按临时六维规则排序，未经统计校准，不是结构正确率；其余候选继续保留。")
            if any(r["dimensions"]["peak_explainability"].get("branch_support") for r in scores):
                lines.append("分支比较使用实测峰与参考通道或修饰差量的匹配。"
                             "逐峰依据见 candidate_scores.json 中的 branch_support，具体位点仍待核验。")
            if any("graph_contrast" in r["dimensions"]["peak_explainability"] for r in scores):
                lines.append("同分结构已比较实测峰与候选分子图的连通片段组成。该比较仅用于排序，未确证裂解路径或位点。"
                             "逐峰依据见 candidate_scores.json 中的 graph_contrast。")
            if any("kg_contrast" in r["dimensions"]["peak_explainability"] or
                   "kg_structure_mismatch" in r["dimensions"]["chemical_evidence"] for r in scores):
                lines.append("KG按前体分支核对原表、实测峰与候选结构。相同信号只计一次，位点仍待核验。"
                             "逐峰处理和条款失配见 candidate_scores.json 的 kg_contrast 和 kg_structure_mismatch。")
            remaining=[r for r in ranking if r not in leaders]
            if remaining:
                lines += ["", "其他保留候选（按六维证据分降序）："]
                lines += [f"- {labels.label('structure',r['candidate'].candidate_id)}：{float(r['score']):.2f}/100；SMILES：`{r['candidate'].smiles}`。" for r in remaining]
            summary_lines += lines
            lines=[]
            lines += ["", "### 六维评分明细",
                "|候选|证据分 / 100|覆盖率|"+"|".join(DIMENSIONS.values())+"|",
                "|---|---|---|"+"---|"*len(DIMENSIONS)]
            for row in ranking:
                detail=score_map[row["candidate"].candidate_id]
                values=["未计算" if detail["dimensions"][k]["score"] is None else f"{detail['dimensions'][k]['score']:.2f}" for k in DIMENSIONS]
                lines.append(f"|{detail['display_label']}|{detail['overall_score']:.2f}|{detail['evidence_coverage_pct']:g}%|"+"|".join(values)+"|")
    candidate_lines=lines
    lines=summary_lines + composition_coverage_lines(state, labels)
    sections={s.topic:s for s in synthesis.sections} if synthesis else {}
    for number,topic in zip(("一","二","三","四"),("分子式","母核","取代基与位置","碎片与路径")):
        lines += ["", "### "+number+"、"+topic]
        if topic in sections:
            lines += [f"- {labels.text(s.text)}（依据：{presenter.refs(s.evidence_refs)}）" for s in sections[topic].statements]
        elif topic!="分子式":
            lines.append("本轮尚未形成该部分的综合分析；已有候选记录见下文，缺口见不确定性与风险。")
        if topic=="分子式":
            lines += formula_details_lines(state,presenter,labels)
            lines += [line.replace("### ","#### ",1) if line.startswith("### ") else line for line in formula_review_lines(state)]
    lines += ["", "### 五、逐峰证据"]+peak_evidence_lines(state,labels,ranking)
    lines += program_composition_lines(state, presenter, "####")
    lines += [line.replace("### ","#### ",1) if line.startswith("### ") else line for line in candidate_lines]
    if synthesis:
        lines += ["", "#### 候选排序与置信度", "以下为模型综合自评，未经过统计校准；不是结构正确率。",
            "|候选／类型|证据强度自评|百分制自评（可缺省）|支持依据|反对或缺失证据|不确定性|", "|---|---|---|---|---|---|"]
        def cell(value):return value.replace("|","／").replace("\n"," ")
        structure_order={r["candidate"].candidate_id:i for i,r in enumerate(ranking)}
        assessments=sorted(synthesis.candidate_assessments,key=lambda a:(
            0 if a.target_kind=="structure" and a.target_id in structure_order else 1,
            structure_order.get(a.target_id,0) if a.target_kind=="structure" else 0))
        for c in assessments:
            supports="；".join(labels.text(s.text)+" ["+presenter.refs(s.evidence_refs)+"]" for s in c.supports)
            cautions="；".join(labels.text(s.text)+" ["+presenter.refs(s.evidence_refs)+"]" for s in c.cautions)
            level={"strong":"强","medium":"中","weak":"弱","insufficient":"依据不足"}[c.confidence_level]
            kind={"structure":"结构","formula":"分子式","scaffold":"母核","modification":"修饰"}.get(c.target_kind,c.target_kind)
            lines.append(f"|{cell(labels.label(c.target_kind,c.target_id))} / {kind}|{level}|{str(c.model_self_rating_pct)+'%' if c.model_self_rating_pct is not None else '未评分'}|{cell(supports)}|{cell(cautions)}|{cell(labels.text(c.uncertainty))}|")
    else:lines += ["", "综合分析未生成；以上仅展示已有记录，未补造置信度。"]
    lines += ["", "### 六、不确定性与风险"]
    if "结构与风险" in sections:
        lines += [f"- {labels.text(s.text)}（依据：{presenter.refs(s.evidence_refs)}）" for s in sections["结构与风险"].statements]
    if selected or report is None:
        lines.append(report_outcome_line(state))
    pending = [row for row in candidate_progress(state) if not row["retained_structure_ids"]]
    if pending:
        lines += ["", "#### 未生成可用结构的母核候选"]
        lines += [f"- {row['display_label']}。{row['reason']}。"
                  for row in pending]
    lines += [line.replace("### ","#### ",1) if line.startswith("### ") else line for line in candidate_peak_risk_lines(state)]
    if synthesis and synthesis.next_evidence_needed:
        lines += ["", "#### 补充证据建议"]+["- "+labels.text(v) for v in synthesis.next_evidence_needed]
    if prediction is None:prediction=build_prediction_record(state,scoring_config)
    lines += ["", "<batch_result>"+json.dumps(legacy_batch_result(prediction),ensure_ascii=False,separators=(",",":"))+"</batch_result>"]
    return "\n".join(lines)


class WorkflowService:
    def __init__(self, settings, *, output_dir, emit=None, cancelled=None, transport=None, elements=None, max_peaks=20,max_formulas=None,family_review_path=None,
                 memory_mode=None,memory_dir=None,prediction_table_dir=None):
        self.family_reviews=load_reviews(family_review_path)
        self.output_dir = Path(output_dir)
        self.prediction_table_dir = Path(prediction_table_dir) if prediction_table_dir is not None else self.output_dir.parent
        self.prediction_export = None
        self.emit = emit or (lambda *args: None)
        self.cancelled = cancelled or (lambda: False)
        self._audit = None
        self._control_count = None
        self.runner = ToolRunner(emit=self.emit, cancelled=self.cancelled, persist=lambda: self._record("tool"))
        self.client = JsonModelClient(settings, emit=self.emit, cancelled=self.cancelled, transport=transport,
                                      persist=lambda: self._record("model"))
        self.search_configuration=search_configuration(elements=elements,max_formulas=max_formulas,max_peaks=max_peaks)
        self.memory_configuration=memory_configuration(mode=memory_mode,root=memory_dir)
        self.execution_configuration=dict(search=self.search_configuration,memory=self.memory_configuration)
        self.scoring_configuration=load_scoring_config()
        self.execution_configuration["scoring"]=self.scoring_configuration
        self.nodes = RealNodes(self.client, self.runner, **self.search_configuration,family_reviews=self.family_reviews,memory_config=self.memory_configuration)
        self.latest = None
        self.graph_info = None
        self.control_events = []

    def _record(self, kind, *, snapshot=False):
        records = self.runner.records if kind == "tool" else self.client.records
        if self._audit is None:
            # Studio owns its checkpoint lifecycle and reads arrays between nodes.
            write_json(self.output_dir / f"{kind}_calls.json", records)
        else:
            self._audit.record(kind, records, snapshot=snapshot)

    def save_audit(self):
        for kind in ("tool", "model"):
            self._record(kind, snapshot=True)
            if self._audit is not None:
                journal = self._audit.calls[kind]
                if journal.dirty or not journal.snapshot.exists():
                    write_json(journal.snapshot, journal.previous)
                    journal.dirty = False

    def _save_controls(self):
        if self._control_count != len(self.control_events):
            write_json(self.output_dir / "control_events.json", self.control_events)
            self._control_count = len(self.control_events)

    def bundle(self):
        return dict(engine="workflow", state=self.latest.model_dump(mode="json") if self.latest else None,
                    orchestration="langgraph",graph=self.graph_info,control_events=self.control_events,
                    tool_calls=self.runner.records, model_calls=self.client.records, usage=self.client.usage,
                    evidence_index=build_evidence_index(self.latest,self.runner.records),
                    candidate_scores=score_candidates(self.latest,configuration=self.scoring_configuration) if self.latest else [],
                    candidate_progress=candidate_progress(self.latest) if self.latest else [],
                    prediction_record=build_prediction_record(self.latest,self.scoring_configuration)
                        if self.latest and self.latest.run_status=="finished" else None,
                    prediction_export=self.prediction_export)

    def save(self):
        if self._audit is not None and self._audit.failed:
            return
        self.save_audit()
        self._save_controls()
        bundle = self.bundle()
        write_json(self.output_dir / "evidence_index.json", bundle["evidence_index"])
        if self.latest:
            write_json(self.output_dir/"candidate_scores.json", bundle["candidate_scores"])
            write_json(self.output_dir/"candidate_progress.json", bundle["candidate_progress"])
            write_json(self.output_dir/"formula_review_records.json",
                [r.model_dump(mode="json") for r in self.latest.formula_assessment.review_records] if self.latest.formula_assessment else [])
        if self.latest and self.latest.facts_result:
            card = self.latest.facts_result.fact_card
            revision = (card.fact_card_id, len(card.formula_candidates))
            if getattr(self, "_fact_artifacts_revision", None) != revision:
                write_fact_card_artifacts(self.output_dir, card)
                self._fact_artifacts_revision = revision
        write_json(self.output_dir / "workflow.json", bundle)

    def run(self, spectrum, *, run_id,single_step=False):
        initial = WorkflowState.from_spectrum(run_id=run_id, spectrum=spectrum,
            model_profile=self.client.settings.model, code_version=ENGINE_VERSION,
            policy=WorkflowPolicy(memory_read=self.memory_configuration["mode"]=="read_only",memory_write=False),
            tool_versions=(ComponentVersion(name="deterministic_tools", version=self.runner.version),),
            capabilities=(Capability(name="model_api", status="unchecked", reason="配置已提供；实际请求结果见model_calls.json"),
                          Capability(name="predicted_spectrum", status="unavailable", reason="未接入")))

        return self._execute(initial=initial,run_id=run_id,single_step=single_step)

    def resume(self,*,run_id=None,single_step=False):
        manifest=read_json(self.output_dir/"run.json")
        if not manifest:raise ValueError("缺少LangGraph运行清单；旧版JSON历史不能直接恢复，请创建新运行")
        if run_id and run_id!=manifest["run_id"]:raise ValueError("run_id与检查点清单不一致")
        return self._execute(initial=None,run_id=manifest["run_id"],single_step=single_step)

    @staticmethod
    def inspect_saved(output_dir):
        directory=Path(output_dir)
        manifest=read_json(directory/"run.json")
        if not manifest or not (directory/"checkpoints.sqlite").is_file():
            raise ValueError("该运行没有LangGraph持久检查点")
        with checkpoint_saver(directory) as saver:
            engine=Workflow({},checkpointer=saver)
            info=engine.inspect(manifest["run_id"])
            state=info.pop("state")
            return dict(**info,state=state.model_dump(mode="json"),checkpoints=engine.history(manifest["run_id"]),
                        mermaid=engine.mermaid(),manifest=manifest)

    def _execute(self,*,initial,run_id,single_step):
        def publish(state):
            self.latest = state
            event = state.events[-1]
            self._audit.event(event)
            index = list(Stage).index(event.stage_id) + 1
            if event.kind == "stage_started":
                self.runner.begin_attempt(state.current_attempt_id)
                self.client.attempt_id=state.current_attempt_id
                self.emit("step_started", {"step": index, "max_steps": len(Stage)})
                self.emit("tool_call", {"tool_name": f"workflow:{event.stage_id.value} {STAGE_NAMES[event.stage_id]}",
                                        "tool_args": {"attempt_id": event.attempt_id}})
            else:
                self.emit("tool_result", {"tool_name": "workflow_control", "content":
                    f"{event.stage_id.value} {event.kind}: {event.reason}", "workflow_event": event.model_dump(mode="json")})
            # Keep the first in-flight run discoverable by Web after a crash.
            # Subsequent intermediate events are streamed, not full snapshots.
            if not single_step and (event.sequence == 1 or event.kind in ("route", "retry", "backtrack")):
                self.save()

        try:
            with ExitStack() as stack:
                stack.enter_context(run_lease(self.output_dir))
                current_fingerprint,packages=fingerprint(self.client.settings,self.runner.version,family_reviews=self.family_reviews,
                    execution_scope=self.execution_configuration)
                path=self.output_dir/"run.json"
                self._audit = RunAudit(self.output_dir, run_id)
                if initial is not None:
                    if path.exists():raise ValueError("输出目录已有运行清单；使用resume或新的输出目录")
                    manifest=dict(run_id=run_id,input_hash=initial.input_hash,fingerprint=current_fingerprint,
                                  audit_format=self._audit.format,
                                  engine_version=ENGINE_VERSION,packages=packages,family_reviews=self.family_reviews.model_dump(mode="json"),
                                  context_policy=workflow_catalog(),
                                  memory_configuration=self.memory_configuration,
                                  created_at=datetime.now(timezone.utc).isoformat())
                    self._audit.create()
                    write_json(path,manifest)
                    self.latest=initial
                else:
                    manifest=read_json(path)
                    if not manifest or manifest.get("fingerprint")!=current_fingerprint:
                        raise ValueError("代码、规则、工具、模型配置或依赖版本已变化，禁止混用旧检查点；请创建新运行")
                    if manifest.get("audit_format") != self._audit.format:
                        raise ValueError("调用日志格式不兼容，请创建新运行")
                    self._audit.restore(self.runner, self.client)
                    self.control_events=read_json(self.output_dir/"control_events.json",[])
                # LIFO: publish final artifacts while the process lease is held.
                # A rejected resume/lease never overwrites an existing run.
                stack.callback(self.save)
                self.control_events.append(dict(operation="start" if initial is not None else "step" if single_step else "resume",
                    timestamp=datetime.now(timezone.utc).isoformat(),run_id=run_id))
                self._save_controls()
                with checkpoint_saver(self.output_dir) as saver:
                    engine=Workflow(self.nodes.mapping(),on_state=publish,cancelled=self.cancelled,checkpointer=saver,
                        evidence_provider=self.nodes.trusted_evidence)
                    (self.output_dir/"graph.mmd").write_text(engine.mermaid(),encoding="utf-8")
                    try:
                        self.latest=(engine.run(initial,single_step=single_step) if initial is not None
                                     else engine.resume(run_id,single_step=single_step))
                    except WorkflowInterrupted:
                        self._mark_interrupted(run_id)
                        raise
                    finally:
                        if engine.graph.get_state(engine.config(run_id)).values:
                            info=engine.inspect(run_id)
                            durable_state=info.pop("state")
                            if durable_state.input_hash!=manifest["input_hash"]:raise ValueError("检查点输入哈希与清单不一致")
                            self.graph_info=dict(backend="langgraph",**info,
                                execution_status="finished" if info["finished"] else "interrupted" if self.cancelled() else "paused")
                            write_json(self.output_dir/"checkpoints.json",engine.history(run_id))
                if self.latest.run_status=="finished":
                    report=render_report(self.latest,self.runner.records,self.scoring_configuration)
                    (self.output_dir/"report.md").write_text(report,encoding="utf-8")
                    (self.output_dir/"audit_report.md").write_text(render_audit_report(self.latest,self.runner.records,self.scoring_configuration),encoding="utf-8")
                    self.prediction_export=save_prediction_record(
                        build_prediction_record(self.latest,self.scoring_configuration),self.output_dir,self.prediction_table_dir)
                    self.emit("tool_result",dict(tool_name="prediction_record",content=
                        "本次Top-1预测已登记；"+("汇总CSV等待更新（文件可能被占用），记录已保存；" if self.prediction_export["status"]=="csv_pending" else "")+
                        "汇总表："+self.prediction_export["csv_path"],prediction_export=self.prediction_export))
                    return report
                self.emit("tool_result",dict(tool_name="langgraph_control",content="流程已暂停；下个节点："+", ".join(self.graph_info["next_nodes"]),
                                             graph_checkpoint=self.graph_info))
                return "LangGraph已保存检查点。下个节点："+", ".join(self.graph_info["next_nodes"])+"。可单步执行或继续全部；尚未生成最终解谱结论。"
        finally:
            self.client.close()

    def _mark_interrupted(self,run_id):
        if self.latest:
            event=WorkflowEvent(sequence=len(self.latest.events)+1,timestamp=datetime.now(timezone.utc),
                kind="interrupted",stage_id=self.latest.current_stage,attempt_id=self.latest.current_attempt_id,
                reason="用户中止workflow；LangGraph保留已完成节点，显式恢复时继续未完成节点")
            self.latest=self.latest.validated_update(run_status="interrupted",current_attempt_id=None,
                termination_reason=event.reason,events=self.latest.events+(event,),
                stages=tuple(StageRuntime(stage_id=s.stage_id,attempts=s.attempts,
                    status="interrupted" if s.status=="running" else s.status) for s in self.latest.stages))
            self._audit.event(event)
            self.emit("tool_result",dict(tool_name="workflow_control",content=event.reason,workflow_event=event.model_dump(mode="json")))
            self.control_events.append(dict(operation="interrupted",timestamp=datetime.now(timezone.utc).isoformat(),run_id=run_id))
