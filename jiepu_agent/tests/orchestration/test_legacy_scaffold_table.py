"""Offline S3 regression checks for the lossless Legacy table experiment."""

import json
from dataclasses import replace
from datetime import datetime, timezone

import httpx
import pytest

from macfin.orchestration.core import execution
from macfin.orchestration.llm import model_client
from macfin.orchestration.spectrum.calculations import FactCardBuilder, ToolRunner
from macfin.orchestration.spectrum.formula_review import review_packet
from macfin.orchestration.scaffold.legacy_scaffold_table import (
    TABLE_INSTRUCTIONS,
    pack_legacy_context,
    unpack_legacy_context,
)
from macfin.orchestration.llm.model_client import JsonModelClient
from macfin.orchestration.llm.protocol import STAGE_INSTRUCTIONS
from macfin.orchestration.core.real_nodes import ScaffoldChoice
from macfin.orchestration.reporting.reporting import inherited_rule_excerpts
from macfin.orchestration.core.schemas import Evidence, FormulaReviewTrigger, Stage
from macfin.orchestration.core.service import WorkflowService
from macfin.orchestration.core.state import WorkflowState
from macfin.orchestration.core.workflow import RetryableNodeError
from macfin.web.workflow_visualization import call_statistics
from test_real_integration import SETTINGS
from test_template_fallback import NitrogenModel, nitrogen_spectrum


def compact_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def test_legacy_table_round_trip_preserves_json_values_and_order():
    text = '专业规则 先检查元素收支\n再保留 "否定证据" 与 `[M+H]+`。'
    payload = {
        "task": "scaffold",
        "related_records": [
            dict(candidate_id=f"ff-{index:04d}", formula_candidate_id="formula-001",
                 precursor_hypothesis_id="precursor-1", applicable=value,
                 ppm_error=-0.0, evidence_refs=["tool-2", "tool-1"])
            for index, value in enumerate((True, 1, 1.0, False, 0, 0.0, None))
        ],
        "optional_fields": [dict(peak_id="p2", loss_formula=None), dict(peak_id="p1"), {}],
        "rules": [dict(evidence_id=f"rule-{index}", excerpt=text + str(index), source="rules/original.md")
                  for index in (3, 1, 3, 2)],
        "reserved_keys_in_data": [{"$table": {"columns": ["literal"], "rows": [["literal"]]}},
                                  {"$literal": {"$table": None}}, {"$table": None, "other": [1, True]}],
        "mixed": [[], 1, {"value": [None, False, 0]}, "", {}],
    }
    before = compact_json(payload)

    packet = pack_legacy_context(payload)
    transmitted = compact_json(packet)
    restored = unpack_legacy_context(json.loads(transmitted))

    assert transmitted != before
    assert len(transmitted.encode("utf-8")) < len(before.encode("utf-8"))
    assert compact_json(payload) == before
    # Python equality alone cannot distinguish true/false from 1/0 or 1 from 1.0.
    assert compact_json(restored) == before


def test_legacy_table_keeps_explicit_evidence_as_readable_json():
    evidence = [dict(evidence_id=f"ev-{index:03d}", formula_candidate_id="formula-001", peak_id="p0001",
                     support=[dict(source="diagnostic reference", rule_identity="same rule", item=number)
                              for number in range(3)])
                for index in range(5)]
    spectrum_fields = {key: evidence for key in ("peaks", "fragment_formula_candidates", "precursor_losses")}
    relation_fields = {key: evidence for key in ("precursor_products", "formula_loss_candidates")}
    diagnostic_fields = {key: evidence for key in ("diagnostic_hits", "weak_diagnostic_hits", "contrasting_channels")}
    payload = dict(**spectrum_fields,
                   fragment_relationships=dict(**relation_fields, reference_records=evidence),
                   scaffold_screen=dict(diagnostic_rule_catalog=evidence, rows=[diagnostic_fields]),
                   candidate_evidence_comparison=evidence)

    packet = json.loads(compact_json(pack_legacy_context(payload)))

    for key, original in spectrum_fields.items():
        assert compact_json(packet[key]) == compact_json(original)
    for key, original in relation_fields.items():
        assert compact_json(packet["fragment_relationships"][key]) == compact_json(original)
    assert compact_json(packet["scaffold_screen"]) == compact_json(payload["scaffold_screen"])
    assert "$table" in packet["fragment_relationships"]["reference_records"]
    assert "$table" in packet["candidate_evidence_comparison"]
    assert compact_json(unpack_legacy_context(packet)) == compact_json(payload)


@pytest.mark.parametrize("different_order", [False, True])
def test_review_coverage_reuses_only_exact_ordered_relation_ids(different_order):
    relations = []
    for index in range(24):
        loss_id = f"floss-{index:012x}"
        observation_id = f"loss{index}"
        relations.append(dict(
            candidate_id=loss_id, observation_id=observation_id,
            formula_candidate_id="f1", precursor_hypothesis_id="h1", to_fragment_id="ff1",
            assignment_fields=dict(peak_id="p0001", fragment_candidate_id="ff1", loss_candidate_id=loss_id,
                                   loss_observation_id=observation_id, explanation_basis="composition_relation",
                                   region="unknown"),
        ))
    loss_ids = [row["candidate_id"] for row in relations]
    if different_order:
        loss_ids.reverse()
    payload = dict(scaffold_required_records=dict(
        strict_relations=relations,
        fragments=[dict(candidate_id="ff1", formula_candidate_id="f1", peak_id="p0001",
                        mass_match_tier="strict")],
        strong_peak_coverage=[dict(formula_candidate_id="f1", precursor_hypothesis_id="h1",
                                   peaks=[dict(peak_id="p0001", strict_fragment_ids=["ff1"],
                                               strict_loss_ids=loss_ids)])],
    ))
    original = compact_json(payload)

    text, instructions, metadata = model_client._encode_legacy_scaffold(payload, scaffold_review=True)
    review = json.loads(text)["$scaffold_review"]

    assert metadata["round_trip_verified"]
    assert ("strict_loss_ids" in review.get("coverage_shared_fields", [])) is not different_order
    assert ("coverage_shared_fields" in instructions) is not different_order
    assert compact_json(unpack_legacy_context(json.loads(text))) == original
    assert compact_json(payload) == original


def test_legacy_table_changes_only_wire_format_and_preserves_program_checks(tmp_path, monkeypatch):
    frozen = datetime(2026, 12, 10, tzinfo=timezone.utc)
    monkeypatch.setattr(execution, "now", lambda: frozen)

    def run(mode):
        remote = NitrogenModel()
        requests = {}

        def transport(request):
            body = json.loads(request.content)
            system, user = body["messages"]
            title = json.loads(system["content"].split("JSON Schema:\n", 1)[1])["title"]
            requests.setdefault(title, []).append(body)
            if mode == "legacy_table" and title == "ScaffoldChoice":
                decoded = unpack_legacy_context(json.loads(user["content"]))
                decoded_body = dict(body, messages=[system, dict(user, content=compact_json(decoded))])
                request = httpx.Request(request.method, request.url, json=decoded_body)
            return remote(request)

        settings = replace(SETTINGS, s3_context_mode=mode, s3_max_input_tokens=250000, s3_total_input_tokens=250000)
        service = WorkflowService(settings, output_dir=tmp_path / mode,
                                  transport=httpx.MockTransport(transport), memory_mode="disabled")
        service.run(nitrogen_spectrum(), run_id="same-s3-input")
        return service, requests

    legacy, legacy_requests = run("legacy")
    encoded, table_requests = run("legacy_table")

    (legacy_s3,) = legacy_requests["ScaffoldChoice"]
    (table_s3,) = table_requests["ScaffoldChoice"]
    legacy_system, legacy_user = (message["content"] for message in legacy_s3["messages"])
    table_system, table_user = (message["content"] for message in table_s3["messages"])
    assert "\n" + TABLE_INSTRUCTIONS in table_system
    assert table_system.replace("\n" + TABLE_INSTRUCTIONS, "", 1) == legacy_system
    assert {key: value for key, value in table_s3.items() if key != "messages"} == {
        key: value for key, value in legacy_s3.items() if key != "messages"
    }
    assert compact_json(unpack_legacy_context(json.loads(table_user))) == legacy_user
    assert len(table_user.encode("utf-8")) < len(legacy_user.encode("utf-8"))
    (record,) = [row for row in encoded.client.records if row["stage"] == "S3"]
    estimate = encoded.client._s3_input_counts(table_system, table_user)["estimated_input_tokens"]
    assert estimate == record["input_budget"]["estimated_input_tokens"] <= record["input_budget"]["limit"]
    assert "budget_degradation" not in record

    assert table_requests["ModificationChoice"] == legacy_requests["ModificationChoice"]
    baseline, result = legacy.latest, encoded.latest
    assert result.scaffold_assessment.peak_audits == baseline.scaffold_assessment.peak_audits
    assert result.scaffold_assessment.candidates == baseline.scaffold_assessment.candidates
    assert result.modification_assessment == baseline.modification_assessment
    assert result.validation_report.selected_structure_ids == baseline.validation_report.selected_structure_ids == ("str-N",)


def test_legacy_table_keeps_format_only_repair_identical():
    broken = '{"candidates":[],,"unresolved":[]}'
    repaired = '{"candidates":[],"unresolved":[]}'
    payload = {"fact_card": {"peaks": [dict(peak_id=f"p{i}", mz=100.0 + i) for i in range(16)]}}

    def repair_request(mode):
        requests = []

        def transport(request):
            requests.append(json.loads(request.content))
            content = broken if len(requests) == 1 else repaired
            return httpx.Response(200, json=dict(choices=[dict(message=dict(content=content), finish_reason="stop")]))

        settings = replace(SETTINGS, s3_context_mode=mode)
        client = JsonModelClient(settings, transport=httpx.MockTransport(transport))
        try:
            client.attempt_id = "run:S3:1"
            with pytest.raises(RetryableNodeError):
                client.request(Stage.SCAFFOLD, STAGE_INSTRUCTIONS[Stage.SCAFFOLD], payload, ScaffoldChoice)
            client.attempt_id = "run:S3:2"
            result = client.request(Stage.SCAFFOLD, STAGE_INSTRUCTIONS[Stage.SCAFFOLD], payload, ScaffoldChoice)
            assert result.candidates == ()
            first, repair = client.records
            assert repair["format_repair_for"] == first["request_key"]
            assert repair["output_validation_status"] == "valid"
            return requests[1]
        finally:
            client.close()

    legacy_repair = repair_request("legacy")
    table_repair = repair_request("legacy_table")
    assert table_repair == legacy_repair
    payload = json.loads(table_repair["messages"][1]["content"])
    assert payload["task"] == "json_format_repair"
    assert payload["invalid_json"] == broken
    assert "fact_card" not in payload


@pytest.mark.parametrize("corrupt_encoding", [False, True])
def test_legacy_table_uses_original_packet_if_encoding_is_unsafe_or_unhelpful(monkeypatch, corrupt_encoding):
    payload = {"rules": [dict(evidence_id="rule-1", excerpt="规则原文")], "fact_card": {"peaks": []}}
    if corrupt_encoding:
        monkeypatch.setattr(model_client, "pack_legacy_context", lambda _: {"rules": []})
    requests = []

    def transport(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json=dict(choices=[dict(message=dict(content='{"candidates":[]}'))]))

    for mode in ("legacy", "legacy_table"):
        client = JsonModelClient(replace(SETTINGS, s3_context_mode=mode), transport=httpx.MockTransport(transport))
        try:
            client.request(Stage.SCAFFOLD, STAGE_INSTRUCTIONS[Stage.SCAFFOLD], payload, ScaffoldChoice)
        finally:
            client.close()

    assert len(requests) == 2
    assert requests[0] == requests[1]


def test_packed_scaffold_rules_are_reused_by_report_and_formula_review():
    names = ("identification-limits", "pmf-flavanone-rda", "pmf-flavone-dpi")
    rules = [dict(evidence_id=f"rule-{index:03d}", source=f"skills/flavonoid-pmf-msms/rules/{name}.md",
                  excerpt=f"## Formula {name}\n" + (f"规则 {index} 保留完整条件及边界。" * 45))
             for index, name in enumerate(names)]
    manifest = dict(stage="S3", mode="legacy", injected_rules=[
        dict(evidence_id=row["evidence_id"], source=row["source"], skill="flavonoid-pmf-msms",
             characters=len(row["excerpt"])) for row in rules
    ])
    payload = dict(rules=rules, context_manifest=manifest, candidate_evidence_comparison=[
        dict(formula_candidate_id=f"formula-{index:04d}", precursor_hypothesis_id="precursor-001",
             evidence_refs=["evidence-001", "evidence-002"])
        for index in range(20)
    ])

    def transport(_):
        return httpx.Response(200, json=dict(choices=[dict(message=dict(content='{"candidates":[]}'))]))

    settings = replace(SETTINGS, s3_context_mode="legacy_table")
    client = JsonModelClient(settings, transport=httpx.MockTransport(transport))
    try:
        client.request(Stage.SCAFFOLD, STAGE_INSTRUCTIONS[Stage.SCAFFOLD], payload, ScaffoldChoice)
        (record,) = client.records
    finally:
        client.close()
    wire_payload = json.loads(record["request"]["messages"][-1]["content"])
    assert "$table" in wire_payload["rules"]
    assert record["context_manifest"] == dict(manifest, mode="legacy_table")
    counts, _ = call_statistics(dict(model_calls=[record]))
    assert counts["S3"]["rule_file_injections"] == len(rules)
    assert counts["S3"]["auto_skill_injections"] == 1

    evidence = tuple(Evidence(evidence_id=row["evidence_id"], kind="rule", reference=row["source"]) for row in rules)
    inherited = inherited_rule_excerpts([record], evidence, terms=["methoxy"], adduct="[M+H]+")
    assert [(item.evidence_id, item.reference, excerpt) for item, excerpt in inherited] == [
        (row["evidence_id"], row["source"], row["excerpt"]) for row in rules
    ]

    state = WorkflowState.from_spectrum(run_id="rule-reuse", spectrum=nitrogen_spectrum())
    facts = FactCardBuilder(ToolRunner())(state.validated_update(current_attempt_id="rule-reuse:S1:1"))
    formula = next(item for item in facts.fact_card.formula_candidates if item.formula == "C6H7N")
    trigger = FormulaReviewTrigger(source_stage=Stage.SCAFFOLD, source_attempt_id="rule-reuse:S3:1",
                                   reason_codes=("fixture_review",), active_formula_ids=(formula.candidate_id,),
                                   evidence_refs=formula.evidence_refs)
    state = state.validated_update(facts_result=facts, evidence_registry=evidence,
                                   formula_review_trigger=trigger, formula_review_count=1)
    formula_review = review_packet(state, [record])
    assert formula_review["rules"] == rules
    assert set(row["evidence_id"] for row in rules) <= set(formula_review["allowed_evidence_ids"])
