from types import SimpleNamespace

from macfin.orchestration.core.schemas import SpectrumInput, Stage, ValidationReport
from macfin.orchestration.core.service import render_audit_report, render_report, report_outcome_line
from macfin.orchestration.core.state import WorkflowState


def test_s4_report_opens_with_readable_conclusion_and_preserves_technical_reason():
    reason="S4: node failed or attempt budget exhausted"
    spectrum=SpectrumInput.from_peak_pairs(spectrum_id="report-display-only",pairs=(("100","100"),),
        precursor_mz="101",declared_adduct="[M+H]+")
    state=WorkflowState.from_spectrum(run_id="report-display",spectrum=spectrum).validated_update(
        current_stage=Stage.REPORT,termination_reason=reason,
        validation_report=ValidationReport(attempt_id="report-display:S6:1",status="partial",decision="abstain",exit_reason=reason))
    before=state.model_dump_json()
    report=render_report(state)
    opening=report.split("### 一、分子式",1)[0]
    assert "结论：取代基与碎片解释尚未通过完整检查，暂未得到可交付结构。" in opening
    assert reason not in opening and "程序结论" not in opening
    assert reason in render_audit_report(state)
    assert state.model_dump_json()==before and state.validation_report.exit_reason==reason


def test_success_and_unknown_failure_do_not_expose_internal_error_text():
    selected=SimpleNamespace(termination_reason=None,
        validation_report=SimpleNamespace(selected_structure_ids=("s1",),exit_reason="Internal success reason"))
    assert report_outcome_line(selected)=="结论：已保留通过当前程序检查的候选结构，尚未确证。"
    failed=SimpleNamespace(termination_reason="Unexpected internal failure",
        validation_report=SimpleNamespace(selected_structure_ids=(),exit_reason="Internal error"))
    assert report_outcome_line(failed)=="结论：本轮未得到可交付结构，保留已有分析与证据。"
