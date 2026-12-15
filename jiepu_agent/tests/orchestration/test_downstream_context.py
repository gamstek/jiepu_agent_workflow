"""Scoped context must preserve the evidence used by downstream requests."""
from copy import deepcopy
from dataclasses import replace
import json

import httpx
import pytest

from macfin.orchestration.llm import model_client
from macfin.orchestration.llm.downstream_context import scope_branch_fragments
from macfin.orchestration.scaffold.legacy_scaffold_table import recorded_request_payload
from macfin.orchestration.llm.model_client import JsonModelClient, ModelSettings
from macfin.orchestration.core.real_nodes import StructureChoice
from macfin.orchestration.core.recovery import fingerprint
from macfin.orchestration.core.schemas import Stage
from test_real_integration import SETTINGS
from test_scaffold_path_codec import tokenizer_file


def packet(stage):
    payload = dict(
        scaffolds=[dict(candidate_id=f"s{i}", formula_candidate_id=fid) for i, fid in enumerate(("h1-f1", "h2-f1"))],
        formula_candidates=[dict(candidate_id=fid) for fid in ("h1-f1", "h2-f1", "h2-f2")],
        rules=[dict(evidence_id="rule-6c5ff21", counterexample="见 h2-ff2 和 ff5。")],
        repair_task=dict(previous_attempts=[dict(fragment_candidate_id="h2-ff3")]),
        report_targets=["one", "two"], structure_assembly_plans=[{"id": "one"}, {"id": "two"}],
        peaks=[dict(peak_id=f"p{i}", mz=str(i), relative_intensity_pct="11") for i in range(100)],
    )
    rows = [["h1-f1", "h1-ff1"], ["h2-f1", "h2-ff1"], ["h2-f2", "h2-ff2"],
            ["h2-f2", "h2-ff3"], ["h2-f2", "ff5"], ["h2-f2", "h2-ff20"], ["h2-f2", "ff21"]]
    columns = ["formula_candidate_id", "candidate_id"]
    if stage == "S4":
        payload["fragment_formula_candidates"] = [dict(zip(columns, row)) for row in rows]
    else:
        payload["fact_card"] = dict(fragment_candidates=dict(columns=columns, rows=rows),
                                    fragment_summary={"total": len(rows)})
    return payload


@pytest.mark.parametrize("stage", ["S4", "S5"])
def test_union_of_targets_and_citations_preserves_input(stage):
    payload = packet(stage)
    original = deepcopy(payload)
    view = scope_branch_fragments(stage, payload)
    assert payload == original
    scope = view.pop("fragment_detail_scope")
    assert scope["omitted_by_formula"] == {"h2-f2": 2}
    assert (scope["sent_rows"], scope["original_rows"]) == (5, 7)
    if stage == "S4":
        original["fragment_formula_candidates"] = original["fragment_formula_candidates"][:5]
    else:
        del original["fact_card"]["fragment_candidates"]["rows"][5:]
    assert view == original


def test_unknown_branch_or_unrecognized_table_is_untouched():
    assert scope_branch_fragments("S6", packet("S5")) == packet("S5")
    for edit in ("duplicate", "columns", "unknown", "short", "unbound"):
        payload = packet("S5")
        table = payload["fact_card"]["fragment_candidates"]
        if edit == "duplicate":
            table["rows"].append(table["rows"][0])
        elif edit == "columns":
            table["columns"][0] = "candidate_id"
        elif edit == "unknown":
            payload["scaffolds"].append(dict(formula_candidate_id="other"))
        elif edit == "short":
            table["rows"][0].pop()
        else:
            table["rows"][0][1] = "custom-id"
        assert scope_branch_fragments("S5", payload) is payload


@pytest.mark.parametrize("stage", [Stage.ASSEMBLY, Stage.REPORT])
@pytest.mark.parametrize("mode", ["enabled", "disabled", "mismatch", "costlier", "no_tokenizer"])
def test_wire_packet_and_replay(stage, mode, tokenizer_file, monkeypatch):
    settings = replace(SETTINGS, delivery_table=mode != "disabled",
                       s3_tokenizer_file="" if mode == "no_tokenizer" else tokenizer_file)
    def respond(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"candidates":[]}'}}]})

    client = JsonModelClient(settings, transport=httpx.MockTransport(respond))
    if mode == "mismatch":
        monkeypatch.setattr(model_client, "pack_delivery_context", lambda data: {"peaks": []})
    if mode == "costlier":
        monkeypatch.setattr(client, "_s3_token_lengths", lambda *texts: [10, 100, 50, 80])
    payload = packet(stage.value)
    rows = [[f"p{i}", "composition_supported", {"evidence": ["one", "two"]}] for i in range(18)]
    payload["peak_analysis"] = [dict(target_id="one", rows=rows), dict(target_id="two", rows=rows)]
    try:
        client.request(stage, "fixture", payload, StructureChoice)
    finally:
        client.close()
    record, = client.records
    wire = json.loads(record["request"]["messages"][1]["content"])
    if mode == "enabled":
        audit = record["delivery_context_encoding"]
        assert audit["round_trip_verified"] and audit["saved"] > 0
        assert audit["shared_delivery_fields"] == 1
        assert wire["peak_analysis"][1]["rows"] == {"$same_row": 0}
        assert ("fragment_detail_scope" in audit) == (stage == Stage.ASSEMBLY)
        assert "$table" in wire["peaks"] and next(iter(wire)) == "rules"
        for key in ("structure_assembly_plans", "report_targets", "scaffolds"):
            assert wire[key] == payload[key]
        rebuilt = recorded_request_payload(record)
        assert rebuilt == scope_branch_fragments(stage.value, payload)
        assert rebuilt["peak_analysis"][0]["rows"] is not rebuilt["peak_analysis"][1]["rows"]
        wire["peak_analysis"][1]["rows"]["$same_row"] = 1
        record["request"]["messages"][1]["content"] = json.dumps(wire)
        with pytest.raises(ValueError, match="Invalid shared"):
            recorded_request_payload(record)
    else:
        assert wire == payload == recorded_request_payload(record)
        if mode == "disabled":
            assert "delivery_context_encoding" not in record
        else:
            assert record["delivery_context_encoding"]["fallback"] == dict(
                costlier="no_token_reduction", mismatch="round_trip_mismatch",
                no_tokenizer="tokenizer_not_configured")[mode]


def test_table_switches_default_with_tokenizer_and_affect_recovery(tmp_path, monkeypatch):
    path = tmp_path / "config.py"
    path.write_text("base_url='https://test.invalid'\napi_key='test'\nmodel='test-model'\n")
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **kw: None)
    for key in ("WORKFLOW_S4_TABLE", "WORKFLOW_DELIVERY_TABLE", "WORKFLOW_S3_TOKENIZER_FILE"):
        monkeypatch.delenv(key, raising=False)
    default = ModelSettings.from_config(path)
    assert not default.s4_table and not default.delivery_table
    monkeypatch.setenv("WORKFLOW_S3_TOKENIZER_FILE", str(path))
    auto = ModelSettings.from_config(path)
    assert auto.s4_table and auto.delivery_table
    monkeypatch.setenv("WORKFLOW_DELIVERY_TABLE", "false")
    manual = ModelSettings.from_config(path)
    assert manual.s4_table and not manual.delivery_table
    assert fingerprint(auto, "fixture")[0] != fingerprint(manual, "fixture")[0]
