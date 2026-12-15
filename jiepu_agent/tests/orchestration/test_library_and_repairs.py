"""Regression for the uploaded failures and real library evidence boundaries."""
import json
from pathlib import Path

import httpx
import pytest

from macfin.orchestration.spectrum.calculations import library
from macfin.orchestration.spectrum.analysis_tools import peak_assignment_audit
from macfin.orchestration.llm.model_client import JsonModelClient,ModelSettings
from macfin.orchestration.core.real_nodes import FormulaChoice,RuleRetriever
from macfin.orchestration.core.schemas import Stage
from macfin.orchestration.core.workflow import RetryableNodeError
from test_real_integration import ModelTransport,service,spectrum


PEAKS=[[100.0,100],[150.0,25],[200.0,9]]


def config(tmp_path, records=None, fmt="json", text=None):
    path=tmp_path/("reference."+fmt)
    path.write_text(text if text is not None else json.dumps(records or [dict(id="r1",name="synthetic reference",
        precursor_mz=300,adduct="[M+H]+",formula="C15H10O4",peaks=PEAKS)]),encoding="utf-8")
    cfg=tmp_path/"library.json"
    cfg.write_text(json.dumps(dict(sources=[dict(name="test",path=path.name,format=fmt)])),encoding="utf-8")
    return cfg


def search(cfg,adduct="[M+H]+"):
    return json.loads(library.search_spectral_library(300,adduct,json.dumps(PEAKS),config_path=str(cfg)))


def test_real_library_match_with_identity_and_source_hash(tmp_path):
    cfg=config(tmp_path);r=search(cfg)
    assert r["status"]=="matched" and r["matches"][0]["score"]==pytest.approx(1)
    m=r["matches"][0]
    assert m["matched_peak_count"]==3 and m["record_id"]=="r1" and len(m["source_sha256"])==64
    assert r["parameters"]["score_algorithm"]=="sqrt_intensity_cosine_one_to_one_v1"


def test_polarity_mismatch_is_not_a_spectral_match(tmp_path):
    r=search(config(tmp_path),"[M-H]-")
    assert r["status"]=="no_match" and not r["matches"]


def test_text_knowledge_is_never_scored_as_a_reference(tmp_path):
    cfg=config(tmp_path,records={"figures":[{"mz_annotations":[300,100,150,200]}]})
    d=json.loads(cfg.read_text());d["sources"][0]["kind"]="text_knowledge";cfg.write_text(json.dumps(d))
    r=search(cfg)
    assert r["status"]=="unavailable" and r["sources"][0]["status"]=="not_spectral" and not r["matches"]


def test_missing_source_and_invalid_source_are_distinct(tmp_path):
    cfg=config(tmp_path,text="broken json")
    assert search(cfg)["status"]=="error"
    (tmp_path/"reference.json").unlink()
    assert search(cfg)["status"]=="unavailable"


def test_missing_adduct_does_not_get_assumed_from_charge(tmp_path):
    cfg=config(tmp_path,records=[dict(precursor_mz=300,charge=1,peaks=PEAKS)])
    r=search(cfg)
    assert not r["matches"] and r["sources"][0]["rejected_records"]==1 and r["incomplete"]


@pytest.mark.parametrize("fmt,text",[
    ("mgf","BEGIN IONS\nTITLE=reference\nPEPMASS=300\nADDUCT=[M+H]+\n100 100\n150 25\n200 9\nEND IONS\n"),
    ("msp","Name: reference\nPrecursorMZ: 300\nPrecursor_type: [M+H]+\nNum Peaks: 3\n100 100\n150 25\n200 9\n"),
    ("mona_json",json.dumps([dict(id="mona1",metaData=[dict(name="precursor m/z",value="300"),dict(name="precursor type",value="[M+H]+")],
        compound=[dict(names=[dict(name="reference")])],spectrum="100:100 150:25 200:9")]))])
def test_supported_reference_formats(tmp_path,fmt,text):
    assert search(config(tmp_path,fmt=fmt,text=text))["status"]=="matched"


def test_changed_source_is_not_silently_reused(tmp_path):
    cfg=config(tmp_path);sources=library.library_sources(str(cfg))
    (tmp_path/"reference.json").write_text("[]")
    r=library.search_library(300,"[M+H]+",PEAKS,sources)
    assert r["status"]=="error" and "changed" in r["sources"][0]["reason"]


def test_zero_intensity_entries_cannot_inflate_matched_peak_count(tmp_path):
    cfg=config(tmp_path,records=[dict(precursor_mz=300,adduct="[M+H]+",peaks=[[100,100],[150,0],[200,0]])])
    assert search(cfg)["status"]=="no_match"


def test_incomplete_msp_peak_block_is_not_silently_scored(tmp_path):
    cfg=config(tmp_path,fmt="msp",text="Name: incomplete\nPrecursorMZ: 300\nPrecursor_type: [M+H]+\nNum Peaks: 4\n100 100\n150 25\n200 9\n")
    result=search(cfg)
    assert not result["matches"] and result["sources"][0]["rejected_records"]==1


@pytest.mark.parametrize("channel,invalid",[("A-ring RDA fragment C7H7O3",False),("B-ring-related C7H7O2",False),
    ("1,3A-",True),("0,3B⁻ 133.0294",True),("1,3A+ C7H7O3",False),("[M-H]- fragment",True)])
def test_charge_labels_are_distinguished_from_ring_hyphens(channel,invalid):
    r=peak_assignment_audit(peaks=[dict(peak_id="p",mz=139,relative_intensity_pct=100)],precursor_mz=459,
        computed_peak_ids=["p"],fragments=[dict(candidate_id="ff",formula_candidate_id="f",peak_id="p",ppm_abs=1,charge=1)],
        paths=[],assignments=[dict(peak_id="p",fragment_candidate_id="ff",channel=channel,rule_refs=["r"])],
        formula_candidate_id="f",allowed_rule_ids=["r"])
    assert bool(r["invalid_assignments"])==invalid


def test_truncation_is_logged_and_next_graph_attempt_gets_larger_budget():
    bodies=[]
    def handler(request):
        body=json.loads(request.content);bodies.append(body)
        if len(bodies)==1:return httpx.Response(200,json=dict(id="truncated-test",choices=[dict(finish_reason="length",message=dict(content='{"active_formula_ids":['))],usage={}))
        return httpx.Response(200,json=dict(choices=[dict(finish_reason="stop",message=dict(content='{"active_formula_ids":[]}'))],usage={}))
    c=JsonModelClient(ModelSettings("https://fixture.invalid","fixture","fixture"),transport=httpx.MockTransport(handler))
    try:
        c.attempt_id="test:S3:1"
        with pytest.raises(RetryableNodeError,match="截断"):c.request(Stage.SCAFFOLD,"",{},FormulaChoice)
        assert c.records[0]["status"]=="truncated" and c.records[0]["finish_reason"]=="length"
        # A crash/resume inside the same attempt replays the saved truncation,
        # rather than silently making a new request with a different budget.
        with pytest.raises(RetryableNodeError,match="截断"):c.request(Stage.SCAFFOLD,"",{},FormulaChoice)
        assert len(bodies)==1
        c.attempt_id="test:S3:2";c.request(Stage.SCAFFOLD,"",{},FormulaChoice)
        assert bodies[0]["max_tokens"]==8192 and bodies[1]["max_tokens"]==16384
    finally:c.close()


def test_only_neutral_composition_excerpt_crosses_package_polarity():
    r=RuleRetriever();chosen=r.retrieve(Stage.SCAFFOLD,["flavan-3-ol","galloyl"],"[M+H]+")
    gallate=[e.reference for e,_ in chosen if "gallate-esi/" in e.reference]
    assert gallate==["skills/flavonoid-proanthocyanidin-gallate-esi/rules/composition-mass-only.md"]
    # Repeated terms from all arithmetic templates cannot drown out this rule.
    chosen=r.retrieve(Stage.SCAFFOLD,["methoxy","hydroxy","acetyl"]*100+["galloyl"],"[M+H]+")
    assert any(e.reference.endswith("composition-mass-only.md") for e,_ in chosen)


def test_retrieval_is_a_durable_node_and_absence_does_not_stop_analysis(tmp_path,monkeypatch):
    cfg=config(tmp_path);(tmp_path/"reference.json").unlink();monkeypatch.setenv("WORKFLOW_LIBRARY_CONFIG",str(cfg))
    remote=ModelTransport();run=service(tmp_path/"run",remote);report=run.run(spectrum(),run_id="library-node")
    assert [a.stage_id.value for a in run.latest.attempt_history]==["S1","S2","R","S3","S4","S5","S6"]
    assert run.latest.retrieval_result.search.status=="unavailable" and run.latest.validation_report.decision=="candidate_set"
    assert "数据源不可用" in (run.output_dir/"audit_report.md").read_text(encoding="utf-8")
    assert any(c["tool"]=="search_spectral_library" and c["stage"]=="R" for c in run.runner.records)
    s3=json.loads(remote.calls[1]["messages"][1]["content"])
    assert s3["library_retrieval"]["query_input_hash"]==run.latest.input_hash


def test_invalid_annotation_does_not_erase_another_scaffold(tmp_path):
    remote=ModelTransport()
    def handler(request):
        response=remote(request);body=json.loads(request.content)
        schema=json.loads(body["messages"][0]["content"].split("JSON Schema:\n")[1])
        if schema["title"]=="ScaffoldChoice":
            data=response.json();answer=json.loads(data["choices"][0]["message"]["content"])
            good=answer["candidates"][0];bad=json.loads(json.dumps(good));bad["candidate_id"]="bad-annotation"
            bad["peak_assignments"][0]["channel"]="1,3A-"
            answer["candidates"]=[bad,good];data["choices"][0]["message"]["content"]=json.dumps(answer)
            return httpx.Response(200,json=data)
        return response
    run=service(tmp_path,handler);run.run(spectrum(),run_id="annotation-salvage")
    s3=next(a for a in run.latest.attempt_history if a.stage_id==Stage.SCAFFOLD)
    assert s3.outcome=="partial" and len(s3.result.candidates)==2
    assert s3.result.peak_audits[0].annotation_errors and not s3.result.peak_audits[1].annotation_errors


def test_library_manifest_change_rejects_checkpoint_resume(tmp_path,monkeypatch):
    cfg=config(tmp_path);monkeypatch.setenv("WORKFLOW_LIBRARY_CONFIG",str(cfg))
    run=service(tmp_path/"run",ModelTransport());run.run(spectrum(),run_id="library-fingerprint",single_step=True)
    (tmp_path/"reference.json").write_text("[]")
    resumed=service(tmp_path/"run",ModelTransport())
    with pytest.raises(ValueError,match="变化"):resumed.resume()


def test_local_library_hit_reaches_s6_with_real_score(tmp_path,monkeypatch):
    source=spectrum();cfg=config(tmp_path,records=[dict(id="synthetic-reference",name="fixture reference, not experimental truth",
        precursor_mz=float(source.precursor_mz),adduct=source.declared_adduct,formula="C15H10O4",
        peaks=[[float(p.mz),float(p.relative_intensity_pct)] for p in source.peaks])])
    monkeypatch.setenv("WORKFLOW_LIBRARY_CONFIG",str(cfg));remote=ModelTransport();run=service(tmp_path/"run",remote)
    report=run.run(source,run_id="library-hit")
    assert run.latest.retrieval_result.search.status=="matched"
    s6=json.loads(remote.calls[-1]["messages"][1]["content"])
    assert s6["library_retrieval"]["search"]["matches"][0]["score"]==pytest.approx(1)
    assert s6["program_evidence_availability"]["spectral_library"]["match_count"]==1
    match=run.latest.retrieval_result.search.matches[0]
    assert match.record_id=="synthetic-reference" and match.score==pytest.approx(1)


def test_s4_selects_program_composition_without_rewriting_element_counts(tmp_path):
    remote=ModelTransport();selected=[]
    def handler(request):
        body=json.loads(request.content);schema=json.loads(body["messages"][0]["content"].split("JSON Schema:\n")[1])
        if schema["title"]=="ModificationChoice":
            payload=json.loads(body["messages"][1]["content"]);sc=payload["scaffolds"][0];option=sc["composition_options"][0]
            selected.append(option)
            answer=dict(candidates=[dict(candidate_id="mod1",scaffold_candidate_id=sc["candidate_id"],
                composition_option_id=option["option_id"],evidence_refs=payload["formula_candidates"][0]["evidence_refs"])])
            return httpx.Response(200,json=dict(choices=[dict(message=dict(content=json.dumps(answer)))]))
        return remote(request)
    run=service(tmp_path,handler);run.run(spectrum(),run_id="program-composition")
    mod=run.latest.modification_assessment.candidates[0]
    assert mod.composition_option_id==selected[0]["option_id"]
    assert mod.core_formula==selected[0]["core_formula"]
    assert [(m.name,m.count) for m in mod.modifications]==[(m["name"],m["count"]) for m in selected[0]["modifications"]]
    assert all(t.status=="pass" for t in mod.consistency_checks)


def test_galloyl_template_receives_composition_loss_support():
    from macfin.orchestration.spectrum.analysis_tools import scaffold_screen
    loss=dict(candidate_id="floss-test",formula_candidate_id="f",from_fragment_id=None,to_fragment_id="ff",loss_formula="C7H4O4",
        observation_id="loss-test",error_mda=0.2)
    screen=scaffold_screen([dict(candidate_id="f",formula="C22H18O11")],[],"[M+H]+",[loss])
    row=next(r for r in screen["rows"] if r["subtype"]=="flavan-3-ol")
    assert row["direct_unit_loss_matches"][0]["modification"]=="galloyl"
    assert row["direct_unit_loss_matches"][0]["loss_candidate_id"]=="floss-test"
    assert row["direct_unit_loss_matches"][0]["option_id"]==row["composition_options"][0]["option_id"]


@pytest.mark.parametrize("extra_kind",["formula","modification"])
def test_s6_can_assess_known_upstream_layers_without_changing_required_targets(extra_kind):
    from macfin.orchestration.reporting.reporting import validate_synthesis
    from macfin.orchestration.core.schemas import ReportSynthesis
    def assessment(target,kind):return dict(target_id=target,target_kind=kind,confidence_level="weak",uncertainty="fixture only")
    report=ReportSynthesis(headline="fixture",headline_evidence_refs=["e"],
        sections=[dict(topic=t) for t in ("分子式","母核","取代基与位置","碎片与路径","结构与风险")],
        candidate_assessments=[assessment("sc","scaffold"),assessment("extra",extra_kind)])
    payload=dict(report_targets=[dict(target_id="sc",target_kind="scaffold")],
        allowed_assessment_targets=[dict(target_id="sc",target_kind="scaffold"),dict(target_id="extra",target_kind=extra_kind)],allowed_evidence_ids=["e"])
    validate_synthesis(report,payload)
    omitted=report.model_copy(update=dict(candidate_assessments=report.candidate_assessments[1:]))
    with pytest.raises(ValueError,match="missing"):validate_synthesis(omitted,payload)
    payload["allowed_assessment_targets"]=payload["report_targets"]
    with pytest.raises(ValueError,match="unknown"):validate_synthesis(report,payload)
