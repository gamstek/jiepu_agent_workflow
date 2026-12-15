"""Report regression: readable evidence and bounded, non-spurious S6 checks."""
import json

import pytest

from macfin.orchestration.reporting.evidence_display import EvidencePresenter,build_evidence_index
from macfin.orchestration.reporting.reporting import asserts_missing_complementary_candidates,bound_assessment_targets
from macfin.orchestration.core.schemas import Evidence
from macfin.orchestration.core.state import WorkflowState
from macfin.orchestration.core.service import render_report,render_audit_report
from test_real_integration import ModelTransport,service,spectrum


@pytest.mark.parametrize("text",[
    "互补对pair1数值存在；能否支持定位/机理未验证，不能笼统称缺少互补离子对。",
    "互补数值候选 pair1 存在，但其是否支持定位/机理未验证，不能笼统写缺少互补离子对。",
    "不能说不存在互补离子对，pair1已计算出。",
    "并非未检出互补离子，候选存在。",
    "缺少可独立验证位点的互补离子对证据。",
    "缺少互补离子对的机理验证。",
    "其他互补离子对未检出。",
    "互补离子候选存在，但实测同位素缺失。",
])
def test_presence_check_does_not_reject_negation_or_missing_mechanistic_validation(text):
    assert not asserts_missing_complementary_candidates(text)


@pytest.mark.parametrize("text",[
    "缺少互补离子对证据。", "未检出互补离子对。", "不存在任何互补离子对。",
    "互补离子对完全缺失。", "pair1候选存在；但不存在互补离子对。",
    "不能确证结构，未检出互补离子对。",
])
def test_explicit_absence_claim_still_fails_when_candidates_exist(text):
    assert asserts_missing_complementary_candidates(text)


def test_target_budget_reserves_required_candidates_and_records_omissions():
    required=[dict(target_id="s",target_kind="structure")]
    optional=[dict(target_id=f"f{i}",target_kind="formula") for i in range(10)]
    allowed,omitted=bound_assessment_targets(required,optional+required)
    assert len(allowed)==8 and len(omitted)==3 and allowed[0]==required[0]
    assert {x["target_id"] for x in allowed}.isdisjoint({x["target_id"] for x in omitted})
    with pytest.raises(ValueError,match="required"):
        bound_assessment_targets(optional,[])


def test_evidence_summaries_use_logged_output_not_model_claims():
    state=WorkflowState.from_spectrum(run_id="evidence",spectrum=spectrum()).validated_update(
        evidence_registry=(Evidence(evidence_id="call-0001",kind="tool",reference="tool_calls.json#call-0001",description="enumerate_formulas"),))
    record=dict(call_id="call-0001",tool="enumerate_formulas",stage="S1",status="success",cache_hit=False,source_call_id="call-0001",
        arguments=dict(neutral_mass=458.084623548,ppm_tol=5,elements="CHNO"),output=dict(count=24,candidates=[]))
    row=build_evidence_index(state,[record])[0]
    assert row["summary"]=="返回24个候选分子式" and "CHNO" in row["parameters"]
    assert "不证明唯一" in row["scope"] and row["tool_name"]=="enumerate_formulas"
    view=EvidencePresenter(state,[record]);assert "分子式枚举〔call-0001〕"==view.refs(["call-0001"])
    appendix="\n".join(view.appendix());assert "enumerate_formulas" in appendix and "24个" in appendix
    historical=build_evidence_index(state)[0]
    assert "未提供" in historical["summary"] and "24" not in historical["summary"]
    assert "未解析来源" in view.refs(["missing-source"])


def test_error_and_cache_sources_are_visible_without_claiming_independent_evidence():
    state=WorkflowState.from_spectrum(run_id="cache-display",spectrum=spectrum())
    rows=[dict(call_id="call-1",tool="validate_structure",stage="S5",status="success",arguments={},output=dict(smiles_valid=False,formula_match=False)),
          dict(call_id="call-2",tool="validate_structure",stage="S5",status="success",arguments={},
               output=dict(smiles_valid=False,formula_match=False),cache_hit=True,source_call_id="call-1"),
          dict(call_id="call-3",tool="validate_structure",stage="S5",status="error",arguments={},error_type="RuntimeError")]
    view=EvidencePresenter(state,rows)
    text="\n".join(view.appendix(all_entries=True))
    assert "调用未成功" in text and "缓存复用自call-1" in text and "SMILES合法性=不通过" in text


def test_full_report_exports_readable_index_and_preserves_machine_result(tmp_path):
    remote=ModelTransport();run=service(tmp_path,remote);report=run.run(spectrum(),run_id="readable-report")
    state=run.latest
    audit=(tmp_path/"audit_report.md").read_text(encoding="utf-8")
    enumerated=next(r["call_id"] for r in run.runner.records if r["tool"]=="enumerate_formulas")
    assert f"分子式枚举〔{enumerated}〕" in audit
    assert "enumerate_formulas" in audit and "### 证据索引" in audit
    assert "分子式" in report
    index=json.loads((tmp_path/"evidence_index.json").read_text(encoding="utf-8"))
    bundle=json.loads((tmp_path/"workflow.json").read_text(encoding="utf-8"))
    assert index==bundle["evidence_index"] and index[0]["tool_name"]=="enumerate_formulas"
    def machine(text):return json.loads(text.split("<batch_result>")[-1].split("</batch_result>")[0])
    assert machine(report)==machine(render_report(state))==machine(render_audit_report(state,run.runner.records))
    assert state.validation_report.selected_structure_ids==("str1",)
    # Summaries are rendered after the model response, never sent back as extra
    # prompt content and never charged through another model call.
    assert len(remote.calls)==5
    for call in remote.calls:
        assert "evidence_index" not in json.loads(call["messages"][1]["content"])


def test_s6_input_list_is_bounded_with_selected_lineage_first(tmp_path):
    remote=ModelTransport()
    def handler(request):
        response=remote(request);body=json.loads(request.content)
        title=json.loads(body["messages"][0]["content"].split("JSON Schema:\n")[1])["title"]
        if title=="FormulaChoice":
            payload=json.loads(body["messages"][1]["content"])
            data=response.json();answer=json.loads(data["choices"][0]["message"]["content"])
            answer["active_formula_ids"]=[r["candidate_id"] for r in payload["formula_program_checks"]["candidates"] if r["eligible"]][:5]
            data["choices"][0]["message"]["content"]=json.dumps(answer)
            import httpx
            return httpx.Response(200,json=data)
        return response
    run=service(tmp_path,handler);run.run(spectrum(),run_id="report-budget")
    payload=json.loads(remote.calls[-1]["messages"][1]["content"])
    allowed=payload["allowed_assessment_targets"]
    assert len(allowed)<=8 and payload["assessment_budget"]["allowed_count"]==len(allowed)
    assert allowed[0]==dict(target_id="str1",target_kind="structure")
    fid=run.latest.scaffold_assessment.candidates[0].formula_candidate_id
    assert allowed[1]==dict(target_id=fid,target_kind="formula")
