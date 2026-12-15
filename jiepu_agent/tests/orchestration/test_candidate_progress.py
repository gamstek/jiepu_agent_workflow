import json
from types import SimpleNamespace as Obj

from macfin.orchestration.reporting.candidate_display import candidate_progress
from macfin.orchestration.core.service import render_report
from test_real_integration import ModelTransport,service,spectrum


def pending_branch(state):
    original=state.scaffold_assessment.candidates[0]
    sc=original.model_copy(update=dict(candidate_id="sc-pending",subtype="chalcone"))
    base=state.modification_assessment.candidates[0]
    peak=state.spectrum.peaks[0]
    check=base.consistency_checks[0].model_copy(update=dict(check_id="mod-pending:strong_peak_audit",
        target_id="mod-pending",status="unknown",reason="未解释强峰："+peak.peak_id))
    mod=base.model_copy(update=dict(candidate_id="mod-pending",scaffold_candidate_id=sc.candidate_id,
        consistency_checks=(check,)))
    history=tuple(a.model_copy(update=dict(result=a.result.model_copy(update=dict(candidates=a.result.candidates+(mod,)))))
        if a.stage_id=="S4" and a.result else a for a in state.attempt_history)
    synthesis=state.validation_report.synthesis
    rating=synthesis.candidate_assessments[0].model_copy(update=dict(target_id=sc.candidate_id,
        target_kind="scaffold",model_self_rating_pct=45))
    report=state.validation_report.model_copy(update=dict(synthesis=synthesis.model_copy(
        update=dict(candidate_assessments=synthesis.candidate_assessments+(rating,)))))
    return state.model_copy(update=dict(scaffold_assessment=state.scaffold_assessment.model_copy(
        update=dict(candidates=(original,sc))),attempt_history=history,validation_report=report))


def test_deferred_scaffold_is_visible_but_not_promoted_into_structure_top_k(tmp_path):
    run=service(tmp_path,ModelTransport());run.run(spectrum(),run_id="progress")
    state=pending_branch(run.latest)
    rows=candidate_progress(state)
    assert rows[0]["status"]=="retained_structure"
    pending=rows[1]
    assert pending["status"]=="modification_not_ready"
    assert pending["retained_structure_ids"]==[] and pending["model_self_rating_pct"]==45
    assert "m/z "+str(state.spectrum.peaks[0].mz) in pending["reason"]
    text=render_report(state)
    pending_section=text.split("未生成可用结构的母核候选",1)[1]
    assert "查尔酮母核候选" in pending_section and "修饰方案尚未通过必要检查" in pending_section
    assert pending["reason"] in pending_section
    assert state.validation_report.selected_structure_ids==run.latest.validation_report.selected_structure_ids
    assert run.bundle()["candidate_progress"]==json.loads((tmp_path/"candidate_progress.json").read_text(encoding="utf-8"))


def test_backtrack_does_not_reuse_prior_scaffold_branch_history(tmp_path):
    run=service(tmp_path,ModelTransport());run.run(spectrum(),run_id="progress-backtrack")
    state=pending_branch(run.latest)
    scaffold=state.scaffold_assessment.model_copy(update=dict(attempt_id="new-S3"))
    history=state.attempt_history+(Obj(attempt_id="new-S3",stage_id="S3",result=scaffold),)
    state=state.model_copy(update=dict(scaffold_assessment=scaffold,attempt_history=history,
        modification_assessment=None,structure_candidates=None,validation_report=None))
    assert all(r["status"]=="no_modification_proposal" for r in candidate_progress(state))
