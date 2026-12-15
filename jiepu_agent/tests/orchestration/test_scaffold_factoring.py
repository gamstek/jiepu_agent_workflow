"""S3 transport parity including branches, paths, non-unique keys and fail-open encoding."""

from copy import deepcopy
from dataclasses import replace
import json

import httpx
import pytest

from macfin.orchestration.llm import model_client
from macfin.orchestration.scaffold.legacy_scaffold_table import (
    factor_scaffold_tables, pack_scaffold_short_context, recorded_request_payload, unpack_scaffold_short_context,
    pack_scaffold_review_context, unpack_legacy_context,
)
from macfin.orchestration.llm.model_client import JsonModelClient, ModelInputBudgetExceeded, ModelSettings
from macfin.orchestration.core.real_nodes import ScaffoldChoice
from macfin.orchestration.core.recovery import fingerprint
from macfin.orchestration.scaffold.scaffold_local_review import LOCAL_REVIEW_TASK, ScaffoldLocalReview
from macfin.orchestration.scaffold.scaffold_relation_tables import expand_relations, group_relations
from macfin.orchestration.core.schemas import Stage


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


@pytest.mark.parametrize("branches", [("h1",), ("h1", "h2", "h1")])
def test_full_review_shares_only_contiguous_precursor_rows(branches):
    observations, relations = [], []
    for block, hypothesis in enumerate(branches):
        for n in range(35):
            idx = len(observations)
            fields = dict(observation_id=f"loss{idx}", precursor_hypothesis_id=hypothesis,
                          evidence_refs=[f"call-{block:04d}"])
            observations.append(dict(**fields, to_peak_id=f"p{n:04d}", match_status="no_match"))
            relations.append(dict(**fields, candidate_id=f"floss-{idx:012x}", formula_candidate_id=f"f{block}",
                                  to_fragment_id=f"ff{idx}", error_mda=str(n / 10), library_match_status="no_match"))
    payload = dict(scaffold_required_records=dict(observations=observations, strict_relations=relations))
    packet = pack_scaffold_review_context(deepcopy(payload))
    before = dump(packet)
    features = factor_scaffold_tables(packet, review=True)
    assert unpack_legacy_context(json.loads(dump(packet))) == payload
    if len(branches) == 1:
        assert "row_blocks" not in features and before == dump(packet)
    else:
        assert "row_blocks" in features and len(dump(packet)) < len(before)
        for table in packet["$scaffold_review"]["context"]["scaffold_required_records"].values():
            assert len(table["$table"]["blocks"]) == len(branches)


def test_short_observation_blocks_keep_sparse_library_columns_and_precursor_order():
    packet = short_packet()
    packet.pop("observation_defaults")
    rows = []
    for block, h in enumerate(("h1", "h2", "h1")):
        for row in packet["observations"]:
            rows.append(dict(precursor_hypothesis_id=h, evidence_refs=[f"call-{block:04d}"],
                             **dict(row, observation_id=f"loss{len(rows) + 1}")))
    packet["observations"] = rows
    packed = pack_scaffold_short_context(deepcopy(packet))
    before = dump(packed)
    assert "row_blocks" in factor_scaffold_tables(packed, review=False)
    assert len(packed["observations"]["$table"]["blocks"]) == 3
    assert len(dump(packed)) < len(before)
    assert dump(unpack_scaffold_short_context(packed)) == dump(packet)


def edge_rows():
    relations = [
        dict(candidate_id=f"floss-{n:012x}", observation_id=f"loss{n}", to_fragment_id=product,
             error_mda="0.03000000000000002", loss_pair=n % 2)
        for n, product in [(3, "ff5"), (1, "ff5"), (5, "ff6"), (4, "ff5")]
    ]
    observations = [
        dict(observation_id=f"loss{n}", from_peak_id=None if n == 1 else "p0001",
             to_peak_id="p0003" if n == 5 else "p0002", delta_da="27.99490000000001", match_status="no_match")
        for n in range(1, 6)
    ]
    observations[2].update(match_status="available", library_match_formulas=["CO", "CO"])
    return relations, observations


def test_groups_are_local_runs_and_unjoined_path_observations_keep_their_place():
    relations, observations = edge_rows()
    saved = dump([relations, observations])
    table, remaining = group_relations(relations, observations)
    assert [g[1] for g in table["groups"]] == ["ff5", "ff6", "ff5"]
    assert remaining == [observations[1]]
    assert table["groups"][0][2][0][-1] == ["CO", "CO"]
    assert table["groups"][0][2][1][2] is None
    assert dump(expand_relations(table, remaining)) == saved == dump([relations, observations])
    with pytest.raises(ValueError, match="Repeated"):
        expand_relations(table, observations)
    table["groups"][0][2][0].extend([None, None])
    with pytest.raises(ValueError, match="width"):
        expand_relations(table, remaining)


@pytest.mark.parametrize("problem", [
    "one_to_many", "duplicate_observation", "missing_observation", "reordered", "alternate_id", "duplicate_loss",
    "explicit_null", "empty_matches", "unknown_status", "extra_column", "different_order",
])
def test_ambiguous_or_noncanonical_records_keep_separate_tables(problem):
    relations, observations = edge_rows()
    if problem == "one_to_many":
        relations[0]["observation_id"] = relations[1]["observation_id"]
    elif problem == "duplicate_observation":
        observations.append(observations[0])
    elif problem == "missing_observation":
        observations.pop()
    elif problem == "reordered":
        observations.reverse()
    elif problem == "alternate_id":
        observations[0]["observation_id"] = relations[1]["observation_id"] = "loss01"
    elif problem == "duplicate_loss":
        relations[0]["candidate_id"] = relations[1]["candidate_id"]
    elif problem == "explicit_null":
        observations[0]["library_match_formulas"] = None
    elif problem == "empty_matches":
        observations[2]["library_match_formulas"] = []
    elif problem == "unknown_status":
        observations[0]["match_status"] = "unavailable"
    elif problem == "extra_column":
        relations[-1]["precursor_hypothesis_id"] = "h2"
    else:
        observations[0] = dict(reversed(observations[0].items()))
    assert group_relations(relations, observations) is None


def short_packet():
    observations, relations = [], []
    for n in range(1, 61):
        peak = f"p{n:04d}"
        target, fragment = ("p0061", "ff61") if n <= 30 else ("p0062", "ff62")
        oid, lid = f"loss{n}", f"floss-{n:012x}"
        observation = dict(observation_id=oid, from_peak_id=peak, to_peak_id=target,
                           delta_da=f"{n}.02999999999997", match_status="no_match")
        if n % 4 == 0:
            observation.update(match_status="available", library_match_formulas=["CO", "CO"])
        observations.append(observation)
        assignment = dict(peak_id=target, fragment_candidate_id=fragment, loss_candidate_id=lid,
                          loss_observation_id=oid, explanation_basis="composition_relation", region="unknown")
        relations.append(dict(candidate_id=lid, observation_id=oid, formula_candidate_id="f1",
                              from_fragment_id=f"ff{n}", to_fragment_id=fragment, loss_formula="CO",
                              exact_mass="27.994900" if n % 2 else "27.9949", error_mda=f"0.015000000{n}",
                              library_match_status=observation["match_status"], source_kind="fragment",
                              assignment_fields=assignment))
    peaks = [dict(peak_id=f"p{n:04d}", mz=f"{n}.5010") for n in range(1, 63)]
    fragments = [dict(candidate_id=f"ff{n}", formula_candidate_id="f1", peak_id=f"p{n:04d}", mass_match_tier="strict")
                 for n in range(1, 63)]
    coverage = dict(computed_peak_ids=[p["peak_id"] for p in peaks],
                    not_computed_peak_ids=[f"p{n:04d}" for n in range(63, 162)])
    checks = [dict(rule_key=f"rule-{i}", formula_candidate_id=f"f{i//5}", signals=[],
                   limits="identical applicability and exception " * 5, status="no_signal") for i in range(10)]
    checks.append(dict(rule_key="other", signals=None))
    return dict(task="scaffold_evidence_first", formula_candidates=[{"candidate_id": "f1"}],
                observations=observations, strict_relations=relations, peaks=peaks, fragments=fragments,
                strict_relation_defaults={"precursor_hypothesis_id": "h1"},
                observation_defaults={"precursor_hypothesis_id": "h1"}, fact_context=dict(coverage=coverage),
                program_rule_execution=dict(checks=checks), raw_diagnostic_evidence=[], scaffold_candidates=[],
                strong_peak_coverage=[dict(formula_candidate_id="f1", precursor_hypothesis_id="h1",
                    peaks=[dict(peak_id=f"p00{n}", strict_fragment_ids=[f"ff{n}"],
                                strict_loss_ids=[r["candidate_id"] for r in relations
                                                 if r["to_fragment_id"] == f"ff{n}"]) for n in (61, 62)])],
                paths=[dict(path_id="path-example", peak_ids=["p0002", "p0061"], loss_ids=["loss2"])],
                rules=[], allowed_evidence_ids=[])


def test_groups_compose_with_coverage_paths_loss_catalog_and_ragged_checks():
    data = short_packet()
    original = dump(data)
    wire = pack_scaffold_short_context(deepcopy(data))
    assert set(factor_scaffold_tables(wire, review=False)) == {"row_blocks", "grouped_relations", "coverage_complement"}
    assert wire["observations"] == []
    assert wire["strict_relations"]["groups"][0][:2] == ["p0061", "ff61"]
    assert "blocks" in wire["program_rule_execution"]["checks"]["$table"]
    saved_wire = dump(wire)
    for _ in range(2):
        assert dump(unpack_scaffold_short_context(wire)) == original
        assert dump(wire) == saved_wire


def test_different_precursor_and_nonconsecutive_coverage_disable_independent_features():
    data = short_packet()
    data["observation_defaults"]["precursor_hypothesis_id"] = "h2"
    data["fact_context"]["coverage"]["not_computed_peak_ids"].pop(2)
    wire = pack_scaffold_short_context(deepcopy(data))
    assert factor_scaffold_tables(wire, review=False) == ["row_blocks"]
    assert dump(unpack_scaffold_short_context(wire)) == dump(data)


SETTINGS = ModelSettings("https://offline.invalid", "test", "test", s3_context_mode="evidence_first",
                         s3_max_input_tokens=200000, s3_total_input_tokens=200000)


def send(settings=SETTINGS, *, review=False):
    sent = []
    data = short_packet()
    plan = dict(packet=data, loss_candidate_ids=[r["candidate_id"] for r in data["strict_relations"]])
    payload = {"rules": []}
    if review:
        plan.update(full_review_reasons=["test_missing_source"], required_records=data)
        payload["fragment_relationships"] = dict(formula_loss_candidates=data["strict_relations"])

    def transport(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"candidates":[]}'}}]})

    client = JsonModelClient(settings, transport=httpx.MockTransport(transport))
    try:
        client.attempt_id = "case:S3:1"
        for _ in range(2):
            client.request(Stage.SCAFFOLD, "review", payload, ScaffoldChoice, scaffold_plan=plan)
        assert len(sent) == 1 and client.records[0]["replay_count"] == 1
        return client.records[0]
    finally:
        client.close()


@pytest.mark.parametrize("review", [True, False])
def test_exact_wire_cost_and_unmodified_contract_and_scope(review):
    original = send(replace(SETTINGS, s3_evidence_factoring=False), review=review)
    changed = send(review=review)
    audit = changed["scaffold_context_encoding"]["factoring"]
    assert audit["status"] == "applied" and audit["saved"] > 0
    assert ("relationship_assignments" if review else "grouped_relations") in audit["features"]
    assert audit["before"] == original["input_budget"]["estimated_input_tokens"]
    assert audit["proposed"] == changed["input_budget"]["estimated_input_tokens"]
    assert changed["scaffold_input_scope"] == original["scaffold_input_scope"]
    assert dump(recorded_request_payload(changed)) == dump(recorded_request_payload(original))
    schema = lambda r: r["request"]["messages"][0]["content"].rsplit("\nJSON Schema:\n", 1)[1]
    assert schema(changed) == schema(original)
    tight = replace(SETTINGS, s3_max_input_tokens=audit["proposed"])
    assert send(tight, review=review)["input_budget"]["limit"] == audit["proposed"]
    with pytest.raises(ModelInputBudgetExceeded):
        send(replace(tight, s3_total_input_tokens=audit["proposed"] - 1), review=review)


@pytest.mark.parametrize("reason", ["round_trip_mismatch", "encoding_error", "not_smaller"])
def test_damaged_or_costlier_encoding_keeps_previous_wire(monkeypatch, reason):
    before = send(replace(SETTINGS, s3_evidence_factoring=False))
    real = model_client.factor_scaffold_tables

    def damage(packet, *, review):
        if reason == "encoding_error":
            raise ValueError("broken")
        features = real(packet, review=review)
        if reason == "round_trip_mismatch":
            packet["strict_relations"]["groups"][0][2][0][3] = "changed precision"
        return features

    monkeypatch.setattr(model_client, "factor_scaffold_tables", damage)
    if reason == "not_smaller":
        decoder = model_client.scaffold_short_decoder
        monkeypatch.setattr(model_client, "scaffold_short_decoder", lambda packet: decoder(packet) + (
            "x" * 50000 if packet["scaffold_short_tables"].get("grouped_relations") else ""))
    recovered = send()
    assert recovered["scaffold_context_encoding"]["factoring"]["status"] == reason
    assert recovered["request"] == before["request"] and recovered["input_budget"] == before["input_budget"]


@pytest.mark.parametrize("supplement, expected", [(20, "included"), (40000, "no_space")])
def test_review_retains_original_targets_within_saved_space_and_replays_once(supplement, expected):
    sent = []
    request = dict(task=LOCAL_REVIEW_TASK, peak_targets=[
        dict(formula_candidate_id="f1", precursor_hypothesis_id="h1", peak_id=f"p{i}",
             candidate_ids=["c1", "c2"], alternatives=[dict(loss_candidate_id=f"loss{i}")]) for i in range(16)])
    extra = dict(query=dict(op="trace_peak", peak_id="p0"), fragments=["x" * supplement])

    def transport(req):
        sent.append(req)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    def run(settings, blocked=False):
        client = JsonModelClient(settings, transport=httpx.MockTransport(transport))
        client.attempt_id = "case:S3:1"
        client.records.append(dict(stage="S3", attempt_id=client.attempt_id, purpose="stage_analysis",
                                   input_budget=dict(estimated_input_tokens=900), usage=dict(prompt_tokens=800)))
        try:
            def submit():
                return client.request(Stage.SCAFFOLD, "review", request, ScaffoldLocalReview,
                                      scaffold_plan={"review_lookup": extra})
            if blocked:
                with pytest.raises(ModelInputBudgetExceeded):
                    submit()
            else:
                submit()
                submit()
                assert client.records[-1]["replay_count"] == 1
            return client.records[-1]
        finally:
            client.close()

    record = run(SETTINGS)
    delivery = record["scaffold_review_delivery"]
    assert delivery["lookup"] == expected
    assert delivery["added_tokens"] <= delivery["allowance"]
    assert delivery["compact_saved"] > 0
    restored = recorded_request_payload(record)
    assert restored.pop("review_lookup", None) == (extra if expected == "included" else None)
    assert restored == request
    packed = delivery["original_tokens"] - delivery["compact_saved"]
    tight = run(replace(SETTINGS, s3_total_input_tokens=800 + packed))
    assert tight["input_budget"]["estimated_input_tokens"] == packed
    assert recorded_request_payload(tight) == request
    blocked = run(replace(SETTINGS, s3_total_input_tokens=799 + packed), blocked=True)
    assert "request" not in blocked and len(sent) == 2


def test_factoring_switch_participates_only_in_evidence_first_fingerprint(monkeypatch, tmp_path):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "fixture")
    monkeypatch.setenv("WORKFLOW_S3_EVIDENCE_FACTORING", "false")
    config = tmp_path / "config" / "default.py"
    config.parent.mkdir()
    config.write_text('base_url = "https://offline.invalid"\nmodel = "fixture"\n', encoding="utf-8")
    assert not ModelSettings.from_config(config).s3_evidence_factoring
    for mode in ("legacy", "legacy_table", "evidence_first"):
        cfg = replace(SETTINGS, s3_context_mode=mode)
        first = fingerprint(cfg, "tools")[0]
        second = fingerprint(replace(cfg, s3_evidence_factoring=False), "tools")[0]
        assert (first != second) == (mode == "evidence_first")
