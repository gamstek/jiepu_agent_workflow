"""Read-only record round trips, attempt attribution and export endpoints."""
from copy import deepcopy
import json
import pytest

from macfin.orchestration.core.simulation import mock_nodes
from macfin.orchestration.core.workflow import Workflow
from macfin.web.workflow_records import normalize_record, export_record, record_review
from test_langgraph import initial


def bundle(scenario="normal"):
    state = Workflow(mock_nodes(scenario)).run(initial()).model_dump(mode="json")
    aid = next(a["attempt_id"] for a in state["attempt_history"] if a["stage_id"] == "S4")
    return dict(state=state, graph=dict(finished=True, next_nodes=[]),
                tool_calls=[dict(stage="S4", invocation=aid + ":1", tool="modification_plan_check",
                                 arguments=dict(core_formula="C2H6"), output=dict(matches=True), status="success")],
                model_calls=[dict(stage="S4", attempt_id=aid, status="returned", request=dict(messages=[
                    dict(role="user", content=json.dumps(dict(context_manifest=dict(injected_rules=[]),
                                                              rules=[dict(source="skills/test/rules/a.md", excerpt="test rule")]))) ]),
                    response=json.dumps(dict(analysis=[dict(uncertainty="test only")])) )])


@pytest.mark.parametrize("scenario", ["normal", "backtrack", "unknown"])
def test_export_import_round_trip_preserves_actual_attempts_and_original(scenario):
    source = bundle(scenario)
    before = deepcopy(source)
    document = export_record(source)
    review = record_review(document)
    assert source == before and not review["chat_running"]
    assert normalize_record(document) == source
    assert sum(len(s["attempts"]) for s in review["reviews"].values()) == len(source["state"]["attempt_history"])
    first = review["reviews"]["S4"]["attempts"][0]
    assert first["tools"][0]["output"] == dict(matches=True)
    assert first["models"][0]["response"] == source["model_calls"][0]["response"]
    if scenario == "backtrack":
        attempts = review["reviews"]["S4"]["attempts"]
        assert len(attempts) == 2 and not attempts[1]["tools"] and not attempts[1]["models"]


def test_legacy_bundle_and_session_import_without_logs_keeps_missing_data_unknown():
    source = bundle()
    source.pop("tool_calls"); source.pop("model_calls"); source.pop("graph")
    view = record_review(dict(engine="workflow", workflow=source))
    assert view["graph"]["finished"]
    assert view["visualization"]["stages"][0]["calls"]["program_tools"] is None
    assert "参考图" in view["record_info"]["topology_note"]


def test_unattributed_calls_are_not_assigned_to_arbitrary_attempts():
    source = bundle()
    source["model_calls"][0].pop("attempt_id")
    source["tool_calls"].append(dict(tool="legacy_without_stage"))
    view = record_review(source)
    group = next(a for a in view["reviews"]["S4"]["attempts"] if a["attempt_id"] == "unassigned")
    assert len(group["models"]) == 1
    assert not view["reviews"]["S4"]["attempts"][0]["models"]
    assert len(view["unassigned"]["tools"]) == 1


@pytest.mark.parametrize("document", [[], {}, {"state":{}}, {"format":"jiepu.workflow-record", "format_version":99}])
def test_invalid_imports_are_rejected(document):
    with pytest.raises(ValueError):
        record_review(document)


def test_different_run_logs_and_inconsistent_stage_are_rejected():
    source = bundle()
    source["model_calls"][0]["attempt_id"] = "another-run:S4:1"
    with pytest.raises(ValueError, match="其他运行"):
        record_review(source)
    source = bundle()
    source["model_calls"][0]["stage"] = "S3"
    with pytest.raises(ValueError, match="不一致"):
        record_review(source)


def test_inspection_export_and_review_endpoints_are_read_only(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from macfin.web.workflow_app import create_workflow_app
    monkeypatch.setenv("WORKFLOW_MEMORY_MODE", "disabled")
    def forbidden(**kwargs):
        raise AssertionError("record inspection cannot create a model service")
    app = create_workflow_app(result_dir=tmp_path / "runs", history_dir=tmp_path / "history", service_factory=forbidden)
    with TestClient(app) as client:
        sid = client.post("/api/session").json()["session_id"]
        assert client.get(f"/api/session/{sid}/workflow/export").status_code == 409
        assert client.get(f"/api/session/{sid}/workflow/review?stage=S4").status_code == 409
        source = bundle()
        session = app.state.workflow_manager.get(sid)
        session.workflow = deepcopy(source)
        response = client.get(f"/api/session/{sid}/workflow/export")
        assert response.status_code == 200 and "attachment" in response.headers["content-disposition"]
        exported = response.json()
        review = client.post("/api/workflow/records/inspect", json=exported)
        assert review.status_code == 200 and len(review.json()["reviews"]["S4"]["attempts"]) == 1
        stage = client.get(f"/api/session/{sid}/workflow/review?stage=S4")
        assert stage.status_code == 200 and stage.json()["review"]["attempts"][0]["tools"]
        assert client.post("/api/workflow/records/inspect", content=b'not json').status_code == 400
        assert client.post("/api/workflow/records/inspect", json={}).status_code == 400
        assert client.get(f"/api/session/{sid}/workflow/review?stage=bad").status_code == 422
        assert session.workflow == source and not session.running and len(app.state.workflow_manager.sessions) == 1
        assert not list(tmp_path.rglob("checkpoints.sqlite"))


def test_inflight_attempt_is_visible_without_fabricated_result():
    source = bundle()
    source["state"]["attempt_history"] = []
    view = record_review(source)
    attempt = view["reviews"]["S4"]["attempts"][0]
    assert attempt["result"] is None and attempt["outcome"] == "未完成或记录不全"
    assert attempt["tools"] and attempt["models"]
