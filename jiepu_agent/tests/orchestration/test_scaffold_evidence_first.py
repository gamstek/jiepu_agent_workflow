"""Exercise the evidence-first routes through S3 with real deterministic tools."""

from dataclasses import replace
import json
from types import SimpleNamespace

import httpx
import pytest

from macfin.orchestration.spectrum.calculations import library
from macfin.orchestration.scaffold.legacy_scaffold_table import unpack_legacy_context, unpack_scaffold_short_context
from macfin.orchestration.llm.model_client import normalize_scaffold_response_schema
from macfin.orchestration.scaffold.scaffold_local_review import review_lookup
from macfin.orchestration.core import real_nodes
from macfin.orchestration.scaffold.scaffold_evidence_plan import (
    _library_context, _observation_packet, _path_packet, _strict_relation_packet, missing_rule_signal_peaks,
)
from macfin.orchestration.core.schemas import SpectrumInput, Stage
from macfin.orchestration.core.service import WorkflowService
from test_real_integration import SETTINGS
from test_template_fallback import nitrogen_spectrum


P0008_ALTERNATIVES = {
    "floss-2cc701ad6da3", "floss-b320d29de0d9", "floss-0f93453486c5",
    "floss-de77fa0a6653", "floss-417e84ddc86b", "floss-9d98fa500ad9",
}


def test_shared_context_keeps_each_path_observation_and_search_result():
    paths = [dict(path_id="pa1", peak_ids=["p1", "p2"], precursor_hypothesis_id="h1", formula_candidate_ids=["f1"]),
             dict(path_id="pa2", peak_ids=["p2", "p3"], precursor_hypothesis_id="h1", formula_candidate_ids=["f1"])]
    observations = [dict(observation_id="loss1", delta_da="18.0106", precursor_hypothesis_id="h1", tolerance_mda="2"),
                    dict(observation_id="loss2", delta_da="27.9949", precursor_hypothesis_id="h1", tolerance_mda="2")]
    shared_paths = _path_packet(paths)
    shared_observations = _observation_packet(observations)
    assert [dict(shared_paths["path_defaults"], **row) for row in shared_paths["paths"]] == paths
    observation_defaults = {key: value for key, value in shared_observations["observation_defaults"].items() if key != "scope"}
    assert [dict(observation_defaults, **row) for row in shared_observations["observations"]] == observations
    assert _path_packet([paths[0], dict(paths[1], precursor_hypothesis_id="h2")])["paths"][1]["precursor_hypothesis_id"] == "h2"

    sources = [dict(name="local", status="available")]
    aggregate = dict(status="available", sources=sources, matches=[dict(id="ref1")])
    bound = dict(status="no_match", sources=sources, matches=[])
    library = _library_context(dict(search=aggregate, hypothesis_searches=[dict(precursor_hypothesis_id="h1", search=bound)]))
    assert dict(library["search"], sources=library["shared_sources"]) == aggregate
    assert dict(library["hypothesis_searches"][0]["search"], sources=library["shared_sources"]) == bound
    alternative = dict(bound, sources=[dict(name="alternate", status="available")])
    unshared = _library_context(dict(search=aggregate, hypothesis_searches=[dict(precursor_hypothesis_id="h2", search=alternative)]))
    assert "shared_sources" not in unshared
    assert unshared["hypothesis_searches"][0]["search"] == alternative

    relations = [dict(candidate_id="floss1", observation_id="loss1", formula_candidate_id="f1",
                      precursor_hypothesis_id="h1", evidence_refs=["input-1", "call-1"],
                      assignment_fields=dict(peak_id="p2", region="unknown")),
                 dict(candidate_id="floss2", observation_id="loss2", formula_candidate_id="f1",
                      precursor_hypothesis_id="h1", evidence_refs=["input-1", "call-1"],
                      assignment_fields=dict(peak_id="p3", region="unknown"))]
    shared_relations = _strict_relation_packet(relations)
    assert [dict(shared_relations["strict_relation_defaults"], **row)
            for row in shared_relations["strict_relations"]] == relations
    assert _strict_relation_packet([relations[0], dict(relations[1], evidence_refs=["input-2"])])["strict_relations"][1]["evidence_refs"] == ["input-2"]


def flavonoid_spectrum():
    return SpectrumInput.from_peak_pairs(
        spectrum_id="evidence-first-flavonoid", precursor_mz="303.049", declared_adduct="[M+H]+",
        precursor_source="user_declared", pairs=(
            ("285.040", "12"), ("257.045", "18"), ("229.050", "9"), ("179.034", "62"), ("165.018", "33"),
            ("151.039", "100"), ("137.024", "41"), ("123.044", "15"), ("121.029", "47"), ("109.029", "12"),
            ("107.013", "28"), ("95.013", "14"), ("69.034", "8"), ("65.039", "5"), ("51.023", "4")))


class S3Transport:
    def __init__(self, formula, scaffold_reply, *, local_reply=None):
        self.formula = formula
        self.scaffold_reply = scaffold_reply
        self.local_reply = local_reply
        self.scaffold_packets = []
        self.local_packets = []
        self.formula_id = None

    def __call__(self, request):
        body = json.loads(request.content)
        system = body["messages"][0]["content"]
        schema = json.loads(system.rsplit("\nJSON Schema:\n", 1)[1])
        wire = json.loads(body["messages"][-1]["content"])
        if schema["title"] == "FormulaChoice":
            chosen = next(f for f in wire["formula_candidates"] if f["formula"] == self.formula)
            self.formula_id = chosen["candidate_id"]
            assert self.formula_id in wire["eligible_formula_ids"]
            reply = {"active_formula_ids": [self.formula_id]}
        elif schema["title"] == "ScaffoldLocalReview":
            wire = unpack_legacy_context(wire)
            self.local_packets.append(wire)
            reply = self.local_reply(wire) if self.local_reply else {}
        else:
            assert schema["title"] == "ScaffoldChoice"
            wire = unpack_scaffold_short_context(wire)
            self.scaffold_packets.append((wire, system, schema))
            reply = self.scaffold_reply(wire, self.formula_id)
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop",
            "message": {"content": json.dumps(reply)}}],
            "usage": {"prompt_tokens": 1500, "completion_tokens": 150, "total_tokens": 1650}})


@pytest.fixture(autouse=True)
def empty_spectral_library(monkeypatch):
    monkeypatch.setattr(library, "library_sources", lambda: [])


def run_s3(tmp_path, spectrum, model, mode, request_cap, total_cap=None, *, kg_execution=False):
    settings = replace(SETTINGS, s3_context_mode=mode, s3_max_input_tokens=request_cap,
                       s3_total_input_tokens=total_cap if total_cap is not None else request_cap,
                       s3_kg_rule_execution=kg_execution)

    def service():
        return WorkflowService(settings, output_dir=tmp_path, transport=httpx.MockTransport(model),
                               memory_mode="disabled")

    workflow = service()
    workflow.run(spectrum, run_id="evidence-first-fixture", single_step=True)
    for next_stage in ("S1", "S2", "R", "S3"):
        assert workflow.graph_info["next_nodes"] == [next_stage]
        if next_stage == "S3":
            model.card = workflow.latest.facts_result.fact_card
        workflow.client.close()
        workflow = service()
        workflow.resume(single_step=True)
    workflow.client.close()
    (attempt,) = [a for a in workflow.latest.attempt_history if a.stage_id == Stage.SCAFFOLD]
    (call,) = [r for r in workflow.client.records if r["stage"] == "S3" and r["purpose"] != "scaffold_local_review"]
    return attempt, call


def nitrogen_reply(wire, formula_id):
    plain = unpack_legacy_context(wire)
    formula = next(f for f in plain["formula_candidates"] if f["candidate_id"] == formula_id)
    return {"candidates": [{"candidate_id": "sc-N", "formula_candidate_id": formula_id,
        "family_id": "alkaloid", "subtype": "pyridine", "core_formula": "C5H5N",
        "core_smiles": "c1ccncc1", "evidence_refs": formula["evidence_refs"]}]}


def test_uncovered_nitrogen_scope_extends_exact_legacy_table_payload(tmp_path):
    spectrum = nitrogen_spectrum()
    legacy_model = S3Transport("C6H7N", nitrogen_reply)
    tested_model = S3Transport("C6H7N", nitrogen_reply)
    legacy_attempt, legacy_call = run_s3(tmp_path / "legacy", spectrum, legacy_model, "legacy_table", 250000)
    tested_attempt, tested_call = run_s3(tmp_path / "evidence", spectrum, tested_model, "evidence_first", 250000)

    (legacy_wire, _, baseline_schema), = legacy_model.scaffold_packets
    (tested_wire, _, fallback_schema), = tested_model.scaffold_packets
    assert fallback_schema == normalize_scaffold_response_schema(baseline_schema)
    baseline = unpack_legacy_context(legacy_wire)
    fallback = unpack_legacy_context(tested_wire)
    assert fallback.pop("scaffold_required_records")
    assert fallback.pop("scaffold_full_review_reasons") == tested_call["scaffold_evidence_preflight"]["full_review_reasons"]
    assert fallback.pop("scaffold_candidates") == []
    assert fallback == baseline
    assert "scaffold_evidence_preflight" not in legacy_call
    assert tested_call["purpose"] == "stage_analysis"
    assert tested_call["scaffold_evidence_preflight"]["route"] == "legacy_table"
    assert tested_call["scaffold_evidence_preflight"]["full_review_reasons"]
    assert tested_call["scaffold_context_encoding"]["format"] == legacy_call["scaffold_context_encoding"]["format"] == "legacy_table"
    assert tested_call["input_budget"]["estimated_input_tokens"] <= tested_call["input_budget"]["limit"]
    assert tested_attempt.result.candidates == legacy_attempt.result.candidates
    assert tested_attempt.result.peak_audits == legacy_attempt.result.peak_audits
    assert legacy_attempt.result.program_composition_evidence == ()


def test_full_review_does_not_bypass_the_input_budget(tmp_path):
    model = S3Transport("C6H7N", lambda *_: pytest.fail("Full review exceeded its input budget"))
    attempt, call = run_s3(tmp_path, nitrogen_spectrum(), model, "evidence_first", 8000, 12000)

    assert model.scaffold_packets == []
    assert call["scaffold_evidence_preflight"]["route"] == "legacy_table"
    assert call["status"] == "input_budget_exceeded"
    assert "request" not in call
    assert call["input_budget"]["estimated_input_tokens"] > call["input_budget"]["limit"] == 8000
    assert attempt.result.candidates == attempt.result.rejected == ()
    assert attempt.result.template_coverage[0].status == "out_of_scope"


@pytest.mark.parametrize("request_cap,total_cap", [(250, 12000), (8000, 250)])
def test_over_budget_keeps_pending_candidates_without_a_transport_call(tmp_path, request_cap, total_cap):
    model = S3Transport("C15H10O7", lambda *_: pytest.fail("S3 exceeded its input budget"))
    attempt, call = run_s3(tmp_path, flavonoid_spectrum(), model, "evidence_first", request_cap, total_cap)

    assert model.scaffold_packets == []
    assert call["scaffold_evidence_preflight"]["route"] == "evidence_first"
    assert call["status"] == "input_budget_exceeded"
    assert "request" not in call
    assert call["input_budget"]["limit"] == min(request_cap, total_cap)
    assert call["input_budget"]["estimated_input_tokens"] > call["input_budget"]["limit"]
    assert attempt.outcome == "partial"
    assert attempt.result.candidates == ()
    assert attempt.result.rejected == ()
    assert attempt.result.peak_audits == ()
    assert "scaffold_input_budget" in {key for item in attempt.result.unresolved for key in item.missing_evidence}
    assert attempt.result.pending_candidates
    assert all(item.formula_candidate_id == model.formula_id and item.precursor_hypothesis_id
               and item.evidence_refs for item in attempt.result.pending_candidates)
    assert any(item.status == "eligible" for item in attempt.result.pending_candidates)
    by_peak = {group.peak_id: group for group in attempt.result.program_composition_evidence}
    for peak_id, first_loss, count in (("p0006", "floss-1f644d04f570", 5), ("p0011", "floss-5bf405937d23", 10)):
        assert len(by_peak[peak_id].alternatives) == count
        (alternative,) = [entry for entry in by_peak[peak_id].alternatives if entry.source_kind == "precursor"]
        assert alternative.loss_candidate_id == first_loss
        assert alternative.source_kind == "precursor"
        assert alternative.from_peak_id is None
    ambiguous = by_peak["p0008"]
    assert ambiguous.formula_candidate_id == model.formula_id
    assert ambiguous.precursor_hypothesis_id
    assert str(ambiguous.observed_mz) == "123.044"
    assert len(ambiguous.alternatives) == 6
    assert {entry.loss_candidate_id for entry in ambiguous.alternatives} == P0008_ALTERNATIVES
    assert sum(entry.source_kind == "precursor" for entry in ambiguous.alternatives) == 1
    assert sum(entry.source_kind == "fragment" and entry.from_peak_id is not None for entry in ambiguous.alternatives) == 5
    assert all(entry.evidence_refs and entry.observation_id and entry.fragment_candidate_id
               for entry in ambiguous.alternatives)


def test_short_route_posts_bound_coverage_records_and_audits_referenced_assignments(tmp_path):
    selected = {}

    def reply(packet, formula_id):
        candidate = next(c for c in packet["scaffold_candidates"] if c["formula_candidate_id"] == formula_id
                         and c["subtype"] == "flavonol")
        relation = next(r for r in packet["strict_relations"] if r["formula_candidate_id"] == formula_id
                        and r["from_fragment_id"] is None and r["assignment_fields"]["peak_id"] != "p0008")
        assignment = relation["assignment_fields"]
        fragments = {row["candidate_id"]: row for row in packet["fragments"]}
        observations = {row["observation_id"]: row for row in packet["observations"]}
        (coverage,) = packet["strong_peak_coverage"]
        on_peak = next(row for row in coverage["peaks"] if row["peak_id"] == assignment["peak_id"])
        assert coverage["formula_candidate_id"] == candidate["formula_candidate_id"]
        assert coverage["precursor_hypothesis_id"] == candidate["precursor_hypothesis_id"]
        assert on_peak["is_strong"]
        assert relation["candidate_id"] in on_peak["strict_loss_ids"]
        assert fragments[assignment["fragment_candidate_id"]]["peak_id"] == assignment["peak_id"]
        assert observations[assignment["loss_observation_id"]]["to_peak_id"] == assignment["peak_id"]
        assert packet["raw_diagnostic_evidence"]
        assert packet["conditions"]["hard_missing_peak_veto"] is False
        selected.update(assignment)
        return {"candidates": [{"candidate_id": "sc-flavonol", "formula_candidate_id": formula_id,
            "family_id": candidate["family_id"], "subtype": candidate["subtype"],
            "evidence_refs": candidate["evidence_refs"],
            "peak_assignments": [dict(assignment, channel="fixture composition relation")]}]}

    model = S3Transport("C15H10O7", reply)
    attempt, call = run_s3(tmp_path, flavonoid_spectrum(), model, "evidence_first", 250000)

    (_, system, _), = model.scaffold_packets
    assert "程序已读取本轮必查的原始证据" in system
    matrix = call["scaffold_evidence_matrix"]
    assert matrix["delivery"] == "included"
    assert matrix["branches"] == model.scaffold_packets[0][0]["candidate_evidence_matrix"]
    assert matrix["branches"][0]["formula_candidate_id"] == model.formula_id
    assert "flavonol" in matrix["branches"][0]["subtypes"]
    assert "逐项核对" in system
    assert "原版专业分析原文" not in system
    assert call["scaffold_evidence_preflight"]["route"] == "evidence_first"
    assert call["scaffold_evidence_preflight"]["full_review_reasons"] == []
    assert selected["loss_candidate_id"] in call["scaffold_input_scope"]["loss_candidate_ids"]
    (audit,) = attempt.result.peak_audits
    row = next(r for r in audit.rows if r.peak_id == selected["peak_id"])
    assert row.status == "composition_supported"
    assert row.mass_match_tier == "strict"
    assert row.evidence_layers.element_difference.value == "pass"
    assert row.assignment.loss_candidate_id == selected["loss_candidate_id"]
    assert not audit.annotation_errors
    unassigned = next(r for r in audit.rows if r.peak_id == "p0008")
    assert unassigned.is_strong and unassigned.status == "unexplained" and unassigned.assignment is None
    ledger_row = next(entry for entry in attempt.result.program_composition_evidence if entry.peak_id == "p0008")
    assert {entry.loss_candidate_id for entry in ledger_row.alternatives} == P0008_ALTERNATIVES


def test_short_route_keeps_valid_candidate_and_marks_bad_loss_reference_unresolved(tmp_path):
    bound = {}

    def reply(packet, formula_id):
        candidate = next(c for c in packet["scaffold_candidates"] if c["formula_candidate_id"] == formula_id
                         and c["subtype"] == "flavonol")
        relation = next(r for r in packet["strict_relations"] if r["formula_candidate_id"] == formula_id
                        and r["from_fragment_id"] is None and r["assignment_fields"]["peak_id"] != "p0008")
        bound.update(relation["assignment_fields"])
        return {"candidates": [{"candidate_id": "sc-flavonol", "formula_candidate_id": formula_id,
            "family_id": candidate["family_id"], "subtype": candidate["subtype"],
            "evidence_refs": candidate["evidence_refs"], "peak_assignments": [
                dict(peak_id="p0008", channel="unusable", loss_candidate_id="floss-551"),
                dict(bound, channel="fixture composition relation"),
            ]}]}

    model = S3Transport("C15H10O7", reply)
    attempt, call = run_s3(tmp_path, flavonoid_spectrum(), model, "evidence_first", 250000)
    assert call["output_validation_status"] == "valid"
    assert call["scaffold_quarantined_peak_assignments"][0]["original_assignment"]["loss_candidate_id"] == "floss-551"
    assert attempt.result.candidates[0].candidate_id == "sc-flavonol"
    assert any(row.loss_candidate_id == bound["loss_candidate_id"]
               for row in attempt.result.candidates[0].peak_assignments)
    assert any("valid_loss_candidate_id" in item.missing_evidence for item in attempt.result.unresolved)


def test_short_route_does_not_admit_a_real_but_unseen_fragment_id(tmp_path):
    proposed = {}

    def reply(packet, formula_id):
        visible = {fragment["candidate_id"] for fragment in packet["fragments"]}
        peaks = {peak["peak_id"] for peak in packet["peaks"]}
        unseen = next(row for row in model.card.fragment_formula_candidates if row.formula_candidate_id != formula_id
                      and row.peak_id in peaks and row.candidate_id not in visible)
        candidate = next(row for row in packet["scaffold_candidates"] if row["subtype"] == "flavonol")
        shown = next(row["assignment_fields"] for row in packet["strict_relations"]
                     if row["formula_candidate_id"] == formula_id and row["assignment_fields"]["peak_id"] != unseen.peak_id)
        proposed.update(peak_id=unseen.peak_id, fragment_id=unseen.candidate_id, shown_peak_id=shown["peak_id"])
        return {"candidates": [{"candidate_id": "sc-flavonol", "formula_candidate_id": formula_id,
            "family_id": candidate["family_id"], "subtype": candidate["subtype"], "evidence_refs": candidate["evidence_refs"],
            "peak_assignments": [dict(shown, channel="visible composition relation"),
                dict(peak_id=unseen.peak_id, fragment_candidate_id=unseen.candidate_id, channel="unseen binding")]}]}

    model = S3Transport("C15H10O7", reply)
    attempt, call = run_s3(tmp_path, flavonoid_spectrum(), model, "evidence_first", 250000)

    assert call["unseen_scaffold_assignment_refs"] == [{"candidate_id": "sc-flavonol", "peak_id": proposed["peak_id"],
        "references": {"fragment_candidate_id": proposed["fragment_id"]}}]
    (candidate,) = attempt.result.candidates
    (assignment,) = candidate.peak_assignments
    assert assignment.peak_id == proposed["shown_peak_id"]


def test_local_program_review_restores_a_bound_peak_without_counting_it_as_model_use(tmp_path):
    def initial(packet, formula_id):
        candidate = next(row for row in packet["scaffold_candidates"]
                         if row["formula_candidate_id"] == formula_id and row["subtype"] == "flavonol")
        return dict(candidates=[dict(candidate_id="existing", formula_candidate_id=formula_id,
            subtype="flavonol", family_id=candidate["family_id"], evidence_refs=candidate["evidence_refs"])])

    model = S3Transport("C15H10O7", initial)
    attempt, call = run_s3(tmp_path, flavonoid_spectrum(), model, "evidence_first", 250000)

    (candidate,) = attempt.result.candidates
    assert candidate.candidate_id == "existing"
    assert candidate.peak_assignments == ()
    row = next(row for row in attempt.result.peak_audits[0].rows if row.peak_id == "p0008")
    assert row.status == "unexplained" and row.assignment is None
    assignment = row.program_composition_assignment
    group = next(group for group in attempt.result.program_composition_evidence if group.peak_id == "p0008")
    (direct,) = [alternative for alternative in group.alternatives if alternative.source_kind == "precursor"]
    assert assignment.peak_id == "p0008" and assignment.loss_candidate_id == direct.loss_candidate_id
    assert row.evidence_layers.mechanism.value == "unknown"
    assert dict(candidate_id="existing", peak_id="p0008", loss_candidate_id=assignment.loss_candidate_id) in (
        call["scaffold_local_review"]["program_peaks"])


def test_peak_lookup_only_exposes_verified_alternatives_on_the_visible_branch():
    def record(**fields):
        return SimpleNamespace(**fields, model_dump=lambda mode: fields)

    losses = [record(candidate_id=f"l{i}", formula_candidate_id="f", observation_id=f"o{i}",
                     from_fragment_id=None, to_fragment_id=f"i{i}") for i in range(3)]
    card = SimpleNamespace(formula_loss_candidates=losses, neutral_losses=[
        record(observation_id=f"o{i}", precursor_hypothesis_id="h", from_peak_id=None,
               to_peak_id="p") for i in range(3)], fragment_formula_candidates=[
        record(candidate_id=f"i{i}", formula_candidate_id="f", peak_id="p") for i in range(3)])
    payload = dict(formula_candidates=[dict(candidate_id="f", precursor_hypothesis_id="h")])
    target = dict(formula_candidate_id="f", precursor_hypothesis_id="h", peak_id="p", alternatives=[
        dict(loss_candidate_id=f"l{i}", observation_id=f"o{i}", fragment_candidate_id=f"i{i}",
             from_fragment_id=None, from_peak_id=None) for i in (0, 1)])
    request = dict(peak_targets=[target], candidate_targets=[])
    scope = dict(peak_ids=["p"])
    result = review_lookup(card, {}, payload, scope, request)
    assert result["query"]["op"] == "trace_peak"
    assert [r["observation_id"] for r in result["loss_observations"]] == ["o0", "o1"]
    assert [r["candidate_id"] for r in result["fragments"]] == ["i0", "i1"]
    assert review_lookup(card, {}, payload, {}, request) is None
    losses[1].to_fragment_id = "i2"
    assert review_lookup(card, {}, payload, scope, request) is None
    losses[1].to_fragment_id = "i1"
    card.neutral_losses[0].precursor_hypothesis_id = "wrong"
    assert review_lookup(card, {}, payload, scope, request) is None


def test_competitor_lookup_keeps_both_sides_and_all_entries_for_one_visible_peak():
    target = dict(formula_candidate_id="f", precursor_hypothesis_id="h", subtype="B",
                  retention_anchor_peak_ids=["p1"], support_peak_ids=["p2"])
    request = dict(peak_targets=[], candidate_targets=[target], candidates=[dict(formula_candidate_id="f", subtype="A")])
    payload = dict(formula_candidates=[dict(candidate_id="f", precursor_hypothesis_id="h")],
                   scaffold_screen=dict(evidence_refs=["screen"]))
    hit = dict(peak_id="p2", scope="reference only")
    rows = [dict(subtype="B", formula_candidate_id="f", diagnostic_hits=[dict(peak_id="p1"), hit]),
            dict(subtype="A", formula_candidate_id="f", diagnostic_hits=[hit, dict(hit, channel="other")])]
    scope = dict(peak_ids=["p1", "p2"])
    result = review_lookup(None, dict(rows=rows), payload, scope, request)
    assert result["query"]["op"] == "compare_scaffolds" and result["query"]["peak_id"] == "p2"
    assert result["scaffolds"] == [dict(subtype="A", reference_hits=rows[1]["diagnostic_hits"]),
                                    dict(subtype="B", reference_hits=[hit])]
    assert result["evidence_refs"] == ["screen"]
    assert review_lookup(None, dict(rows=[*rows, rows[0]]), payload, scope, request) is None
    rows[1]["precursor_hypothesis_id"] = "other"
    assert review_lookup(None, dict(rows=rows), payload, scope, request) is None


def test_kg_lookup_runs_only_after_the_first_choice_and_can_update_order(tmp_path, monkeypatch):
    calls = []
    comparison = dict(rule_key="DI-3", formula_candidate_id="f1", precursor_hypothesis_id="h1",
        peak_id="p0008", supported_candidate_id="flavone", competing_candidate_id="flavonol", can_promote=True)

    def initial(packet, formula_id):
        calls.append("initial")
        execution = packet["program_rule_execution"]
        assert set(execution["evaluated_rule_ids"]) == {
            "DI-1", "DI-2", "DI-3", "FD-3", "DI-FLAVONOL-165", "DI-BRING-135", "DI-ISOFLAVONE-2CO"}
        assert execution["replaced_rule_sections"]
        assert any("核验结果见 program_rule_execution" in row["excerpt"] for row in packet["rules"])
        visible = {row["candidate_id"] for row in packet["fragments"]}
        assert all(signal["fragment_candidate_id"] in visible for check in execution["checks"] for signal in check["signals"])
        comparison["formula_candidate_id"] = formula_id
        available = {row["subtype"]: row for row in packet["scaffold_candidates"]
                     if row["formula_candidate_id"] == formula_id}
        return {"candidates": [dict(candidate_id=subtype, formula_candidate_id=formula_id,
            family_id=available[subtype]["family_id"], subtype=subtype, evidence_refs=available[subtype]["evidence_refs"])
            for subtype in ("flavonol", "flavone")]}

    def select_targets(execution, plan, candidates):
        assert calls == ["initial"] and candidates[0].subtype == "flavonol"
        return [comparison]

    def lookup(targets):
        calls.append("lookup")
        assert targets == [comparison]
        return [dict(comparison, observations=[{"observation_id": "fixture-exception"},
                                                {"observation_id": "fixture-unreviewed"}])]

    def local_reply(packet):
        calls.append("local")
        assert packet["kg_ranking_evidence"][0]["observations"] == [{"observation_id": "fixture-exception"},
                                                                   {"observation_id": "fixture-unreviewed"}]
        review = dict(rule_key="DI-3", formula_candidate_id=comparison["formula_candidate_id"],
            precursor_hypothesis_id="h1", peak_id="p0008", observation_id="fixture-exception", status="used",
            reason="fixture exception limits the proposed channel")
        return dict(kg_promotion=dict(supported_candidate_id="flavone", rule_key="DI-3",
                                      peak_id="p0008", reason="fixture comparing two ranked candidates"),
                    kg_observation_reviews=[review, dict(review, formula_candidate_id="other-formula"),
                                            dict(review, observation_id="not-sent")])

    monkeypatch.setattr(real_nodes, "rank_kg_targets", select_targets)
    monkeypatch.setattr(real_nodes, "lookup_scaffold_kg", lookup)
    model = S3Transport("C15H10O7", initial, local_reply=local_reply)
    attempt, call = run_s3(tmp_path, flavonoid_spectrum(), model, "evidence_first", 250000, kg_execution=True)
    assert calls == ["initial", "lookup", "local"]
    assert [candidate.subtype for candidate in attempt.result.candidates] == ["flavone", "flavonol"]
    assert call["scaffold_kg_rule_execution"]["ranking_decision"]["applied"] is True
    observation_review = call["scaffold_kg_rule_execution"]["observation_review"]
    assert [entry["observation_id"] for entry in observation_review["reviews"]] == ["fixture-exception"]
    assert [entry["observation_id"] for entry in observation_review["unreviewed"]] == ["fixture-unreviewed"]


def test_local_review_does_not_repeat_complete_first_answer_kg_use(monkeypatch):
    target = dict(rule_key="DI-3", formula_candidate_id="f1", precursor_hypothesis_id="h1", peak_id="p1")
    used = [dict(target, observation_id="exception", status="used")]
    plan = {"program_rule_execution": {}}
    call = {"scaffold_kg_rule_execution": {"first_observation_review": {"reviews": used}}, "scaffold_input_scope": {}}
    nodes = SimpleNamespace(client=SimpleNamespace(persist=lambda: None))
    monkeypatch.setattr(real_nodes, "rank_kg_targets", lambda *_: [dict(target, observation_ids=["exception"])])
    monkeypatch.setattr(real_nodes, "lookup_scaffold_kg", lambda *_: pytest.fail("the same observation was used in the first answer"))

    added = real_nodes.RealNodes._scaffold_local_review(
        nodes, None, call, plan, None, None, None, None, [object()], [], (), [], lambda _: True)

    assert added == ()
    assert call["scaffold_kg_rule_execution"]["lookup_status"] == "resolved_in_first"
    assert call["scaffold_kg_rule_execution"]["post_review_targets"] == []


def test_rule_signal_prefetch_is_bound_to_missing_peak_or_its_strict_relationship():
    plan = {"packet": {"peaks": [{"peak_id": "p1"}], "fragments": [{"candidate_id": "ff1"}]},
            "loss_candidate_ids": ["bound-loss"]}
    execution = {"checks": [
        dict(formula_candidate_id="f1", precursor_hypothesis_id="h1",
             signals=[dict(peak_id="p1", fragment_candidate_id="ff1", loss_candidate_id="bound-loss")]),
        dict(formula_candidate_id="f2", precursor_hypothesis_id="h2",
             signals=[dict(peak_id="p1", fragment_candidate_id="ff1", loss_candidate_id="unseen-loss"),
                      dict(peak_id="weak-peak", fragment_candidate_id="ff2")]),
    ]}
    assert missing_rule_signal_peaks(plan, execution) == {("f2", "h2"): {"p1", "weak-peak"}}
