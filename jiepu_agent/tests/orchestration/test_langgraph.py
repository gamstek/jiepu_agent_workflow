"""Native LangGraph control, durable recovery and audit idempotency."""
from dataclasses import replace
import json
from pathlib import Path
import threading

import pytest

from macfin.orchestration.core.graph import _state_reader
from macfin.orchestration.core.recovery import checkpoint_saver,run_lease
from macfin.orchestration.core.schemas import SpectrumInput,Stage
from macfin.orchestration.core.simulation import mock_nodes
from macfin.orchestration.core.state import WorkflowState
from macfin.orchestration.core.workflow import Workflow,RetryableNodeError,WorkflowInterrupted


def initial():
    spectrum=SpectrumInput.from_peak_pairs(spectrum_id="control-test",pairs=(("31.0542","100"),),
        precursor_mz="31.0542",declared_adduct="[M+H]+")
    return WorkflowState.from_spectrum(run_id="native-graph-test",spectrum=spectrum)


def test_graph_reuses_only_identical_s1_content_without_mutating_checkpoint():
    raw = Workflow(mock_nodes()).run(initial()).model_dump(mode="json")
    restore = _state_reader()
    first = restore(raw)
    assert first.facts_result is first.attempt_history[0].result
    assert restore(raw).facts_result is first.facts_result
    assert _state_reader()(raw).facts_result is not first.facts_result
    assert first.model_dump(mode="json") == raw

    # A later supplement can share the input hash and attempt ID with S1.
    raw["facts_result"]["fact_card"]["formula_candidates"][0]["formula"] = "C3H8"
    updated = restore(raw)
    assert updated.facts_result.fact_card.formula_candidates[0].formula == "C3H8"
    assert updated.attempt_history[0].result.fact_card.formula_candidates[0].formula == "C2H6"
    assert updated == WorkflowState.model_validate(raw)


@pytest.mark.parametrize("target", ["published", "history", "downstream"])
def test_graph_revalidates_changed_content_after_s1_cache_hit(target):
    raw = Workflow(mock_nodes()).run(initial()).model_dump(mode="json")
    restore = _state_reader()
    restore(raw)
    if target == "downstream":
        raw["formula_assessment"]["active_formula_ids"] = ["unknown"]
        message = "active formula IDs"
    else:
        record = raw["facts_result"] if target == "published" else raw["attempt_history"][0]["result"]
        record["fact_card"]["formula_candidates"][0]["evidence_refs"] = ["unknown"]
        message = "unknown evidence ID"
    with pytest.raises(ValueError, match=message):
        restore(raw)


def test_graph_has_six_real_nodes_and_conditional_edges():
    engine=Workflow(mock_nodes())
    assert {s.value for s in Stage}<=set(engine.graph.nodes)
    mermaid=engine.mermaid()
    assert "S4" in mermaid and "S3" in mermaid and "__end__" in mermaid
    assert engine.graph.__class__.__name__=="CompiledStateGraph"


def test_native_single_step_executes_one_attempt_at_a_time():
    engine=Workflow(mock_nodes())
    state=engine.run(initial(),single_step=True)
    assert not state.attempt_history and engine.inspect(state.run_id)["next_nodes"]==["S1"]
    for count,stage in enumerate(Stage,1):
        state=engine.resume(state.run_id,single_step=True)
        assert len(state.attempt_history)==count and state.attempt_history[-1].stage_id==stage
    assert state.run_status=="finished" and not engine.inspect(state.run_id)["next_nodes"]
    assert len(engine.history(state.run_id))>=7
    assert engine.resume(state.run_id)==state


def test_sqlite_reopened_graph_does_not_repeat_completed_stage(tmp_path):
    with checkpoint_saver(tmp_path) as saver:
        engine=Workflow(mock_nodes(),checkpointer=saver)
        engine.run(initial(),single_step=True)
        engine.resume(initial().run_id,single_step=True)
    nodes=mock_nodes()
    def forbidden(_):raise AssertionError("completed S1 executed again")
    nodes[Stage.FACTS]=forbidden
    with checkpoint_saver(tmp_path) as saver:
        restored=Workflow(nodes,checkpointer=saver)
        assert restored.inspect(initial().run_id)["next_nodes"]==["S2"]
        final=restored.resume(initial().run_id)
    assert final.validation_report.decision=="candidate_set"
    assert sum(a.stage_id==Stage.FACTS for a in final.attempt_history)==1


def test_retry_is_a_langgraph_self_loop_and_one_step_spends_one_attempt():
    nodes=mock_nodes();original=nodes[Stage.FORMULA];calls=0
    def formula(state):
        nonlocal calls
        calls+=1
        if calls==1:raise RetryableNodeError("test transient")
        return original(state)
    nodes[Stage.FORMULA]=formula
    engine=Workflow(nodes)
    engine.run(initial(),single_step=True)
    engine.resume(initial().run_id,single_step=True)
    failed=engine.resume(initial().run_id,single_step=True)
    assert failed.attempt_history[-1].outcome=="failed"
    assert engine.inspect(initial().run_id)["next_nodes"]==["S2"]
    repaired=engine.resume(initial().run_id,single_step=True)
    assert calls==2 and repaired.attempt_history[-1].attempt_number==2
    assert engine.inspect(initial().run_id)["next_nodes"]==["R"]


def test_interrupted_node_resumes_from_durable_pre_node_state(tmp_path):
    nodes=mock_nodes()
    def stop(_):raise WorkflowInterrupted("controlled crash")
    nodes[Stage.FORMULA]=stop
    with checkpoint_saver(tmp_path) as saver:
        engine=Workflow(nodes,checkpointer=saver)
        with pytest.raises(WorkflowInterrupted):engine.run(initial())
    with checkpoint_saver(tmp_path) as saver:
        engine=Workflow(mock_nodes(),checkpointer=saver)
        final=engine.resume(initial().run_id)
    assert [a.stage_id for a in final.attempt_history]==list(Stage)


def test_existing_thread_cannot_be_overwritten_with_fresh_input():
    engine=Workflow(mock_nodes());engine.run(initial(),single_step=True)
    with pytest.raises(ValueError,match="checkpoint exists"):engine.run(initial())


def real_helpers():
    pytest.importorskip("rdkit");pytest.importorskip("fastapi")
    import httpx
    from test_real_integration import ModelTransport,SETTINGS,spectrum
    from macfin.orchestration.core.service import WorkflowService
    def service(path,remote,**kwargs):
        return WorkflowService(SETTINGS,output_dir=path,transport=httpx.MockTransport(remote),**kwargs)
    return service,ModelTransport,SETTINGS,spectrum,WorkflowService


def test_service_step_survives_new_objects_and_preserves_cache_audit(tmp_path):
    factory,ModelTransport,_,spectrum,Service=real_helpers()
    remote=ModelTransport()
    created=factory(tmp_path,remote)
    created.run(spectrum(),run_id="persistent-real-tools",single_step=True)
    assert not remote.calls and created.graph_info["next_nodes"]==["S1"]
    first=factory(tmp_path,remote);first.resume(single_step=True)
    assert first.latest.facts_result and not remote.calls
    assert Service.inspect_saved(tmp_path)["next_nodes"]==["S2"]
    resumed=factory(tmp_path,remote);resumed.resume()
    assert resumed.latest.validation_report.decision=="candidate_set" and len(remote.calls)==5
    assert sum(a.stage_id==Stage.FACTS for a in resumed.latest.attempt_history)==1
    assert (tmp_path/"checkpoints.sqlite").is_file()


def test_resume_reuses_received_model_response_after_cancel(tmp_path):
    factory,ModelTransport,_,spectrum,Service=real_helpers()
    cancelled=threading.Event();remote=ModelTransport()
    def interrupt_after_response(request):
        response=remote(request);cancelled.set();return response
    interrupted=factory(tmp_path,interrupt_after_response,cancelled=cancelled.is_set)
    with pytest.raises(WorkflowInterrupted):interrupted.run(spectrum(),run_id="cancelled-http")
    assert len(remote.calls)==1
    assert Service.inspect_saved(tmp_path)["next_nodes"]==["S2"]
    restored=factory(tmp_path,remote);restored.resume()
    assert restored.latest.validation_report.decision=="candidate_set"
    assert len(remote.calls)==5  # received S2 response reused; S6 now synthesizes
    assert restored.client.records[0]["replay_count"]==1
    assert any(r.get("replay_count") for r in restored.runner.records)
    assert restored.control_events[1]["operation"]=="interrupted"


def test_incompatible_resume_preserves_all_existing_artifacts(tmp_path):
    factory,ModelTransport,settings,spectrum,Service=real_helpers()
    factory(tmp_path,ModelTransport()).run(spectrum(),run_id="guarded",single_step=True)
    before={p.name:p.read_bytes() for p in tmp_path.glob("*.json")}
    import httpx
    changed=Service(replace(settings,model="different-model"),output_dir=tmp_path,transport=httpx.MockTransport(ModelTransport()))
    with pytest.raises(ValueError,match="已变化"):changed.resume()
    assert before=={p.name:p.read_bytes() for p in tmp_path.glob("*.json")}


def test_run_lease_prevents_second_writer_from_overwriting_logs(tmp_path):
    factory,ModelTransport,_,spectrum,_=real_helpers()
    (tmp_path/"workflow.json").write_text('{"sentinel":true}',encoding="utf-8")
    with run_lease(tmp_path):
        with pytest.raises(RuntimeError,match="已有执行进程"):
            factory(tmp_path,ModelTransport()).run(spectrum(),run_id="locked")
    assert json.loads((tmp_path/"workflow.json").read_text(encoding="utf-8"))=={"sentinel":True}


def test_checkpoint_does_not_contain_api_secret(tmp_path):
    factory,ModelTransport,settings,spectrum,_=real_helpers()
    factory(tmp_path,ModelTransport()).run(spectrum(),run_id="no-secrets")
    for path in tmp_path.iterdir():
        if path.is_file():assert settings.api_key.encode() not in path.read_bytes()


def test_studio_graph_builds_without_loading_credentials(monkeypatch):
    from macfin.orchestration.llm.model_client import ModelSettings
    from macfin.orchestration.core.studio import build_studio_graph
    def forbidden(*_):raise AssertionError("credentials loaded during inspection")
    monkeypatch.setattr(ModelSettings,"from_config",forbidden)
    graph=build_studio_graph({"configurable":{}})
    assert "prepare_input" in graph.nodes and {s.value for s in Stage}<=set(graph.nodes)


def test_studio_entry_runs_the_same_real_nodes(tmp_path,monkeypatch):
    factory,ModelTransport,settings,spectrum,Service=real_helpers()
    import macfin.orchestration.core.studio as studio
    remote=ModelTransport()
    monkeypatch.setattr(studio,"STUDIO_RESULT_ROOT",tmp_path)
    monkeypatch.setattr(studio.ModelSettings,"from_config",lambda *_:settings)
    monkeypatch.setattr(studio,"WorkflowService",lambda settings,output_dir:factory(output_dir,remote))
    graph=studio.build_studio_graph({"configurable":{"thread_id":"studio-test"}})
    result=graph.invoke({"spectrum_text":spectrum().raw_text})
    assert result["workflow"]["validation_report"]["decision"]=="candidate_set"
    assert result["workflow"]["model_profile"]==settings.model
    assert len(remote.calls)==5
    assert len(list(tmp_path.glob("*/report.md")))==1


def test_web_step_resume_and_history_restore(tmp_path):
    _,ModelTransport,_,spectrum,_=real_helpers()
    from test_real_integration import make_web,wait_finished
    from fastapi.testclient import TestClient
    remote=ModelTransport()
    with TestClient(make_web(tmp_path,remote)) as client:
        assert client.get("/").status_code==200
        assert "workflow-controls.js" in client.get("/workflow/console").text
        assert client.get("/workflow-assets/workflow-controls.js").status_code==200
        sid=client.post("/api/session").json()["session_id"]
        result=client.post(f"/api/session/{sid}/chat",json={"message":spectrum().raw_text,"execution_mode":"step"})
        assert result.status_code==200
        paused=wait_finished(client,sid)
        assert not remote.calls and paused["workflow"]["graph"]["next_nodes"]==["S1"]
        assert client.post(f"/api/session/{sid}/workflow/step").status_code==200
        stepped=wait_finished(client,sid)
        assert stepped["workflow"]["graph"]["next_nodes"]==["S2"] and not remote.calls
        stats=client.get(f"/api/session/{sid}/workflow/status").json()["visualization"]["stages"]
        assert next(s for s in stats if s["stage_id"]=="S1")["calls"]["program_tools"]>0
        assert next(s for s in stats if s["stage_id"]=="S2")["calls"]["model_requests"]==0
    with TestClient(make_web(tmp_path,remote)) as client:
        assert client.post(f"/api/history/{sid}/load").status_code==200
        assert client.get(f"/api/session/{sid}/workflow/status").json()["graph"]["next_nodes"]==["S2"]
        assert "S4" in client.get(f"/api/session/{sid}/workflow/graph").json()["mermaid"]
        assert client.post(f"/api/session/{sid}/workflow/resume").status_code==200
        final=wait_finished(client,sid)
        assert final["workflow"]["state"]["validation_report"]["decision"]=="candidate_set"
        assert len(remote.calls)==5
        stats=client.get(f"/api/session/{sid}/workflow/status").json()["visualization"]["stages"]
        assert sum(s["calls"]["model_requests"] for s in stats)==5
        assert all("llm_tools" not in s["calls"] for s in stats)
        assert client.post(f"/api/session/{sid}/workflow/resume").status_code==409
        assert len(client.get(f"/api/session/{sid}/workflow/checkpoints").json()["checkpoints"])>=7
