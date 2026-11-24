"""Shared facts and retries must not expand with full audit input matrices."""
import json
from types import SimpleNamespace

from macfin.orchestration.schemas import Stage,WorkflowError
from macfin.orchestration.shared_context import compact_fact_card,retry_feedback


def test_retry_size_is_independent_of_bulk_audit_inputs_and_old_attempts():
    previous=SimpleNamespace(attempt_id="run:S4:1",result=None,
        errors=(WorkflowError(error_type="PeakAnalysisIncomplete",message="repair p1",retryable=True),))
    def record(attempt,bulk):
        return dict(call_id="call-1",tool="peak_assignment_audit",status="success",invocation=attempt+":1",
            arguments=dict(formula_candidate_id="f2",precursor_mz="403.1385",fragments=bulk,
                loss_observations=bulk,paths=bulk,peaks=bulk,assignments=bulk),
            output=dict(rows=bulk,unexplained_strong_peak_ids=["p1"],invalid_assignments=["fix p2"]))
    small=retry_feedback(previous,Stage.MODIFICATION,[record(previous.attempt_id,[])])
    large_record=record(previous.attempt_id,[{"full_matrix":"x"*10000}]*200)
    large=retry_feedback(previous,Stage.MODIFICATION,[record("run:S3:1",["unrelated"]),large_record,
                                                    record("run:S4:2",["future"])])
    assert small==large
    assert len(json.dumps(large))<2000
    assert large["program_outputs"][0]["output"]["unexplained_strong_peak_ids"]==["p1"]
    assert large["program_outputs"][0]["output"]["invalid_assignments"]==["fix p2"]
    assert large["program_outputs"][0]["source_reference"]=="tool_calls.json#call-1"
    assert large_record["arguments"]["fragments"]  # lossless original evidence still exists


def test_assembly_retry_keeps_actual_formula_difference_and_structure_checks():
    previous=SimpleNamespace(attempt_id="run:S5:1",result=None,errors=())
    output=dict(computed_formula="C2H6",formula_match=False,actual_minus_target_elements={"C":-19},core_match="fail")
    record=dict(call_id="call-2",tool="validate_structure",status="success",invocation="run:S5:1:1",
        arguments=dict(smiles="CC",target_formula="C21H22O8"),output=output)
    feedback=retry_feedback(previous,Stage.ASSEMBLY,[record])
    assert feedback["program_outputs"][0]["output"]==output
    assert not retry_feedback(previous,Stage.FORMULA,[record])["program_outputs"]


def test_compact_card_keeps_weak_peaks_candidates_and_explicit_calculation_states():
    from pathlib import Path
    from macfin.orchestration.schemas import FactCard
    sample=Path(__file__).resolve().parents[3]/"outputs/fact_cards_v0_6_20261115/04/fact_card.json"
    card=FactCard.model_validate_json(sample.read_text(encoding="utf-8"))
    before=card.model_dump_json();summary=compact_fact_card(card)
    assert len(summary["peaks"])==len(card.spectrum.peaks)
    assert any(float(p["relative_intensity_pct"])<1 for p in summary["peaks"])
    assert len(summary["formula_candidates"])==len(card.formula_candidates)
    assert {r[0] for r in summary["fragment_candidates"]["rows"]}=={
        f.candidate_id for f in card.fragment_formula_candidates}
    assert len(summary["precursor_losses"]["rows"])==sum(r.from_peak_id is None for r in card.neutral_losses)
    counts=summary["fragment_summary"]["computation_status_counts"]
    assert counts["available"]>0 and counts["no_match"]>0
    assert summary["coverage"]["not_computed_peak_ids"]==list(card.coverage.not_computed_peak_ids)
    assert summary["observed_isotopes"]["status"]=="missing_input"
    assert len(json.dumps(summary,ensure_ascii=False))<len(before)/5
    assert card.model_dump_json()==before


def test_upstream_analysis_reaches_modification_and_assembly_models(tmp_path):
    import httpx
    from test_real_integration import ModelTransport,service,spectrum
    remote=ModelTransport();seen=[]
    def handler(request):
        response=remote(request)
        body=json.loads(request.content)
        title=json.loads(body["messages"][0]["content"].split("JSON Schema:\n")[1])["title"]
        payload=json.loads(body["messages"][1]["content"])
        if title=="ModificationChoice":
            assert payload["scaffolds"][0]["analysis"]["uncertainty"]=="S3 synthetic uncertainty"
            seen.append("S3-to-S4")
        if title=="StructureChoice":
            assert payload["modifications"][0]["analysis"]["uncertainty"]=="S4 synthetic uncertainty"
            assert payload["modifications"][0]["peak_assignments"]
            seen.append("S4-to-S5")
        if title in ("ScaffoldChoice","ModificationChoice"):
            data=response.json();answer=json.loads(data["choices"][0]["message"]["content"])
            kind,stage=("scaffold","S3") if title=="ScaffoldChoice" else ("modification","S4")
            candidate=answer["candidates"][0]
            candidate["analysis"]=dict(target_id=candidate["candidate_id"],target_kind=kind,
                confidence_level="weak",uncertainty=stage+" synthetic uncertainty")
            data["choices"][0]["message"]["content"]=json.dumps(answer)
            return httpx.Response(200,json=data)
        return response
    run=service(tmp_path,handler);run.run(spectrum(),run_id="shared-reasoning")
    assert seen==["S3-to-S4","S4-to-S5"]
    assert run.latest.validation_report.decision=="candidate_set" and len(remote.calls)==5
