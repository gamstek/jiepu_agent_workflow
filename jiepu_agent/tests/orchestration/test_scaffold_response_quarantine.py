"""Malformed loss IDs cannot replace or invalidate the rest of a short S3 reply."""

import json
from dataclasses import replace

import pytest

from macfin.orchestration.llm.model_client import JsonModelClient, ModelSettings
from macfin.orchestration.core.real_nodes import ScaffoldChoice, ScaffoldKGChoice
from macfin.orchestration.core.workflow import RetryableNodeError


@pytest.fixture
def client():
    model = JsonModelClient(ModelSettings("https://unit.test/v1", "fixture-key", "fixture-model",
                                          s3_context_mode="evidence_first"))
    try:
        yield model
    finally:
        model.close()


def response_fixture():
    bad = dict(peak_id="p0053", fragment_candidate_id="ff191", loss_candidate_id="floss-551",
               loss_observation_id="loss551", channel="DI-2:ion", explanation_basis="composition_relation")
    good = dict(peak_id="p0044", fragment_candidate_id="ff4", loss_candidate_id="floss-a6f67fb5d7eb",
                loss_observation_id="loss1", channel="DI-1:ion", explanation_basis="composition_relation")
    candidate = dict(candidate_id="c1", formula_candidate_id="f2", family_id="flavonoid",
                     subtype="flavonol", evidence_refs=["call-0001"], peak_assignments=[bad, good])
    other = dict(candidate, candidate_id="c2", subtype="flavone", peak_assignments=[good])
    return dict(candidates=[candidate, other]), bad


def short_record(raw, route="evidence_first"):
    return dict(stage="S3", purpose="scaffold_evidence_first",
                scaffold_evidence_preflight={"route": route}, response=json.dumps(raw))


def test_kg_metadata_does_not_force_another_model_call(client):
    raw, _ = response_fixture()
    raw["candidates"] = raw["candidates"][1:]
    raw["kg_observation_reviews"] = [dict(rule_key="DI-1", formula_candidate_id="f2",
                                          precursor_hypothesis_id="h1", peak_id="p0044",
                                          observation_id="obs-1", status="used", reason="control")]
    expected = ScaffoldKGChoice.model_validate(raw)
    raw["candidates"][0].update(confidence_source="model_self_assessment", calibrated=False,
                                  annotation_errors=["untrusted model comment"])
    record = short_record(raw)
    assert client._validated_response(record, ScaffoldKGChoice) == expected
    assert json.loads(record["response"]) == raw
    assert len(record["removed_candidate_metadata"]) == 2
    note, = record["model_audit_annotations"]
    assert note["trusted"] is False and note["value"] == ["untrusted model comment"]
    assert record["output_validation_status"] == "valid"
    assert "output_failure_kind" not in record


@pytest.mark.parametrize("extra", [
    {"calibrated": True}, {"calibrated": 0}, {"confidence_source": "experimental"},
    {"annotation_errors": "invalid"}, {"annotation_errors": [1]}, {"unrecognized": []},
])
def test_kg_metadata_keeps_the_same_strict_allowlist(client, extra):
    raw, _ = response_fixture()
    raw["candidates"] = raw["candidates"][1:]
    raw["candidates"][0].update(extra)
    record = short_record(raw)
    with pytest.raises(RetryableNodeError):
        client._validated_response(record, ScaffoldKGChoice)
    assert record["output_failure_kind"] == "schema"
    assert json.loads(record["response"]) == raw


@pytest.mark.parametrize("model", [ScaffoldChoice, ScaffoldKGChoice])
def test_removes_only_invalid_assignment_and_preserves_original_response(client, model):
    raw, bad = response_fixture()
    record = short_record(raw)
    result = client._validated_response(record, model)
    assert [candidate.candidate_id for candidate in result.candidates] == ["c1", "c2"]
    assert [len(candidate.peak_assignments) for candidate in result.candidates] == [1, 1]
    assert result.candidates[0].peak_assignments == result.candidates[1].peak_assignments
    assert result.candidates[0].peak_assignments[0].loss_candidate_id == "floss-a6f67fb5d7eb"
    assert json.loads(record["response"]) == raw
    assert record["output_validation_status"] == "valid"
    assert "output_failure_kind" not in record
    (audit,) = record["scaffold_quarantined_peak_assignments"]
    assert audit["field_path"] == "$.candidates[0].peak_assignments[0].loss_candidate_id"
    assert audit["original_assignment"] == bad and audit["trusted"] is False


@pytest.mark.parametrize("mode, enabled, route", [
    ("legacy", True, "evidence_first"),
    ("evidence_first", False, "evidence_first"),
    ("evidence_first", True, "legacy_table"),
])
def test_guard_stays_off_outside_enabled_short_route(client, mode, enabled, route):
    client.settings = replace(client.settings, s3_context_mode=mode, s3_decision_projection=enabled)
    raw, _ = response_fixture()
    record = short_record(raw, route)
    with pytest.raises(RetryableNodeError):
        client._validated_response(record, ScaffoldChoice)
    assert record["output_failure_kind"] == "schema"
    assert "scaffold_quarantined_peak_assignments" not in record


@pytest.mark.parametrize("unrelated_error", ["bad_region", "non_string_id", "extra_candidate_field"])
def test_does_not_mask_other_schema_errors(client, unrelated_error):
    raw, bad = response_fixture()
    if unrelated_error == "bad_region":
        bad["region"] = "invalid"
    elif unrelated_error == "non_string_id":
        bad["loss_candidate_id"] = 551
    else:
        raw["candidates"][1]["extra"] = "unexpected"
    record = short_record(raw)
    with pytest.raises(RetryableNodeError):
        client._validated_response(record, ScaffoldChoice)
    assert record["output_failure_kind"] == "schema"
    assert "scaffold_quarantined_peak_assignments" not in record
