import json
from copy import deepcopy
from dataclasses import replace

import httpx
import pytest

from macfin.orchestration.scaffold.legacy_scaffold_table import unpack_legacy_context, recorded_request_payload
from macfin.orchestration.llm.model_client import JsonModelClient, ModelInputBudgetExceeded, ModelSettings
from macfin.orchestration.llm.protocol import STAGE_INSTRUCTIONS
from macfin.orchestration.core.real_nodes import ScaffoldChoice
from macfin.orchestration.core.schemas import Stage
from macfin.orchestration.core.service import WorkflowService
from macfin.orchestration.core.workflow import RetryableNodeError
from macfin.web.workflow_visualization import call_statistics
from test_real_integration import SETTINGS
from test_template_fallback import NitrogenModel, nitrogen_spectrum


def scaffold_record(service):
    return next(r for r in service.client.records if r["stage"] == "S3")


@pytest.fixture(scope="module")
def legacy_run(tmp_path_factory):
    settings = replace(SETTINGS, s3_context_mode="legacy")
    with_transport = WorkflowService(settings, output_dir=tmp_path_factory.mktemp("legacy"),
        transport=httpx.MockTransport(NitrogenModel()), memory_mode="disabled")
    with_transport.run(nitrogen_spectrum(), run_id="legacy-test")
    return with_transport


def legacy_payload(legacy_run):
    return json.loads(scaffold_record(legacy_run)["request"]["messages"][1]["content"])


CURRENT = ModelSettings("https://test.invalid", "test", "test-model")


def full_review_reply(remote, request):
    body = json.loads(request.content)
    system, user = body["messages"]
    if json.loads(system["content"].split("JSON Schema:\n", 1)[1])["title"] == "ScaffoldChoice":
        user["content"] = json.dumps(unpack_legacy_context(json.loads(user["content"])))
        request = httpx.Request(request.method, request.url, json=body)
    return remote(request)


def test_default_review_reaches_same_audited_candidate_and_preserves_evidence(tmp_path, legacy_run):
    remote = NitrogenModel()
    current = WorkflowService(CURRENT, output_dir=tmp_path,
        transport=httpx.MockTransport(lambda req: full_review_reply(remote, req)), memory_mode="disabled")
    current.run(nitrogen_spectrum(), run_id="review-test")
    record = scaffold_record(current)
    assert CURRENT.s3_context_mode == "evidence_first" and CURRENT.s3_kg_rule_execution
    assert record["scaffold_evidence_preflight"]["route"] == "legacy_table"
    assert record["input_budget"]["estimated_input_tokens"] <= CURRENT.s3_max_input_tokens
    payload = recorded_request_payload(record)
    assert payload["scaffold_required_records"]
    assert set(payload["allowed_evidence_ids"]) == set(record["scaffold_input_scope"]["evidence_ids"])
    assert {r["evidence_id"] for r in payload["rules"]} == set(record["scaffold_input_scope"]["rule_ids"])
    assert current.latest.validation_report.selected_structure_ids == legacy_run.latest.validation_report.selected_structure_ids == ("str-N",)
    actual = current.latest.scaffold_assessment.peak_audits[0]
    expected = legacy_run.latest.scaffold_assessment.peak_audits[0]
    assert actual.unexplained_strong_peak_ids == expected.unexplained_strong_peak_ids == ()


def test_modes_and_defaults_from_config(tmp_path, monkeypatch):
    config = tmp_path / "config.py"
    config.write_text("base_url='https://test.invalid'\napi_key='test'\nmodel='test-model'\n")
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **kw: None)
    for name in ("CONTEXT_MODE", "KG_RULE_EXECUTION", "MAX_INPUT_TOKENS", "TOTAL_INPUT_TOKENS"):
        monkeypatch.delenv("WORKFLOW_S3_" + name, raising=False)
    cfg = ModelSettings.from_config(config)
    assert cfg.s3_context_mode == "evidence_first" and cfg.s3_kg_rule_execution
    assert cfg.s3_max_input_tokens == cfg.s3_total_input_tokens == 120000
    for mode in ("compact", "retrieve"):
        monkeypatch.setenv("WORKFLOW_S3_CONTEXT_MODE", mode)
        with pytest.raises(ValueError, match="evidence_first"):
            ModelSettings.from_config(config)
    monkeypatch.setenv("WORKFLOW_S3_CONTEXT_MODE", "evidence_first")
    monkeypatch.setenv("WORKFLOW_S3_MAX_INPUT_TOKENS", "4567")
    monkeypatch.setenv("WORKFLOW_S3_KG_RULE_EXECUTION", "false")
    cfg = ModelSettings.from_config(config)
    assert cfg.s3_max_input_tokens == 4567 and not cfg.s3_kg_rule_execution


def test_cumulative_budget_restores_usage_and_reuses_response_without_transport(legacy_run):
    sent = []

    def transport(request):
        sent.append(request)
        return httpx.Response(200, json=dict(choices=[dict(message=dict(content='{"candidates":[]}'))],
                                              usage={"prompt_tokens":CURRENT.s3_total_input_tokens - 500}))

    settings = CURRENT
    payload = legacy_payload(legacy_run)
    first = JsonModelClient(settings, transport=httpx.MockTransport(transport))
    resumed = JsonModelClient(settings, transport=httpx.MockTransport(transport))
    try:
        first.attempt_id = "scaffold:S3:1"
        first.request(Stage.SCAFFOLD, STAGE_INSTRUCTIONS[Stage.SCAFFOLD], payload, ScaffoldChoice)
        resumed.restore(deepcopy(first.records))
        resumed.attempt_id = first.attempt_id
        resumed.request(Stage.SCAFFOLD, STAGE_INSTRUCTIONS[Stage.SCAFFOLD], payload, ScaffoldChoice)
        assert resumed.records[0]["replay_count"] == 1
        resumed.attempt_id = "scaffold:S3:2"
        with pytest.raises(ModelInputBudgetExceeded):
            resumed.request(Stage.SCAFFOLD, STAGE_INSTRUCTIONS[Stage.SCAFFOLD], payload, ScaffoldChoice)
        assert len(sent) == 1
        assert resumed.records[-1]["input_budget"]["remaining_before"] == 500
        assert "request" not in resumed.records[-1]
        counts, _ = call_statistics(dict(model_calls=resumed.records))
        assert counts["S3"]["model_requests"] == 1
    finally:
        first.close()
        resumed.close()


def test_timeout_counts_towards_budget_and_blocks_retry_before_transport(legacy_run):
    sent = []

    def transport(request):
        sent.append(request)
        raise httpx.ReadTimeout("mock timeout", request=request)

    client = JsonModelClient(CURRENT, transport=httpx.MockTransport(transport))
    payload = legacy_payload(legacy_run)
    try:
        client.attempt_id = "timeout:S3:1"
        with pytest.raises(RetryableNodeError):
            client.request(Stage.SCAFFOLD, STAGE_INSTRUCTIONS[Stage.SCAFFOLD], payload, ScaffoldChoice)
        client.attempt_id = "timeout:S3:2"
        with pytest.raises(ModelInputBudgetExceeded):
            client.request(Stage.SCAFFOLD, STAGE_INSTRUCTIONS[Stage.SCAFFOLD], payload, ScaffoldChoice)
        assert len(sent) == 1
        assert client.records[-1]["input_budget"]["remaining_before"] == CURRENT.s3_total_input_tokens - client.records[0]["input_budget"]["estimated_input_tokens"]
    finally:
        client.close()


def test_budget_stop_keeps_audited_candidate_and_routes_to_modification(tmp_path):
    remote = NitrogenModel()

    def transport(request):
        reply = full_review_reply(remote, request)
        title = json.loads(json.loads(request.content)["messages"][0]["content"].split("JSON Schema:\n",1)[1])["title"]
        if title != "ScaffoldChoice":return reply
        data = reply.json()
        message = data["choices"][0]["message"]
        choice = json.loads(message["content"])
        choice["candidates"].append(dict(choice["candidates"][0], candidate_id="bad", evidence_refs=["unknown-ref"]))
        message["content"] = json.dumps(choice)
        data["usage"]["prompt_tokens"] = CURRENT.s3_total_input_tokens - 500
        return httpx.Response(200, json=data)

    settings = CURRENT
    service = WorkflowService(settings, output_dir=tmp_path, transport=httpx.MockTransport(transport), memory_mode="disabled")
    service.run(nitrogen_spectrum(), run_id="retained-after-budget-stop")
    assert len(remote.payloads["ScaffoldChoice"]) == 1
    state = service.latest
    assert [c.candidate_id for c in state.scaffold_assessment.candidates] == ["sc-N"]
    assert [a.target_id for a in state.scaffold_assessment.peak_audits] == ["sc-N"]
    assert any("scaffold_input_budget" in q.missing_evidence for q in state.scaffold_assessment.unresolved)
    assert state.validation_report.selected_structure_ids == ("str-N",)
