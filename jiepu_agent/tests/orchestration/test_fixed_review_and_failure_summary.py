"""Focused regression tests; no API calls and no uploaded-log replay."""
import json

import httpx

from macfin.orchestration.spectrum.formula_review import program_review_trigger
from macfin.orchestration.core.schemas import CheckResult, ModificationCandidate, ModificationAssessment, ScaffoldAssessment, ScaffoldCandidate, Stage
from test_real_integration import ModelTransport, service, spectrum
from test_scaffold_definition_recovery import rewrite


def test_failed_path_s6_timeout_is_one_call_with_a_small_packet(tmp_path):
    remote=ModelTransport(); packets=[]
    def handler(request):
        body=json.loads(request.content)
        title=json.loads(body["messages"][0]["content"].split("JSON Schema:\n")[1])["title"]
        if title=="ReportSynthesis":
            packets.append(json.loads(body["messages"][1]["content"]))
            raise httpx.ReadTimeout("synthetic timeout",request=request)
        response=remote(request)
        if title=="ModificationChoice":
            return httpx.Response(200,json={"choices":[{"message":{"content":'{"candidates":[]}'}}]})
        return response
    run=service(tmp_path,handler);run.run(spectrum(),run_id="one-failed-summary")
    assert len(packets)==1 and packets[0]["task"]=="abstention_summary"
    assert len(json.dumps(packets[0],ensure_ascii=False)) < 25000
    assert "fact_card" not in packets[0] and not packets[0]["rules"]
    assert run.latest.validation_report.decision=="abstain"
    assert run.latest.validation_report.synthesis_status=="unavailable"
    assert next(r.attempts for r in run.latest.stages if r.stage_id==Stage.REPORT)==1
    assert not run.latest.formula_review_count  # Missing local proposals isn't a numerical contradiction.


def test_modification_unit_deltas_come_from_catalog_and_format_errors_do_not_trigger_review(tmp_path):
    def change(title,payload,answer):
        if title=="ModificationChoice":
            answer["candidates"][0]["modifications"][0]["element_deltas"]=[dict(element="O",count=2)]
    run=service(tmp_path,rewrite(ModelTransport(),change));run.run(spectrum(),run_id="fixed-unit-deltas")
    assert run.latest.validation_report.selected_structure_ids==("str1",)
    assert run.latest.formula_review_count==0
    plan=next(c for c in run.runner.records if c["tool"]=="modification_plan_check")
    assert plan["arguments"]["modifications"][0]["element_deltas"]==[{"element":"O","count":1}]
    assert plan["output"]["computed_formula"]=="C15H10O4"
    assert any(r.get("program_normalized_modification_units") for r in run.client.records)
    # Reuse this computed state to isolate the S4 trigger. The base peak has
    # fragment matches, so failed unit specification must not cause a review.
    sc=ScaffoldCandidate(candidate_id="generic",formula_candidate_id=run.latest.formula_assessment.active_formula_ids[0],
        family_id="other",subtype="generic",applicability="needs_review",tool_verdict="not_run",evidence_refs=("call-1",))
    def result(identity):
        return ModificationAssessment(attempt_id="check:S4:1",status="failed",candidates=(ModificationCandidate(
            candidate_id="mod",scaffold_candidate_id="generic",core_formula="C15H10O2",modifications=(),
            consistency_checks=tuple(CheckResult(check_id="mod:"+key,target_id="mod",status=value,reason="fixture",evidence_refs=("call-1",))
                for key,value in [("core_definition","pass"),("modification_identity",identity),("balance","fail")]),evidence_refs=("call-1",)),))
    state=run.latest.model_copy(update={"current_stage":Stage.MODIFICATION,"current_attempt_id":"check:S4:1",
        "scaffold_assessment":ScaffoldAssessment(attempt_id="check:S3:1",status="partial",candidates=(sc,))})
    assert program_review_trigger(state,result("fail")) is None
    assert program_review_trigger(state,result("pass")).reason_codes==("all_checked_modification_compositions_unbalanced",)
