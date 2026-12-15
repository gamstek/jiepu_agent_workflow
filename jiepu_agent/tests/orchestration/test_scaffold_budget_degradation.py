"""S3 full reviews must keep all active branches and stay within the actual wire limit."""

from copy import deepcopy
from dataclasses import replace
import json

import httpx
import pytest

from macfin.orchestration.scaffold.legacy_scaffold_table import recorded_request_payload
from macfin.orchestration.llm.model_client import JsonModelClient, ModelInputBudgetExceeded, ModelSettings
from macfin.orchestration.core.real_nodes import ScaffoldChoice
from macfin.orchestration.core.recovery import fingerprint
from macfin.orchestration.scaffold.scaffold_budget import review_projections
from macfin.orchestration.core.schemas import Stage
from macfin.orchestration.core.workflow import RetryableNodeError


def review(mode, *, background=0, alternatives=0):
    # The confirmed precursor is deliberately not the first one.
    hypotheses = [dict(hypothesis_id="h2", confirmed=False), dict(hypothesis_id="h1", confirmed=True)]
    formulas = [dict(candidate_id="f" + h["hypothesis_id"], precursor_hypothesis_id=h["hypothesis_id"])
                for h in hypotheses]
    peaks = [dict(peak_id=p, mz=str(i + 33), relative_intensity_pct=intensity)
             for i, (p, intensity) in enumerate([("strong", "35"), ("parent", "5"), ("threshold", "1.00"),
                 ("path", "0.05"), ("complement", "0.07"), ("kg", "0.09"), ("counter", "0.01"),
                 ("weak", "0.99"), ("direct", "0.2")])]
    peaks.extend(dict(peak_id=f"noise{i}", mz=f"{i}.03", relative_intensity_pct="0.003") for i in range(background))
    fragments = [dict(candidate_id=h + p["peak_id"], formula_candidate_id="f" + h, peak_id=p["peak_id"],
                      ion_formula="C8H7O2", charge=1, mass_match_tier="strict")
                 for p in peaks for h in ("h1", "h2")]
    edges, observations = [], []

    def add(hid, key, source, target):
        oid = "obs-" + key
        observations.append(dict(observation_id=oid, precursor_hypothesis_id=hid, from_peak_id=source,
                                 to_peak_id=target, delta_da="27.994915", match_status="available"))
        edges.append(dict(candidate_id=key, precursor_hypothesis_id=hid, formula_candidate_id="f" + hid,
                          from_fragment_id=hid + source if source else None, to_fragment_id=hid + target,
                          observation_id=oid, source_kind="fragment" if source else "precursor",
                          loss_formula="CO", exact_mass="27.994915", error_mda="0.22", evidence_refs=["call-1"],
                          assignment_fields=dict(peak_id=target, fragment_candidate_id=hid + target,
                              loss_candidate_id=key, loss_observation_id=oid, region="unknown",
                              explanation_basis="composition_relation")))

    add("h1", "main", "parent", "strong")
    add("h2", "secondary", "parent", "strong")
    add("h2", "path-step", "path", "strong")
    add("h2", "kg-counter", "counter", "kg")
    add("h2", "precursor", None, "direct")
    add("h2", "direct-strong", None, "strong")
    add("h2", "noise-loss", "weak", "strong")
    for index in range(alternatives):
        add("h2", f"alternative-{index:05d}", "parent", "strong")

    coverage = [dict(precursor_hypothesis_id=h, formula_candidate_id="f" + h,
                     peaks=[dict(peak_id="strong", is_strong=True, strict_fragment_ids=[h + "strong"],
                                 strict_loss_ids=[r["candidate_id"] for r in edges if r["to_fragment_id"] == h + "strong"])])
                for h in ("h1", "h2")]
    data = dict(formula_candidates=formulas, peaks=peaks, fragment_formula_candidates=fragments,
                precursor_interpretation=dict(hypotheses=hypotheses),
                complementary_ions=[dict(peak_ids=["complement", "parent"])],
                fragment_relationships=dict(paths=[dict(peak_ids=["path", "strong"], path_id="pid",
                                                          formula_loss_candidate_ids=["path-step"])],
                                            formula_loss_candidates=edges),
                program_rule_execution=dict(checks=[dict(signals=[dict(peak_id="kg", fragment_candidate_id="h2kg",
                                               competing_loss_candidate_ids=["kg-counter"])])]))
    if mode == "legacy_table":
        return data, {}
    required = dict(strong_peak_coverage=coverage, fragments=fragments, observations=observations,
                    strict_relations=edges, peaks=peaks,
                    raw_diagnostic_evidence=[dict(observation_status="available", diagnostic_hits=[dict(peak_id="weak")])])
    data["fragment_relationships"]["formula_loss_candidates"] = edges[:6]
    return data, dict(required_records=required, full_review_reasons=["insufficient_coverage"])


def submit(mode="evidence_first", *, background=0, alternatives=0, blocked=False, previous=(), **settings):
    data, plan = review(mode, background=background, alternatives=alternatives)
    original = deepcopy((data, plan))
    sent, saved = [], []

    def transport(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=dict(choices=[dict(message=dict(content='{"candidates":[]}'))],
                                            usage=dict(prompt_tokens=119999)))

    client = JsonModelClient(ModelSettings("https://offline.invalid", "unused", "fixture", s3_context_mode=mode,
                                         **settings), transport=httpx.MockTransport(transport),
                             persist=lambda: saved.append(len(client.records)))
    client.attempt_id = "test:S3:1"
    client.restore(list(previous))
    try:
        def request():
            client.request(Stage.SCAFFOLD, "review", data, ScaffoldChoice, scaffold_plan=plan)
        if blocked:
            with pytest.raises(ModelInputBudgetExceeded):
                request()
            assert not sent and "request" not in client.last_record
            assert client.last_record["status"] == "input_budget_exceeded"
        else:
            request()
            client.restore(deepcopy(client.records))
            request()
            assert sent == [client.last_record["request"]] and client.last_record["replay_count"] == 1
            cost = client._s3_input_counts(*(m["content"] for m in sent[0]["messages"]))
            budget = client.last_record["input_budget"]
            assert cost["estimated_input_tokens"] == budget["estimated_input_tokens"] <= budget["limit"]
        assert saved and (data, plan) == original
        return client.last_record
    finally:
        client.close()


def test_l1_folds_only_unprotected_peaks_and_charges_the_final_request():
    record = submit(background=1100)
    audit = record["budget_degradation"]
    assert audit["original_estimated_input_tokens"] > audit["limit"] == 120000
    assert audit["selected_level"] == "L1" and len(audit["attempts"]) == 1
    wire = recorded_request_payload(record)
    assert {p["peak_id"] for p in wire["peaks"]} == {"parent", "strong", "threshold", "path", "complement", "kg", "counter"}
    assert len(wire["other_peaks"]) == 1102
    assert ["weak", "40", "0.99"] in wire["other_peaks"]
    required = wire["scaffold_required_records"]
    assert required["raw_diagnostic_evidence"][0]["observation_status"] == "budget_omitted"
    assert "secondary" in record["scaffold_input_scope"]["loss_candidate_ids"]
    assert "h2weak" not in record["scaffold_input_scope"]["fragment_candidate_ids"]
    assert "direct" in record["scaffold_input_scope"]["peak_ids"]
    assert "noise-loss" not in json.dumps(wire)


@pytest.mark.parametrize("mode", ["evidence_first", "legacy_table"])
def test_over_120k_l2_preserves_primary_direct_losses_protected_paths_and_branch_identity(mode):
    record = submit(mode, alternatives=1600)
    audit = record["budget_degradation"]
    assert audit["original_estimated_input_tokens"] > 120000
    assert [a["level"] for a in audit["attempts"]] == ["L1", "L2"]
    assert audit["attempts"][0]["estimated_input_tokens"] > 120000
    assert audit["selected_level"] == "L2" and audit["status"] == "applied"
    wire = recorded_request_payload(record)
    summary = wire["budget_projection"]
    assert summary["primary_precursor_hypothesis_id"] == "h1"
    assert {r["precursor_hypothesis_id"] for r in summary["branches"]} == {"h1", "h2"}
    assert {r["candidate_id"] for r in wire["formula_candidates"]} == {"fh1", "fh2"}
    scope = record["scaffold_input_scope"]
    assert "h1threshold" in scope["fragment_candidate_ids"] and "h2threshold" not in scope["fragment_candidate_ids"]
    assert "h2kg" in scope["fragment_candidate_ids"] and "h2direct" in scope["fragment_candidate_ids"]
    assert set(scope["loss_candidate_ids"]) == {"main", "precursor", "direct-strong", "kg-counter", "path-step"}
    assert "alternative-" not in json.dumps(wire)
    if mode == "evidence_first":
        required = wire["scaffold_required_records"]
        assert all(set(p["strict_loss_ids"]) <= set(scope["loss_candidate_ids"])
                   for b in required["strong_peak_coverage"] for p in b["peaks"])
        assert {r["observation_id"] for r in required["strict_relations"]} == set(scope["loss_observation_ids"])


def test_no_safe_projection_refuses_and_persists_both_steps():
    record = submit(blocked=True, alternatives=50, s3_context_window=8192 + 1)
    audit = record["budget_degradation"]
    assert audit["status"] == "exhausted" and audit["limit"] == 1
    assert [s["level"] for s in audit["attempts"]] == ["L1", "L2"]
    assert audit["estimated_input_tokens"] == record["input_budget"]["estimated_input_tokens"] > 1
    assert "scaffold_input_scope" in record


def test_explicit_table_caps_are_cumulative_even_without_a_tokenizer():
    previous = [dict(stage="S3", attempt_id="previous", usage=dict(prompt_tokens=119500),
                     input_budget=dict(estimated_input_tokens=1000))]
    record = submit("legacy_table", blocked=True, previous=previous)
    assert record["input_budget"]["method"] == "utf8_byte_estimate_for_byte_tokenizers"
    assert record["input_budget"]["remaining_before"] == record["budget_degradation"]["limit"] == 500


def test_same_attempt_timeout_is_charged_before_rebuilding_then_replays_the_smaller_request():
    prior = dict(stage="S3", attempt_id="test:S3:1", status="transport_error",
                 input_budget=dict(estimated_input_tokens=75000))
    record = submit(previous=[prior], alternatives=650)
    assert record["input_budget"]["remaining_before"] == record["budget_degradation"]["limit"] == 45000
    assert record["budget_degradation"]["selected_level"] == "L2"


@pytest.mark.parametrize("mode", ["evidence_first", "legacy_table"])
def test_format_only_repair_inherits_the_projected_assignment_scope(mode):
    replies = iter(['{"candidates":[],,"unresolved":[]}', '{"candidates":[],"unresolved":[]}'])

    def transport(_):
        return httpx.Response(200, json=dict(choices=[dict(message=dict(content=next(replies)))],
                                            usage=dict(prompt_tokens=1000)))

    data, plan = review(mode, alternatives=1600)
    client = JsonModelClient(ModelSettings("https://offline.invalid", "unused", "fixture", s3_context_mode=mode),
                             transport=httpx.MockTransport(transport))
    try:
        client.attempt_id = "test:S3:1"
        with pytest.raises(RetryableNodeError):
            client.request(Stage.SCAFFOLD, "review", data, ScaffoldChoice, scaffold_plan=plan)
        client.attempt_id = "test:S3:2"
        client.request(Stage.SCAFFOLD, "review", data, ScaffoldChoice, scaffold_plan=plan)
        source, repair = client.records
        assert source["budget_degradation"]["selected_level"] == "L2"
        assert repair["format_repair_for"] == source["request_key"] and "budget_degradation" not in repair
        assert repair["scaffold_input_scope"] == source["scaffold_input_scope"]
        assert repair["input_budget"]["remaining_before"] == 119000
    finally:
        client.close()


def test_legacy_table_tries_lossless_dense_rows_before_pruning():
    record = submit("legacy_table", background=420)
    assert record["budget_degradation"]["status"] == "lossless"
    assert recorded_request_payload(record) == review("legacy_table", background=420)[0]


def test_no_dangling_ids_if_an_unfamiliar_extension_references_a_removed_row():
    data, plan = review("evidence_first")
    data["scaffold_required_records"] = plan["required_records"]
    data["future_extension"] = dict(evidence=["h2weak"])
    assert all(view is None and step["reason"] == "unresolved_reference" for view, step in review_projections(data))


def test_explicit_budget_and_tokenizer_participate_in_recovery(tmp_path):
    base = ModelSettings("https://offline.invalid", "unused", "fixture", s3_context_mode="legacy_table")
    token_file = tmp_path / "tokenizer"
    token_file.write_bytes(b"first")
    with_tokenizer = replace(base, s3_tokenizer_file=str(token_file))
    fingerprints = {fingerprint(cfg, "tools")[0] for cfg in (base, with_tokenizer,
                    replace(base, s3_context_window=120000), replace(base, s3_max_input_tokens=50000),
                    replace(base, s3_total_input_tokens=50000))}
    assert len(fingerprints) == 5
    token_file.write_bytes(b"second")
    assert fingerprint(with_tokenizer, "tools")[0] not in fingerprints
