"""Scope, budget and replay checks for S3 composition references."""
from copy import deepcopy
from dataclasses import replace
import json

import httpx
import pytest

from macfin.orchestration.scaffold.legacy_scaffold_table import recorded_request_payload
from macfin.orchestration.llm.model_client import JsonModelClient
from macfin.orchestration.core.real_nodes import ScaffoldChoice, ScaffoldKGChoice
from macfin.orchestration.scaffold.scaffold_assignment_refs import VERSION, eligible_peaks, visible_relations
from macfin.orchestration.core.schemas import Stage
from macfin.orchestration.core.workflow import RetryableNodeError
from test_scaffold_factoring import SETTINGS, short_packet


ENABLED = replace(SETTINGS, s3_assignment_refs=True, s3_kg_reference_tokens=9000)


def plan():
    packet = short_packet()
    packet["formula_candidates"][0]["precursor_hypothesis_id"] = "h1"
    for n in (0, 30):
        packet["strict_relations"][n].update(source_kind="precursor", from_fragment_id=None)
        packet["observations"][n]["from_peak_id"] = None
    match = dict(formula_candidate_id="f1", precursor_hypothesis_id="h1",
                 verified_cells=[dict(line=1, kind="ion", formula="C7H5O3", charge=1, peaks=["p0002"])])
    rule = dict(source="skills/test/rules/example.md", lines=[1, 1], kind="numbered_rule",
                excerpt="组成一致仍需核对条件", matches=[match],
                conditions=[dict(lines=[99, 100], excerpt="碰撞能未知时保留竞争母核")])
    return dict(packet=packet, loss_candidate_ids=[r["candidate_id"] for r in packet["strict_relations"]],
                kg_retrieval=([rule], {"status": "ready"}))


def candidate(*items):
    return dict(candidates=[dict(candidate_id="c1", formula_candidate_id="f1", family_id="flavonoid",
                                 subtype="flavone", evidence_refs=["call-1"], peak_assignments=list(items))])


def selected():
    return dict(direct_peaks=["p0061", "p0062"], channel="前体差量",
                evidence_refs=["call-1"], confidence_level="medium")


def client_for(replies, settings=ENABLED):
    def respond(request):
        raw = replies.pop(0)
        return httpx.Response(200, json={"choices": [{"message": {"content": raw}}]})

    return JsonModelClient(settings, transport=httpx.MockTransport(respond))


def request(client, model=ScaffoldChoice):
    return client.request(Stage.SCAFFOLD, "S3", {"rules": []}, model, scaffold_plan=plan())


@pytest.mark.parametrize("model", [ScaffoldChoice, ScaffoldKGChoice])
def test_same_evidence_mixed_assignments_and_saved_reply(model):
    direct = dict(peak_id="p0002", channel="RDA", explanation_basis="rule_hypothesis",
                  region="A_ring", rule_claims=[dict(rule_ref="r1", rule_key="DI-1")])
    raw = candidate(selected(), direct)
    if model is ScaffoldKGChoice:
        raw["kg_observation_reviews"] = [dict(rule_key="DI-1", formula_candidate_id="f1",
            precursor_hypothesis_id="h1", peak_id="p0002", observation_id="obs-1", status="used", reason="test")]
    expected = deepcopy(raw)
    assignment = expected["candidates"][0]["peak_assignments"][0]
    assignment.pop("direct_peaks")
    expected["candidates"][0]["peak_assignments"][:1] = [
        dict(assignment, **plan()["packet"]["strict_relations"][i]["assignment_fields"]) for i in (0, 30)]
    trial = client_for([json.dumps(raw)])
    control = client_for([json.dumps(expected)], replace(ENABLED, s3_assignment_refs=False))
    try:
        trial.attempt_id = control.attempt_id = "demo:S3:1"
        assert request(trial, model) == request(control, model) == request(trial, model)
        record, = trial.records
        assert record["replay_count"] == 1 and record["scaffold_assignment_expanded"] == 2
        assert json.loads(record["response"]) == raw
        assert json.loads(record["normalized_response"]) == expected
        for key in ("scaffold_input_scope", "scaffold_kg_retrieval", "scaffold_evidence_preflight"):
            assert record[key] == control.records[0][key]
        assert record["request"]["messages"][1] == control.records[0]["request"]["messages"][1]
        assert recorded_request_payload(record) == recorded_request_payload(control.records[0])
        assert record["scaffold_assignment_format"] == VERSION
        assert record["scaffold_kg_retrieval"]["status"] == "included"
        schema = json.loads(record["request"]["messages"][0]["content"].split("JSON Schema:\n")[1])
        assert schema["$defs"]["DirectPeaks_f1"]["properties"]["direct_peaks"]["items"]["enum"] == ["p0061", "p0062"]
    finally:
        trial.close()
        control.close()


@pytest.mark.parametrize("problem", ["duplicate", "formula", "hypothesis", "fragment", "observation", "fields",
                                     "ambiguous", "indirect"])
def test_never_resolve_across_branches_or_ambiguous_rows(problem):
    packet = plan()["packet"]
    row = packet["strict_relations"][0]
    if problem == "duplicate":
        packet["strict_relations"].append(deepcopy(row))
    elif problem == "ambiguous":
        packet["strict_relations"][1].update(source_kind="precursor", from_fragment_id=None)
        packet["observations"][1]["from_peak_id"] = None
    elif problem == "indirect":
        packet["observations"][0]["from_peak_id"] = "p0001"
    elif problem == "formula":
        packet["formula_candidates"].append(dict(candidate_id="f1", precursor_hypothesis_id="h2"))
    elif problem == "hypothesis":
        row["precursor_hypothesis_id"] = "h2"
    elif problem == "fragment":
        packet["fragments"][60]["formula_candidate_id"] = "f2"
    elif problem == "observation":
        packet["observations"][0]["to_peak_id"] = "p0062"
    else:
        row["assignment_fields"]["region"] = "B_ring"
    assert ("f1", "p0061") not in visible_relations(packet)


@pytest.mark.parametrize("override", [dict(direct_peaks=["p0061", "p0003"]), dict(peak_id="p0062"),
                                      dict(region="core"), dict(rule_claims=[]), dict(direct_peaks=[]),
                                      dict(direct_peaks=["p0061", "p0061"]), dict(direct_peaks="p0061")])
def test_invalid_binding_fails_and_next_attempt_uses_full_contract(override):
    raw = candidate(dict(selected(), **override))
    client = client_for([json.dumps(raw), json.dumps(candidate())])
    try:
        client.attempt_id = "demo:S3:1"
        with pytest.raises(RetryableNodeError):
            request(client)
        assert client.last_record["scaffold_assignment_failed"]
        assert json.loads(client.last_record["response"]) == raw
        client.attempt_id = "demo:S3:2"
        request(client)
        assert "scaffold_assignment_format" not in client.last_record
    finally:
        client.close()


def test_original_evidence_wins_when_new_schema_does_not_fit():
    control = client_for([json.dumps(candidate())], replace(ENABLED, s3_assignment_refs=False))
    try:
        request(control)
        before = control.last_record
    finally:
        control.close()
    # The original packet fits at this limit. Do not drop a reference to fit the new schema.
    cap = before["input_budget"]["estimated_input_tokens"]
    client = client_for([json.dumps(candidate())], replace(ENABLED, s3_max_input_tokens=cap))
    try:
        request(client)
        assert client.last_record["request"] == before["request"]
        assert "scaffold_assignment_format" not in client.last_record
    finally:
        client.close()


def test_incomplete_relation_keeps_original_contract():
    packet = plan()["packet"]
    del packet["strict_relations"][0]["assignment_fields"]
    assert eligible_peaks(packet) == {}


@pytest.mark.parametrize("layout", [False, True])
def test_secondary_precursor_keeps_its_formula_namespace(layout):
    evidence = plan()
    packet = evidence["packet"]
    # Keep f1 visible but bind the direct rows exclusively to the second precursor.
    packet["formula_candidates"].append(dict(candidate_id="h2-f1", precursor_hypothesis_id="h2"))
    for i in (0, 30):
        row = packet["strict_relations"][i]
        row.update(formula_candidate_id="h2-f1", precursor_hypothesis_id="h2")
        packet["observations"][i]["precursor_hypothesis_id"] = "h2"
        target = next(f for f in packet["fragments"] if f["candidate_id"] == row["to_fragment_id"])
        target["formula_candidate_id"] = "h2-f1"
    assert eligible_peaks(packet) == {"h2-f1": ["p0061", "p0062"]}
    correct = candidate(selected())
    correct["candidates"][0]["formula_candidate_id"] = "h2-f1"
    client = client_for([json.dumps(correct), json.dumps(candidate(selected()))],
                        replace(ENABLED, s3_cache_layout=layout))
    try:
        client.request(Stage.SCAFFOLD, "S3", {"rules": []}, ScaffoldChoice, scaffold_plan=evidence)
        assert client.last_record["scaffold_assignment_expanded"] == 2
        with pytest.raises(RetryableNodeError, match="组成简写"):
            client.request(Stage.SCAFFOLD, "S3", {"rules": []}, ScaffoldChoice, scaffold_plan=evidence)
    finally:
        client.close()
    mismatched = json.loads(json.dumps(packet).replace("h2-f1", "h3-f1"))
    assert eligible_peaks(mismatched) == {}


def test_format_only_repair_resolves_against_original_evidence():
    good = json.dumps(candidate(selected()))
    bad = good.replace('", "formula_candidate_id"', '",, "formula_candidate_id"', 1)
    client = client_for([bad, good])
    try:
        client.attempt_id = "demo:S3:1"
        with pytest.raises(RetryableNodeError):
            request(client)
        original = client.last_record
        assert original["output_failure_kind"] == "json_syntax"
        client.attempt_id = "demo:S3:2"
        result = request(client)
        repair = client.last_record
        assert repair["format_repair_for"] == original["request_key"]
        assert repair["format_scalar_tokens_preserved"]
        assert repair["scaffold_assignment_expanded"] == 2
        assert [a.peak_id for a in result.candidates[0].peak_assignments] == ["p0061", "p0062"]
    finally:
        client.close()


@pytest.mark.parametrize("compact", [False, True])
@pytest.mark.parametrize("with_rules", [False, True])
def test_layout_preserves_matrix_kg_and_only_one_reply_contract(compact, with_rules):
    from macfin.orchestration.scaffold.scaffold_evidence_matrix import MATRIX_INSTRUCTIONS

    evidence = plan()
    evidence["kg_retrieval"][0][0]["layer"] = "source"
    if with_rules:
        evidence["packet"]["rules"] = [dict(evidence_id="r1", source="skill-a", excerpt="按条件核验")]
    evidence["candidate_evidence_matrix"] = [
        dict(formula_candidate_id="f1", precursor_hypothesis_id="h1", differences=[], pending=[])]
    settings = replace(ENABLED, s3_cache_layout=True, s3_kg_split=True, s3_compact_response=compact)
    trial = client_for([json.dumps(candidate() if compact else candidate(selected()))], settings)
    control = client_for([json.dumps(candidate())], replace(ENABLED, s3_assignment_refs=False))
    try:
        for client in (control, trial):
            client.attempt_id = "mix:S3:1"
            client.request(Stage.SCAFFOLD, "S3", {"rules": []}, ScaffoldChoice, scaffold_plan=evidence)
        record, = trial.records
        assert record["scaffold_prompt_layout"]["knowledge_split"]
        assert record["scaffold_kg_retrieval"]["status"] == "included"
        assert recorded_request_payload(record) == recorded_request_payload(control.records[0])
        assert record["scaffold_input_scope"] == control.records[0]["scaffold_input_scope"]
        system, user = [m["content"] for m in record["request"]["messages"]]
        assert MATRIX_INSTRUCTIONS in json.loads(user)["flags"]
        definitions = json.loads(system.split("JSON Schema:\n")[1])["$defs"]
        assert ("CompositionAssignmentReference" in definitions) is compact
        assert ("DirectPeaks" in definitions) is not compact
        assert "DirectPeaks_f1" not in definitions
        if not compact:
            assert 'direct_by_formula={"f1":["p0061","p0062"]}' in json.loads(user)["flags"]
            assert "p0061" not in system
            assert record["scaffold_assignment_expanded"] == 2
        assert record["input_budget"]["estimated_input_tokens"] == len(system.encode()) + len(user.encode()) + 64
    finally:
        trial.close()
        control.close()


def test_layout_keeps_static_schema_and_rejects_a_peak_from_the_other_packet():
    settings = replace(ENABLED, s3_cache_layout=True)
    client = client_for([json.dumps(candidate(selected()))] * 2, settings)
    try:
        request(client)
        first = client.last_record
        narrower = plan()
        narrower["packet"]["strict_relations"][30]["source_kind"] = "fragment"
        with pytest.raises(RetryableNodeError, match="组成简写"):
            client.request(Stage.SCAFFOLD, "S3", {"rules": []}, ScaffoldChoice, scaffold_plan=narrower)
        second = client.last_record
        assert first["request"]["messages"][0] == second["request"]["messages"][0]
        assert 'direct_by_formula={"f1":["p0061"]}' in json.loads(second["request"]["messages"][1]["content"])["flags"]
        assert second["scaffold_assignment_failed"]
    finally:
        client.close()
