"""Read-only visualization follows the real topology and actual execution history."""
import pytest

from macfin.orchestration.core.schemas import Stage
from macfin.orchestration.core.simulation import mock_nodes
from macfin.orchestration.core.workflow import Workflow, RetryableNodeError
from macfin.web.workflow_visualization import graph_presentation, execution_presentation, display_payload
from test_langgraph import initial
from macfin.web.workflow_visualization import call_statistics, stage_conclusions
import json
from copy import deepcopy


def test_presentation_matches_every_compiled_node_and_edge():
    compiled = Workflow({}).graph.get_graph().to_json()
    shown = graph_presentation()
    assert {n["id"] for n in shown["nodes"]} == {n["id"] for n in compiled["nodes"]}
    assert {(e["source"], e["target"]) for e in shown["edges"]} == {
        (e["source"], e["target"]) for e in compiled["edges"]}
    assert sum(e["kind"] == "retry" for e in shown["edges"]) == len(Stage)
    assert next(e for e in shown["edges"] if (e["source"], e["target"]) == ("S4", "S3"))["kind"] == "backtrack"


@pytest.mark.parametrize("scenario,expected,missing", [
    ("normal", ("S4", "S5"), ("S4", "S3")),
    ("backtrack", ("S4", "S3"), ("S4", "S6")),
    ("unknown", ("S4", "S6"), ("S4", "S5")),
])
def test_execution_edges_preserve_real_routes(scenario, expected, missing):
    final = Workflow(mock_nodes(scenario)).run(initial())
    snapshot = execution_presentation({"state": final.model_dump(mode="json"), "graph": {"finished": True}})
    edges = {(e["source"], e["target"]) for e in snapshot["traversed_edges"]}
    assert expected in edges and missing not in edges
    assert ("S6", "__end__") in edges
    assert "spectrum" not in snapshot and "result" not in snapshot["attempts"][0]
    if scenario == "unknown":
        assert next(s for s in snapshot["stages"] if s["stage_id"] == "S5")["status"] == "not_run"
        assert snapshot["decision"] == "abstain"


def test_pause_and_retry_do_not_claim_unexecuted_edges():
    nodes = mock_nodes()
    original = nodes[Stage.FACTS]
    def retry_once(state):
        if state.current_attempt_id.endswith(":1"):
            raise RetryableNodeError("test retry")
        return original(state)
    nodes[Stage.FACTS] = retry_once
    engine = Workflow(nodes)
    state = engine.run(initial(), single_step=True)
    assert not execution_presentation({"state": state.model_dump(mode="json")})["traversed_edges"]
    state = engine.resume(state.run_id)
    edges = execution_presentation({"state": state.model_dump(mode="json")})["traversed_edges"]
    assert {"source": "S1", "target": "S1"} in edges


def test_graph_page_and_fresh_session_do_not_execute_nodes(tmp_path):
    from fastapi.testclient import TestClient
    from macfin.web.workflow_app import create_workflow_app
    def forbidden(**kwargs):
        raise AssertionError("graph inspection must not create a model service")
    app = create_workflow_app(result_dir=tmp_path / "runs", history_dir=tmp_path / "history", service_factory=forbidden)
    with TestClient(app) as client:
        assert "workflow-graph.js" in client.get("/workflow/graph").text
        assert client.get("/api/workflow/graph").json()["orchestration"] == "langgraph"
        for asset in ("workflow-graph.js", "workflow-graph.css"):
            assert client.get("/workflow-assets/" + asset).status_code == 200
        sid = client.post("/api/session").json()["session_id"]
        snapshot = client.get(f"/api/session/{sid}/workflow/status").json()
        assert snapshot["visualization"]["run_id"] is None
        assert not snapshot["visualization"]["stages"] and not snapshot["chat_running"]
        assert client.get(f"/api/session/{sid}/workflow/graph").json()["mermaid"]
        assert client.get("/api/session/missing/workflow/status").status_code == 404


@pytest.mark.parametrize("scenario,expected", [("normal", "continue"), ("unknown", "report_exit")])
def test_partial_execution_and_admission_are_separate(scenario, expected):
    nodes = mock_nodes(scenario)
    for key, original in list(nodes.items()):
        def partial(state, original=original):
            result = original(state)
            return type(result).model_validate({**result.model_dump(), "status": "partial"})
        nodes[key] = partial
    state = Workflow(nodes).run(initial())
    snapshot = execution_presentation({"state": state.model_dump(mode="json"), "graph": {"finished": True}})
    stages = {s["stage_id"]: s for s in snapshot["stages"]}
    assert stages["S4"]["execution_status"] == "ended"
    assert stages["S4"]["result_status"] == "partial"
    assert stages["S4"]["disposition"] == expected
    assert stages["S6"]["disposition"] == "finished"
    if scenario == "unknown":
        assert stages["S5"]["execution_status"] == "not_run"
        assert "弃权" in stages["S6"]["disposition_label"]


def test_paused_after_route_does_not_need_next_node_to_start():
    engine = Workflow(mock_nodes())
    state = engine.run(initial(), single_step=True)
    state = engine.resume(state.run_id, single_step=True)
    snapshot = execution_presentation({"state": state.model_dump(mode="json"), "graph": {"next_nodes": ["S2"]}})
    stage = snapshot["stages"][0]
    assert stage["execution_status"] == "ended" and stage["next_node"] == "S2"
    assert stage["disposition"] == "continue"


def test_old_result_without_route_does_not_claim_admission():
    snapshot = execution_presentation({"state": {"stages": [dict(stage_id="S4", status="partial", attempts=1)]}})
    assert snapshot["stages"][0]["disposition"] == "unknown"


def test_chat_display_keeps_raw_audit_and_does_not_claim_admission():
    event = dict(stage_id="S4", kind="stage_finished", reason="partial")
    original = dict(content="S4 stage_finished: partial", workflow_event=event)
    shown = display_payload(original)
    assert "本次尝试已结束" in shown["content"] and "有限结果" in shown["content"]
    assert "满足继续" not in shown["content"]
    assert shown["workflow_event"] == event and shown["raw_content"] == original["content"]
    assert original["content"] == "S4 stage_finished: partial"
    assert display_payload(shown) == shown
    failed_route = display_payload(dict(content="raw", workflow_event=dict(
        stage_id="S6", kind="route", reason="S4: node failed or attempt budget exhausted")))
    assert failed_route["content"].startswith("S4") and "转入 S6" in failed_route["content"]


def test_chat_history_and_new_events_share_display_copy(tmp_path, monkeypatch):
    from macfin.web.workflow_app import WorkflowSessions
    monkeypatch.setenv("WORKFLOW_MEMORY_MODE", "disabled")
    manager = WorkflowSessions(config_path=tmp_path / "unused", result_dir=tmp_path / "runs", history_dir=tmp_path / "history")
    sid = manager.create()["session_id"]
    session = manager.get(sid)
    raw = dict(content="S4 stage_finished: partial", workflow_event=dict(stage_id="S4", kind="stage_finished", reason="partial"))
    # Old records receive the same display projection without mutating the loaded log.
    session.events.append(dict(type="tool_result", payload=raw))
    shown = manager.snapshot(session)["events"][-1]["payload"]
    assert "本次尝试已结束" in shown["content"] and raw["content"].endswith(": partial")
    manager.push(session, "tool_result", raw)
    assert session.events[-1]["payload"] == shown


def test_call_counts_separate_program_tools_model_requests_and_skill_injection():
    request = dict(messages=[dict(role="user", content=json.dumps(dict(context_manifest=dict(
        injected_rules=[dict(skill="msms-decode", path="skills/msms-decode/rules/a.md"),
                        dict(skill="msms-decode", path="skills/msms-decode/rules/b.md")]))))])
    bundle = dict(tool_calls=[
        dict(stage="S4", tool="modification_plan_check", status="success", replay_count=5),
        dict(stage="S4", tool="modification_plan_check", status="success", cache_hit=True),
        dict(stage="S4", tool="peak_assignment_audit", status="error"),
        dict(invocation="run:with:colons:S1:1:1", tool="enumerate_formulas", status="success"),
    ], model_calls=[
        dict(stage="S4", request=request, status="returned", replay_count=3,
             response=json.dumps(dict(requested_rule_topics=["basic_fragmentation", "position_limits", "position_limits"]))),
        dict(stage="S4", request=request, status="invalid_output", response="{bad json"),
    ])
    before = deepcopy(bundle)
    counts, info = call_statistics(bundle)
    row = counts["S4"]
    assert row["program_tools"] == 3 and "llm_tools" not in row
    assert row["cache_hits"] == row["tool_errors"] == 1 and row["tool_replays"] == 5
    assert row["model_requests"] == 2 and row["model_replays"] == 3
    assert row["llm_skill_requests"] == 1  # one response with two topics, not two Skill invocations
    assert row["auto_skill_injections"] == 2 and row["rule_file_injections"] == 4
    assert row["skill_names"] == {"msms-decode": 2}
    assert row["requested_topics"] == {"basic_fragmentation": 1, "position_limits": 1}
    assert counts["S1"]["program_tools"] == 1
    assert counts["R"]["program_tools"] == counts["S6"]["model_requests"] == 0
    assert not info["unassigned_tools"] and bundle == before


def test_missing_call_logs_and_manifests_are_not_fabricated_zeros():
    counts, info = call_statistics({})
    assert counts["S1"]["program_tools"] is None and counts["S4"]["llm_skill_requests"] is None
    assert counts["S1"]["tool_errors"] is None and not info["tool_log_available"]
    counts, info = call_statistics(dict(tool_calls=[dict(tool="unknown")], model_calls=[
        dict(attempt_id="old:S3:2", response='{"requested_rule_topics": []}')]))
    assert info["unassigned_tools"] == 1
    assert counts["S3"]["model_requests"] == 1 and counts["S3"]["auto_skill_injections"] is None


def test_snapshot_has_counts_for_all_seven_execution_nodes():
    state = Workflow(mock_nodes()).run(initial()).model_dump(mode="json")
    view = execution_presentation(dict(state=state, tool_calls=[], model_calls=[]))
    assert len(view["stages"]) == 7
    assert all(s["calls"]["program_tools"] == s["calls"]["llm_skill_requests"] == 0 for s in view["stages"])


def test_node_conclusions_resolve_retained_formulas_and_core_names():
    state = dict(facts_result=dict(fact_card=dict(formula_candidates=[
        dict(candidate_id="f1", formula="C15H10O4"), dict(candidate_id="f2", formula="C16H12O5") ])),
        formula_assessment=dict(active_formula_ids=["f2"]),
        scaffold_assessment=dict(candidates=[dict(subtype="isoflavone", family_id="flavonoid")]),
        modification_assessment=dict(candidates=[dict(modifications=[dict(name="methoxy", count=2)])]),
        retrieval_result=dict(search=dict(status="no_match", matches=[])),
        structure_candidates=dict(candidates=[dict(candidate_id="structure-1")]),
        validation_report=dict(decision="candidate_set", selected_structure_ids=["structure-1"]))
    summaries = stage_conclusions(state)
    assert summaries["S1"][0] == "事实卡已生成"
    assert summaries["S2"] == ["保留 1 个分子式候选", "C16H12O5"]
    assert summaries["S3"][1] == "异黄酮"
    assert summaries["S4"][1] == "2个甲氧基"
    assert summaries["R"] == ["谱库检索未命中"]
    assert summaries["S5"] == ["已生成 1 个结构候选"]
    assert summaries["S6"][0] == "报告保留 1 个结构候选"


def test_conclusions_do_not_revive_superseded_or_unexecuted_results():
    state = dict(scaffold_assessment=dict(candidates=[dict(subtype="flavone")]),
                 stages=[dict(stage_id="S3", status="not_run")],
                 validation_report=dict(decision="abstain", selected_structure_ids=[]))
    assert stage_conclusions(state)["S3"] == ["尚未执行"]
    assert stage_conclusions(state)["S6"] == ["已保留阶段发现", "证据不足，暂不交付结构"]
    assert stage_conclusions(dict(formula_assessment=dict(active_formula_ids=["missing"]))) ["S2"][1] == "分子式引用待核对"


def test_presentation_exposes_short_conclusions_and_retains_detail_counts():
    state = Workflow(mock_nodes()).run(initial()).model_dump(mode="json")
    snapshot = execution_presentation(dict(state=state, tool_calls=[], model_calls=[]))
    stages = {s["stage_id"]: s for s in snapshot["stages"]}
    assert stages["S1"]["conclusion"][0] == "事实卡已生成"
    assert stages["S2"]["conclusion"][1] == "C2H6"
    assert "calls" in stages["S4"]
