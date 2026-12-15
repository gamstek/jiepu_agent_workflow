"""Small constructed/mock cases; no truth labels, external API or log replay."""
import copy
import json
from types import SimpleNamespace

import httpx
import pytest

from macfin.orchestration.spectrum.analysis_tools import formula_program_checks
from macfin.orchestration.spectrum.peak_relation_context import relation_view
from macfin.orchestration.core.schemas import FragmentRelationships,SpectrumInput,Stage
from test_real_integration import ModelTransport,service,spectrum
from test_scaffold_definition_recovery import rewrite


def test_input_warnings_do_not_correct_mass_or_change_formula_eligibility():
    formulas=[dict(candidate_id="cho",formula="C16H13O4",ppm_abs=2,dbe=10.5),
              dict(candidate_id="n",formula="H3N19",ppm_abs=.2,dbe=9)]
    peaks=[dict(peak_id="base",mz=137,relative_intensity_pct=100),dict(peak_id="above",mz=271.0993,relative_intensity_pct=28)]
    before=copy.deepcopy((formulas,peaks))
    result=formula_program_checks(formulas,"[M+H]+","missing_input",precursor_mz=270.089208928,peaks=peaks,
        fragment_support=[dict(formula_candidate_id=f["candidate_id"],strong_matched_peak_ids=[]) for f in formulas])
    assert [r["eligible"] for r in result["candidates"]]==[False,True]
    diagnostic=result["input_consistency"]
    assert diagnostic["status"]=="needs_review" and not diagnostic["automatic_correction"]
    assert {w["code"] for w in diagnostic["warnings"]}=={"strong_peaks_above_precursor","strongest_fragment_unsupported"}
    assert (formulas,peaks)==before
    normal=formula_program_checks([dict(candidate_id="cho",formula="C16H14O4",ppm_abs=1,dbe=10)],"[M+H]+","missing_input",
        precursor_mz=271.0965,peaks=peaks,fragment_support=[dict(formula_candidate_id="cho",strong_matched_peak_ids=["base"])])
    assert normal["input_consistency"]["status"]=="no_obvious_conflict"


def relation_fixture():
    peaks=[SimpleNamespace(peak_id="hi",mz=300,relative_intensity_pct=40),SimpleNamespace(peak_id="low",mz=169,relative_intensity_pct=5)]
    peaks += [SimpleNamespace(peak_id=f"w{i}",mz=100+i,relative_intensity_pct=1) for i in range(60)]
    fragments=[SimpleNamespace(candidate_id=f"ff-{fid}-{p.peak_id}",formula_candidate_id=fid,peak_id=p.peak_id)
        for fid in ("f1","f2") for p in peaks]
    rows=[]
    def add(fid,pid,error):
        rows.append(dict(candidate_id=f"floss-{len(rows):012x}",observation_id=f"loss{len(rows)}",formula_candidate_id=fid,
            from_fragment_id=None,to_fragment_id=f"ff-{fid}-{pid}",loss_formula="CO",exact_mass=28,error_mda=error,library_match_status="no_match"))
    for i in range(60):add("f1",f"w{i}",.001)
    for fid in ("f1","f2"):
        add(fid,"hi",.2);add(fid,"low",.9)
    return FragmentRelationships(scope="constructed selection candidates, not chemical evidence",formula_loss_candidates=rows),SimpleNamespace(
        spectrum=SimpleNamespace(peaks=peaks,precursor_mz=400),fragment_formula_candidates=fragments)


def test_bounded_relation_view_covers_strong_peaks_before_weak_alternatives():
    relations,card=relation_fixture();before=relations.model_dump_json()
    view=relation_view(relations,card,("f1","f2"),row_budget=4)
    selected=view["formula_loss_candidates"]
    assert {(r["formula_candidate_id"],r["assignment_fields"]["peak_id"]) for r in selected}=={
        ("f1","hi"),("f2","hi"),("f1","low"),("f2","low")}
    assert len(selected)==4 and all(r["source_kind"]=="precursor" for r in selected)
    for row in selected:
        fields=row["assignment_fields"]
        assert fields["loss_candidate_id"]==row["candidate_id"] and fields["fragment_candidate_id"]==row["to_fragment_id"]
        assert fields["loss_observation_id"]==row["observation_id"]
    assert view["relation_selection"]["selected_characters"]==len(json.dumps(selected,ensure_ascii=False,separators=(",",":")))
    clipped=relation_view(relations,card,("f1","f2"),row_budget=3)
    assert clipped["relation_selection"]["deferred_strong_count"]==1
    assert clipped["relation_selection"]["deferred_strong_peaks"]==[dict(formula_candidate_id="f2",peak_id="low")]
    tiny=relation_view(relations,card,("f1","f2"),character_budget=2)
    assert not tiny["formula_loss_candidates"] and tiny["relation_selection"]["deferred_strong_count"]==4
    assert relations.model_dump_json()==before


def test_s4_repair_keeps_bound_precursor_edge_and_copyable_ids(tmp_path):
    count=0;saved={}
    def change(title,payload,answer):
        nonlocal count
        if title!="ModificationChoice":return
        count+=1
        if count==1:
            option=next(r for r in payload["fragment_relationships"]["formula_loss_candidates"] if r["source_kind"]=="precursor")
            saved.update(option["assignment_fields"])
            bad=dict(saved,channel="constructed relation requiring a candidate binding")
            bad.pop("loss_candidate_id")
            answer["candidates"][0]["peak_assignments"]=[bad]
        else:
            target=next(p for t in payload["repair_task"]["targets"] for p in t["unexplained_peaks"] if p["peak"]["peak_id"]==saved["peak_id"])
            incoming=target["incoming_losses"][0]
            assert incoming["source_kind"]=="precursor"
            option=next(r for r in incoming["derived_compositions"] if r["assignment_fields"]["loss_candidate_id"]==saved["loss_candidate_id"])
            answer["candidates"][0]["peak_assignments"]=[dict(option["assignment_fields"],channel="element difference only; mechanism unknown")]
    run=service(tmp_path,rewrite(ModelTransport(),change));run.run(spectrum(),run_id="bound-strong-peak")
    assert count==2 and run.latest.validation_report.decision=="candidate_set"
    assert run.latest.policy.max_retries_per_stage==2
    final=run.latest.modification_assessment.candidates[0].peak_audit
    assert not final.unexplained_strong_peak_ids and not final.annotation_errors


def test_mass_warning_is_persisted_and_visible_without_reading_labels(tmp_path):
    def handler(request):
        body=json.loads(request.content);payload=json.loads(body["messages"][1]["content"])
        title=json.loads(body["messages"][0]["content"].split("JSON Schema:\n")[1])["title"]
        if title=="FormulaChoice":
            assert payload["formula_program_checks"]["input_consistency"]["status"]=="needs_review"
            answer=dict(active_formula_ids=[])
        else:
            assert title=="ReportSynthesis" and payload["input_consistency_warnings"]
            ref=payload["input_evidence_id"]
            answer=dict(headline="构造测试：输入质量含义待核对，未交付结构",headline_evidence_refs=[ref],
                sections=[dict(topic=t,statements=[dict(text="构造数据仅验证提示传递，不是化学结论",evidence_refs=[ref])])
                    for t in ("分子式","母核","取代基与位置","碎片与路径","结构与风险")],candidate_assessments=[])
        return httpx.Response(200,json=dict(choices=[dict(message=dict(content=json.dumps(answer)))]))
    source=SpectrumInput.from_peak_pairs(spectrum_id="constructed-input-warning",pairs=(("137.0234","100"),("161.0599","80"),("271.0993","28")),
        precursor_mz="270.089208928",declared_adduct="[M+H]+",precursor_source="user_declared")
    run=service(tmp_path,handler);report=run.run(source,run_id="input-warning")
    assert run.latest.formula_assessment is not None,[(a.stage_id,[e.message for e in a.errors]) for a in run.latest.attempt_history]
    warnings=[c for c in run.latest.formula_assessment.checks if c.target_id=="input_consistency"]
    assert warnings and all(c.status=="unknown" and c.evidence_refs for c in warnings)
    assert "输入一致性待核对" in report and "中性质量" in report
    assert run.latest.spectrum==source and not run.latest.facts_result.fact_card.precursor_hypotheses[0].confirmed
    assert run.latest.validation_report.decision=="abstain"
    altered=warnings[0].model_copy(update=dict(status="fail"))
    with pytest.raises(ValueError,match="formula check must target"):
        run.latest.validated_update(formula_assessment=run.latest.formula_assessment.model_copy(update=dict(checks=(altered,))))


def test_s2_sends_only_program_eligible_candidates_and_rejects_an_invalid_reply(tmp_path):
    replies = []

    def handler(request):
        messages = json.loads(request.content)["messages"]
        schema = json.loads(messages[0]["content"].rsplit("\nJSON Schema:\n", 1)[1])
        payload = json.loads(messages[1]["content"])
        assert schema["title"] == "FormulaChoice"
        allowed = payload["eligible_formula_ids"]
        assert allowed and "f1" not in allowed
        assert schema["properties"]["active_formula_ids"]["items"]["enum"] == allowed
        assert [row["candidate_id"] for row in payload["formula_candidates"]] == allowed
        assert [row["candidate_id"] for row in payload["formula_program_checks"]["candidates"]] == allowed
        summary = payload["fact_card"]
        assert summary["formula_candidates"] == payload["formula_candidates"]
        assert {row["formula_candidate_id"] for row in summary["predicted_isotopes"]} == set(allowed)
        assert payload["predicted_isotopes"] == summary["predicted_isotopes"]
        assert {row["formula_candidate_id"] for row in summary["fragment_summary"]["by_formula"]} == set(allowed)
        assert {row["formula_candidate_id"] for row in summary["formula_loss_summary"]["by_formula"]} == set(allowed)
        table = summary["fragment_candidates"]
        assert {row[table["columns"].index("formula_candidate_id")] for row in table["rows"]} <= set(allowed)
        assert {cid for h in payload["precursor_interpretation"]["hypotheses"]
                for cid in h["formula_candidate_ids"]} == set(allowed)
        selection = [allowed[0], "f1"] if not replies else [allowed[0]]
        replies.append(selection)
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(
            {"active_formula_ids": selection})}}]})

    source = SpectrumInput.from_peak_pairs(spectrum_id="constructed-s2-eligibility",
        pairs=(("137.0231", "100"), ("127.0388", "22"), ("99.0440", "5")),
        precursor_mz="403.1385", declared_adduct="[M+H]+", precursor_source="user_declared")
    run = service(tmp_path, handler)
    run.run(source, run_id="formula-eligibility", single_step=True)
    for _ in range(5):
        if run.latest.formula_assessment:
            break
        run = service(tmp_path, handler)
        run.resume(single_step=True)

    assert len(replies) == 2
    assert run.client.records[0]["output_failure_kind"] == "schema"
    assessment = run.latest.formula_assessment
    assert assessment.active_formula_ids == tuple(replies[1])
    assert any(row.candidate_id == "f1" and row.disposition == "program_rejected"
               for row in assessment.selection_records)
    assert any(row.target_id == "f1" and row.status == "fail" for row in assessment.checks)
    assert "f1" in {row.candidate_id for row in run.latest.facts_result.fact_card.formula_candidates}
