"""Single-precursor stress case with no weak peaks or secondary branches to omit."""
from copy import deepcopy
import json

import httpx
import pytest

from macfin.orchestration.scaffold.legacy_scaffold_table import recorded_request_payload, unpack_legacy_context
from macfin.orchestration.llm.model_client import JsonModelClient, ModelInputBudgetExceeded, ModelSettings
from macfin.orchestration.core.real_nodes import ScaffoldChoice
from macfin.orchestration.core.schemas import Stage


def spectrum():
    fragments, peaks, edges, observations = [], [], [], []
    for n in range(56):
        peak = f"p{n+1:04d}"
        fragment = f"ff{n}"
        peaks.append(dict(peak_id=peak, mz=str(800 - 12 * n), relative_intensity_pct="14"))
        fragments.append(dict(candidate_id=fragment, formula_candidate_id="f", peak_id=peak, mass_match_tier="strict"))
        for source in range(-1, n):
            i = len(edges) + 1
            oid, key = f"loss{i}", f"floss-{i:012x}"
            status = "available" if i % 7 == 0 else "no_match"
            observations.append(dict(observation_id=oid, precursor_hypothesis_id="h",
                                     from_peak_id=peaks[source]["peak_id"] if source >= 0 else None,
                                     to_peak_id=peak, delta_da=str(12.0 * (n - source)), tolerance_mda="5",
                                     match_status=status, evidence_refs=["call-0002"]))
            edges.append(dict(candidate_id=key, observation_id=oid, formula_candidate_id="f",
                              from_fragment_id=f"ff{source}" if source >= 0 else None,
                              to_fragment_id=fragment, loss_formula=f"C{n-source}", exact_mass=str(12.0 * (n-source)),
                              error_mda="0.000" if i == 6 else "0.0", library_match_status=status,
                              evidence_refs=["call-0003"], precursor_hypothesis_id="h",
                              source_kind="fragment" if source >= 0 else "precursor",
                              assignment_fields=dict(peak_id=peak, fragment_candidate_id=fragment, loss_candidate_id=key,
                                  loss_observation_id=oid, explanation_basis="composition_relation", region="unknown")))
    hit = dict(channel="A", compound="reference", peak_id="p0001", table_mz=800.0)
    option = dict(core_formula="core", modifications=[dict(name="hydroxy", count=2,
                  element_deltas=[dict(element="O", count=1)])], option_id="opt")
    row = dict(core_formula="core", composition_options=[option], diagnostic_hits=[hit], weak_diagnostic_hits=[])
    formula = dict(strong_matched_peak_ids=["p0001", "p0002", "p0003", "p0007", "p0009"])
    data = dict(formula_candidates=[dict(candidate_id="f", precursor_hypothesis_id="h")],
                peaks=peaks, fragment_formula_candidates=fragments, scaffold_screen=dict(rows=[row]),
                fact_card=dict(fragment_summary=dict(by_formula=[formula])))
    records = dict(strict_relations=edges, observations=observations,
                   raw_diagnostic_evidence=[dict(diagnostic_hits=[hit], contrasting_channels=[])] * 2)
    return data, dict(full_review_reasons=["template_gap"], required_records=records)


def test_single_branch_review_restores_every_field_before_accepting_and_reuses_saved_response():
    sent = []

    def send(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=dict(choices=[dict(message=dict(content='{"candidates":[]}'))]))

    data, plan = spectrum()
    expected = deepcopy((data, plan))
    client = JsonModelClient(ModelSettings("https://offline.invalid", "mock", "mock"),
                             transport=httpx.MockTransport(send))
    client.attempt_id = "dense:S3:1"
    try:
        for _ in range(2):
            client.request(Stage.SCAFFOLD, "review", data, ScaffoldChoice, scaffold_plan=plan)
        record = client.last_record
        assert len(sent) == 1 and record["replay_count"] == 1
        audit = record["budget_degradation"]
        assert audit["status"] == "lossless" and audit["attempts"] == []
        assert audit["original_estimated_input_tokens"] > 120000 >= audit["estimated_input_tokens"]
        assert record["scaffold_context_encoding"]["joined_edges"]["round_trip_verified"]
        actual = recorded_request_payload(record)
        assert actual["scaffold_required_records"] == plan["required_records"]
        assert all(actual[k] == v for k, v in data.items()) and (data, plan) == expected
        wire = json.loads(sent[0]["messages"][1]["content"])
        edges = wire["$scaffold_review"]["context"]["scaffold_required_records"]["strict_relations"]
        edges[0][2][0][3] = -1
        with pytest.raises(ValueError, match="Invalid S3 edge"):
            unpack_legacy_context(wire)
    finally:
        client.close()


@pytest.mark.parametrize("change", ["mismatched_delta", "duplicate_observation", "unfamiliar_column"])
def test_ambiguous_or_changed_data_cannot_be_silently_reconstructed(change):
    data, plan = spectrum()
    required = plan["required_records"]
    if change == "mismatched_delta":
        required["observations"][2]["delta_da"] = "12.001"
    elif change == "duplicate_observation":
        required["observations"][2]["observation_id"] = "loss1"
    else:
        required["observations"][2]["unseen_field"] = "retain"
    client = JsonModelClient(ModelSettings("https://offline.invalid", "mock", "mock"),
                             transport=httpx.MockTransport(lambda _: pytest.fail("unexpected send")))
    try:
        with pytest.raises(ModelInputBudgetExceeded):
            client.request(Stage.SCAFFOLD, "review", data, ScaffoldChoice, scaffold_plan=plan)
        assert client.records[-1]["budget_degradation"]["status"] == "exhausted"
    finally:
        client.close()
