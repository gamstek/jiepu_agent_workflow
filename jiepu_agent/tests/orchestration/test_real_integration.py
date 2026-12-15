"""Actual calculations/RDKit/web; only remote model responses use test transport."""
import csv
import json
import threading
import time
from pathlib import Path

import httpx
import pytest

pytest.importorskip("rdkit")
pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from macfin.orchestration.spectrum.calculations import (
    FactCardBuilder, ToolRunner, composition_check, formula_counts, validate_structure,
)
from macfin.orchestration.spectrum.input_parser import parse_spectrum
from macfin.orchestration.llm.model_client import ModelSettings
from macfin.orchestration.core.service import WorkflowService
from macfin.orchestration.core.state import WorkflowState
from macfin.orchestration.core.workflow import WorkflowInterrupted
from macfin.web.workflow_app import create_workflow_app

PROJECT = Path(__file__).resolve().parents[2]
PROMPTS = PROJECT.parent / "outputs" / "otcml_single_test"
# The original transport below indexes the full, untabulated request directly.
SETTINGS = ModelSettings("https://test.invalid/v1", "test-only-secret", "test-model", s3_context_mode="legacy")
SMILES = "Oc1ccc(cc1)C1=COc2cc(O)ccc2C1=O"


def spectrum(name="ZGC0119-204060"):
    source = PROMPTS / f"{name}_prompt.txt"
    if source.exists() or name not in {"ZGC0119-204060", "ZGC0001-204060"}:
        return parse_spectrum(source.read_text(encoding="utf-8"), spectrum_id="test")
    # Generated prompt files are optional. Reproduce the batch input from the original spectrum.
    with (PROJECT.parent / "list_OTCML_positive_filtered_with_id.csv").open(encoding="utf-8-sig", newline="") as stream:
        row = next((record for record in csv.DictReader(stream) if record["ID"] == name), None)
    if row is None:
        raise FileNotFoundError(source)
    peaks = sorted((float(row[f"mz{i}"]), float(row[f"Intensity{i}"])) for i in range(1, 101)
                   if row[f"mz{i}"] and row[f"Intensity{i}"])
    maximum = max(y for x, y in peaks)
    text = f">compound {name}\n>parentmass {row['PrecursorMass']}\n>ionization [M+H]+\n>ms2peaks\n"
    text += "\n".join(f"{x:.4f} {y / maximum:.6f}" for x, y in peaks)
    return parse_spectrum(text, spectrum_id="test")


class ModelTransport:
    def __init__(self, *, bad_json=0, status=200, invalid_smiles=False, block=None,
                 bad_mod_proposals=0, omit_peak_assignments=False, wrong_core=False):
        self.calls = []
        self.bad_json, self.status, self.invalid_smiles = bad_json, status, invalid_smiles
        self.block = block
        self.bad_mod_proposals=bad_mod_proposals
        self.omit_peak_assignments=omit_peak_assignments
        self.wrong_core=wrong_core

    def __call__(self, request):
        body = json.loads(request.content)
        assert "tools" not in body
        assert request.url.path == "/v1/chat/completions"
        self.calls.append(body)
        if self.block:
            self.block[0].set()
            assert self.block[1].wait(10)
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"message": "test service error"}})
        if self.bad_json:
            self.bad_json -= 1
            content = "{bad JSON"
        else:
            payload = json.loads(body["messages"][1]["content"])
            assert payload["spectrum_metadata"]["declared_adduct"] == "[M+H]+"
            assert payload["observed_isotopes"]["status"] == "missing_input"
            schema = json.loads(body["messages"][0]["content"].split("JSON Schema:\n", 1)[1])
            fid = next(f["candidate_id"] for f in payload["formula_candidates"] if formula_counts(f["formula"]) == formula_counts("C15H10O4"))
            evidence = payload["formula_candidates"][0]["evidence_refs"]
            match schema["title"]:
                case "FormulaChoice":
                    answer = {"active_formula_ids": [fid]}
                case "ScaffoldChoice":
                    assignments=[]
                    for peak in payload["peaks"]:
                        if float(peak["relative_intensity_pct"]) <= 3: continue
                        if abs(float(peak["mz"]) - float(payload["spectrum_metadata"]["precursor_mz"])) <= 0.005:
                            continue  # The precursor has no fragment assignment.
                        fragment=next(f for f in payload["fragment_formula_candidates"]
                            if f["formula_candidate_id"]==fid and f["peak_id"]==peak["peak_id"])
                        assignments.append(dict(peak_id=peak["peak_id"],fragment_candidate_id=fragment["candidate_id"],
                            channel="synthetic test annotation, not a chemical conclusion",rule_refs=[payload["rules"][0]["evidence_id"]]))
                    answer = {"candidates": [{"candidate_id": "sc1", "formula_candidate_id": fid,
                        "family_id": "flavonoid", "subtype": "isoflavone", "evidence_refs": evidence,"peak_assignments":assignments}]}
                    if self.omit_peak_assignments:answer["candidates"][0]["peak_assignments"]=[]
                case "ModificationChoice":
                    answer = {"candidates": [{"candidate_id": "mod1", "scaffold_candidate_id": "sc1",
                        "core_formula": "C15H10O2", "modifications": [{"name": "hydroxy", "count": 2,
                            "element_deltas": [{"element": "O", "count": 1}], "position_candidates": ["7,4'"]}],
                        "evidence_refs": evidence}]}
                    if self.bad_mod_proposals:
                        self.bad_mod_proposals-=1
                        answer["candidates"][0].update(core_formula="C15H10O4",modifications=[])
                    elif "previous_attempt" in payload:
                        feedback=payload["previous_attempt"]
                        assert feedback["program_outputs"] or feedback.get("reference_issues")
                case "StructureChoice":
                    answer = {"candidates": [{"candidate_id": "str1", "modification_candidate_id": "mod1",
                        "smiles": "CC" if self.invalid_smiles else SMILES}]}
                    if self.wrong_core:
                        answer["candidates"][0]["smiles"]="O=c1cc(-c2ccc(O)cc2)oc2ccc(O)cc12"
                case "ReportSynthesis":
                    ref=payload["input_evidence_id"]
                    answer=dict(headline="Synthetic S6 synthesis; not a chemical conclusion",headline_evidence_refs=[ref],
                        sections=[dict(topic=t,statements=[dict(text="Synthetic evidence interpretation only",evidence_refs=[ref])])
                            for t in ("分子式","母核","取代基与位置","碎片与路径","结构与风险")],
                        candidate_assessments=[dict(**t,confidence_level="weak",model_self_rating_pct=40,
                            supports=[dict(text="Synthetic fixture support",evidence_refs=[ref])],
                            uncertainty="Synthetic candidates are not experimentally confirmed") for t in payload["report_targets"]])
                case other:
                    raise AssertionError(other)
            content = json.dumps(answer)
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}],
                                        "usage": {"total_tokens": 100}})


def service(tmp_path, model, *, settings=SETTINGS, **kwargs):
    kwargs.setdefault("memory_mode","disabled")  # tests must not read developer experience cards
    return WorkflowService(settings, output_dir=tmp_path, transport=httpx.MockTransport(model), **kwargs)


@pytest.mark.parametrize("name,count,formula", [("ZGC0119-204060", 95, "C15H10O4"), ("ZGC0001-204060", 96, "C22H18O11")])
def test_real_fact_card_two_saved_inputs(name, count, formula):
    source = spectrum(name)
    runner = ToolRunner()
    initial = WorkflowState.from_spectrum(run_id="facts", spectrum=source).validated_update(current_attempt_id="facts:S1:1")
    card = FactCardBuilder(runner)(initial).fact_card
    assert len(card.spectrum.peaks) == count
    assert any(formula_counts(f.formula) == formula_counts(formula) for f in card.formula_candidates)
    assert card.fragment_formula_candidates and card.neutral_losses
    assert any(n.match_status == "no_match" for n in card.neutral_losses)
    assert len(card.coverage.computed_peak_ids) >= 20
    assert len(card.coverage.not_computed_peak_ids) == count - len(card.coverage.computed_peak_ids)
    assert card.isotope_observed.status == "missing_input"
    assert card.isotope_predicted
    assert all(r["status"] == "success" for r in runner.records)


def test_cache_is_run_local_and_has_provenance():
    runner = ToolRunner()
    first, ev1 = runner.call("calc_exact_mass", formula="C15H10O4")
    second, ev2 = runner.call("calc_exact_mass", formula="C15H10O4")
    assert first == second and ev1.evidence_id != ev2.evidence_id
    assert runner.records[-1]["cache_hit"]
    assert runner.records[-1]["source_call_id"] == ev1.evidence_id
    other = ToolRunner()
    other.call("calc_exact_mass", formula="C15H10O4")
    assert not other.records[-1]["cache_hit"]


def test_actual_composition_and_rdkit_not_model_verdict():
    assert composition_check("C15H10O2", [{"count": 2, "element_deltas": [{"element": "O", "count": 1}]}], "C15H10O4")["matches"]
    assert not validate_structure("CC", "C15H10O4")["formula_match"]
    assert validate_structure(SMILES, "C15H10O4")["formula_match"]
    assert not validate_structure("invalid smiles", "C15H10O4")["smiles_valid"]
    result = validate_structure("N[C@@H](C)C(=O)O", "C3H7NO2")
    assert result["stereo_removed"] and "@" not in result["smiles"]


def test_real_nodes_all_stages_and_artifacts(tmp_path):
    remote = ModelTransport()
    run = service(tmp_path, remote)
    report = run.run(spectrum(), run_id="integration")
    state = run.latest
    assert state.run_status == "finished"
    assert [a.stage_id.value for a in state.attempt_history] == ["S1", "S2", "R", "S3", "S4", "S5", "S6"]
    assert state.validation_report.decision == "candidate_set"
    assert len(remote.calls) == 5
    packets=[json.loads(c["messages"][1]["content"]) for c in remote.calls]
    shared=json.loads((tmp_path/"fact_card_summary.json").read_bytes())
    original_by_formula={r["formula_candidate_id"]:r for r in shared["fragment_summary"]["by_formula"]}
    s2=packets[0]
    eligible=set(s2["eligible_formula_ids"])
    for packet in packets[:-1]:
        view=packet["fact_card"]
        assert view["fact_card_id"]==shared["fact_card_id"] and view["input_hash"]==shared["input_hash"]
        assert view["fragment_summary"]["details_ref"]==shared["fragment_summary"]["details_ref"]
        rows=view["fragment_summary"]["by_formula"]
        assert len(rows)==(len(eligible) if packet is s2 else len(original_by_formula))
        assert all(row==original_by_formula[row["formula_candidate_id"]] for row in rows)
        if view.get("view_kind")=="stage_input_projection":
            assert view["peaks_ref"]=="peaks" and packet["peaks"]==shared["peaks"]
        else:
            assert view["peaks"]==shared["peaks"]
    view=packets[-1]["fact_card"]
    assert view["view_kind"]=="report_only_projection" and view["fact_card_id"]==shared["fact_card_id"]
    assert len(shared["peaks"])==len(state.spectrum.peaks)
    assert {p["peak_id"] for p in shared["peaks"]}=={p.peak_id for p in state.spectrum.peaks}
    assert len(shared["formula_candidates"])==len(state.facts_result.fact_card.formula_candidates)
    assert eligible=={r["candidate_id"] for r in s2["formula_program_checks"]["candidates"] if r["eligible"]}
    assert {r["candidate_id"] for r in s2["fact_card"]["formula_candidates"]}==eligible
    assert packets[3]["modifications"][0]["peak_assignments"]  # S5 receives S4 reasoning evidence.
    assert json.loads((tmp_path/"fact_card_evidence.json").read_text(encoding="utf-8"))==state.facts_result.fact_card.model_dump(mode="json")
    assert any(c["tool"] == "validate_structure" for c in run.runner.records)
    assert not state.policy.memory_read and not state.policy.memory_write
    assert "未确证" in report and "<batch_result>" in report
    for name in ("workflow.json", "tool_calls.json", "model_calls.json", "report.md"):
        data = (tmp_path / name).read_text(encoding="utf-8")
        assert SETTINGS.api_key not in data
        assert "Authorization" not in data
    restored = WorkflowState.model_validate_json(json.dumps(json.loads((tmp_path / "workflow.json").read_text(encoding="utf-8"))["state"]))
    assert restored == state


def test_invalid_model_json_uses_shared_retry_budget(tmp_path):
    remote = ModelTransport(bad_json=3)
    run = service(tmp_path, remote)
    run.run(spectrum(), run_id="bad-json")
    assert len(remote.calls) == 3
    assert [a.stage_id.value for a in run.latest.attempt_history] == ["S1", "S2", "S2", "S2", "S6"]
    assert run.latest.validation_report.decision == "abstain"


@pytest.mark.parametrize("status,count", [(401, 1), (429, 3), (503, 3)])
def test_http_errors_have_bounded_retries(tmp_path, status, count):
    remote = ModelTransport(status=status)
    run = service(tmp_path, remote)
    report = run.run(spectrum(), run_id="http-error")
    assert len(remote.calls) == count
    assert run.latest.validation_report.decision == "abstain"
    assert [r["http_status"] for r in run.client.records if "http_status" in r]==[status]*count
    assert len([a for a in run.latest.attempt_history if a.stage_id=="S2"])==count
    assert "暂无法给出完整结构" in report


def assert_program_assembly_fallback(state):
    from macfin.orchestration.core.routing import usable_structure

    assert state.validation_report.decision=="candidate_set"
    picked=set(state.validation_report.selected_structure_ids)
    assert picked
    selected=[c for c in state.structure_candidates.candidates if c.candidate_id in picked]
    assert {c.candidate_id for c in selected}==picked
    assert all(c.generation_source=="program-registered-substituents" and usable_structure(c) for c in selected)
    assert all(c.stereo_ambiguity for c in selected)


def test_formula_wrong_smiles_never_selected(tmp_path):
    run=service(tmp_path,ModelTransport(invalid_smiles=True))
    run.run(spectrum(),run_id="invalid-smiles")
    attempts=[a for a in run.latest.attempt_history if a.stage_id=="S5"]
    assert len(attempts)==3
    invalid=attempts[0].result.candidates[0]
    assert invalid.formula_match=="fail" and invalid.candidate_id not in run.latest.validation_report.selected_structure_ids
    validations=[r for r in run.runner.records if r["tool"]=="validate_structure"]
    assert sum(r["arguments"]["smiles"]=="CC" for r in validations)==1
    assert_program_assembly_fallback(run.latest)


def test_parser_mgf_adduct_required_and_no_silent_inference():
    text = "BEGIN IONS\nPEPMASS=255.0649\nCHARGE=1+\n125.0231 20\nEND IONS"
    with pytest.raises(ValueError, match="ionization"):
        parse_spectrum(text, spectrum_id="mgf")
    source = parse_spectrum(text.replace("CHARGE=1+", "IONIZATION=[M+H]+"), spectrum_id="mgf")
    assert str(source.precursor_mz) == "255.0649" and len(source.peaks) == 1


def test_parser_multiple_spectra_rejected():
    text = ">parentmass 255.0649\n>ionization [M+H]+\n>ms2peaks\n125.0231 20\n>ms2peaks\n1 2"
    with pytest.raises(ValueError):
        parse_spectrum(text, spectrum_id="bad")


def make_web(tmp_path, remote, cancelled=None):
    def factory(**kwargs):
        return WorkflowService(SETTINGS, transport=httpx.MockTransport(remote), **kwargs)
    return create_workflow_app(result_dir=tmp_path / "runs", history_dir=tmp_path / "history", service_factory=factory)


def wait_finished(client, sid):
    session=client.app.state.workflow_manager.get(sid)
    deadline=time.monotonic()+120
    # The working snapshots can be large. Fetch the full public response once
    # the worker has published its final state.
    while time.monotonic()<deadline:
        if not session.running:
            response=client.get(f"/api/session/{sid}")
            assert response.status_code==200
            snapshot=response.json()
            assert not snapshot["chat_running"]
            return snapshot
        time.sleep(.1)
    raise AssertionError("workflow worker did not finish")


def test_frontend_api_run_export_and_history(tmp_path):
    remote = ModelTransport()
    with TestClient(make_web(tmp_path, remote)) as client:
        catalog=client.get("/api/workflow/catalog").json()
        assert {"enumerate_formulas","formula_review_seeds","assemble_structure","validate_structure"} <= {
            item["tool"] for item in catalog["tools"]}
        assert catalog["skills"]
        memory_tool=next(r for r in catalog["tools"] if r["tool"]=="retrieve_experience")
        assert memory_tool["stages"]==["S2","S3","S4","S5"]
        assert client.get("/").status_code == 200
        assert client.get("/static/app.js").status_code == 200
        assert client.get("/api/bootstrap").json()["engine"] == "workflow"
        sid = client.post("/api/session").json()["session_id"]
        assert not remote.calls  # create never does a hidden greeting model call
        assert client.post(f"/api/session/{sid}/chat", json={"message": "hello"}).status_code == 400
        assert client.post(f"/api/session/{sid}/chat", json={"message": spectrum().raw_text}).status_code == 200
        final = wait_finished(client, sid)
        assert not any(e["type"] == "chat_error" for e in final["events"])
        assert final["workflow"]["state"]["validation_report"]["decision"] == "candidate_set"
        stages = [e["payload"]["step"] for e in final["events"] if e["type"] == "step_started"]
        assert stages == [1, 2, 3, 4, 5, 6, 7]
        assert final["runtime_status"]["main_agent"]["current_step"] == 7
        assert client.get(f"/api/session/{sid}/workflow").json()["state"]["run_status"] == "finished"
        files = client.get(f"/api/session/{sid}/agents/main_agent/workspace-files").json()["files"]
        assert set(files) == {"workflow.json", "tool_calls.json", "model_calls.json", "report.md","audit_report.md","evidence_index.json",
                              "graph.mmd","checkpoints.json","run.json","control_events.json",
                              "prediction_record.json","prediction_record.csv","prediction_export.json"}
        index=client.get(f"/api/session/{sid}/agents/main_agent/workspace-file-content",params={"path":"evidence_index.json"})
        assert index.status_code==200
        assert json.loads(index.json()["content"])==final["workflow"]["evidence_index"]
        assert client.get(f"/api/session/{sid}/agents/main_agent/workspace-file-content", params={"path": "../config/default.py"}).status_code == 400
        assert client.delete(f"/api/session/{sid}").status_code == 200
        restored = client.post(f"/api/history/{sid}/load").json()
        assert restored["workflow"] == final["workflow"]
    with TestClient(make_web(tmp_path, remote)) as client:
        assert client.get("/api/history").json()["sessions"][0]["session_id"] == sid
        assert client.post(f"/api/history/{sid}/load").json()["workflow"] == final["workflow"]


def test_abort_during_http_stops_next_node(tmp_path):
    entered, release = threading.Event(), threading.Event()
    remote = ModelTransport(block=(entered, release))
    with TestClient(make_web(tmp_path, remote)) as client:
        sid = client.post("/api/session").json()["session_id"]
        client.post(f"/api/session/{sid}/chat", json={"message": spectrum().raw_text})
        try:
            assert entered.wait(10)
            assert client.post(f"/api/session/{sid}/chat", json={"message": spectrum().raw_text}).status_code == 409
            assert client.post(f"/api/session/{sid}/chat/abort").status_code == 200
        finally:
            release.set()
        final = wait_finished(client, sid)
        assert len(remote.calls) == 1
        assert any(e["payload"].get("interrupted") for e in final["events"])
        assert final["workflow"]["state"]["facts_result"]
        assert final["workflow"]["state"]["run_status"] == "interrupted"


def test_tool_cancellation_raises_without_execution():
    runner = ToolRunner(cancelled=lambda: True)
    with pytest.raises(WorkflowInterrupted):
        runner.call("calc_exact_mass", formula="C15H10O4")
    assert not runner.records


def test_bad_modification_is_repaired_without_excluding_family(tmp_path):
    run=service(tmp_path,ModelTransport(bad_mod_proposals=1))
    run.run(spectrum(),run_id="repair-plan")
    state=run.latest
    assert state.validation_report.decision=="candidate_set"
    assert state.backtrack_count==0 and not state.excluded_family_ids
    attempts=[a for a in state.attempt_history if a.stage_id=="S4"]
    assert [a.outcome for a in attempts]==["failed","partial"]
    assert attempts[0].result.candidates[0].consistency_checks[0].failure_scope=="proposal"
    assert attempts[0].added_evidence[0].evidence_id in {e.evidence_id for e in state.evidence_registry}


def test_missing_peak_explanations_remain_unknown_and_prevent_assembly(tmp_path):
    run=service(tmp_path,ModelTransport(omit_peak_assignments=True))
    report=run.run(spectrum(),run_id="unexplained")
    assert run.latest.validation_report.decision=="abstain"
    assert not any(a.stage_id=="S5" for a in run.latest.attempt_history)
    audit=run.latest.modification_assessment.candidates[0].peak_audit
    assert len(audit.rows)==95 and audit.unexplained_strong_peak_ids
    state=run.latest
    assert any(r["stage"]=="S4" and r["tool"]=="formula_review_seeds" and r["status"]=="success"
               for r in run.runner.records)
    assert state.attempt_history[-2].result is not None
    audit_text=(tmp_path/"audit_report.md").read_text(encoding="utf-8")
    assert "逐峰归属审计" in audit_text
    assert any(peak in audit_text for peak in audit.unexplained_strong_peak_ids)
    assert "暂未得到可交付结构" in report


def test_same_formula_wrong_core_never_selected(tmp_path):
    run=service(tmp_path,ModelTransport(wrong_core=True))
    run.run(spectrum(),run_id="wrong-core")
    assert_program_assembly_fallback(run.latest)
    attempts=[a for a in run.latest.attempt_history if a.stage_id=="S5"]
    assert len(attempts)==3
    assert attempts[0].result.candidates[0].formula_match=="pass"
    assert attempts[0].result.candidates[0].checks[0].status=="fail"
    assert attempts[0].result.candidates[0].candidate_id not in run.latest.validation_report.selected_structure_ids


def test_stage_payloads_are_scoped_and_checks_are_exported(tmp_path):
    remote=ModelTransport();run=service(tmp_path,remote)
    report=run.run(spectrum(),run_id="scoped")
    payloads=[json.loads(call["messages"][1]["content"]) for call in remote.calls]
    assert "formula_program_checks" in payloads[0]
    assert "fragment_formula_candidates" not in payloads[0]
    assert "scaffold_screen" in payloads[1] and "fragment_relationships" in payloads[1]
    assert "peaks" not in payloads[3] and "fragment_relationships" not in payloads[3]
    assert len(run.latest.formula_assessment.checks)>0
    assert run.latest.scaffold_assessment.candidates[0].applicability_checks
    assert run.latest.scaffold_assessment.candidates[0].tool_verdict!="not_run"
    audit=(tmp_path/"audit_report.md").read_text(encoding="utf-8")
    assert all(section in audit for section in ("分子式程序检查","连续丢失与分支路径","逐峰归属审计"))
    assert "候选结构报告" in report
