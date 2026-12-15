"""Synthetic relationships test matrix semantics without assigning chemical truth."""

from copy import deepcopy
from dataclasses import replace
import json

import httpx
import pytest

from macfin.orchestration.scaffold.legacy_scaffold_table import (
    pack_scaffold_short_context, recorded_request_payload, unpack_scaffold_short_context,
)
from macfin.orchestration.llm.model_client import JsonModelClient, ModelSettings
from macfin.orchestration.core.recovery import fingerprint
from macfin.orchestration.core.real_nodes import ScaffoldChoice, ScaffoldProposal
from macfin.orchestration.scaffold.scaffold_channel_alignment import check_assignment_channels
from macfin.orchestration.scaffold.scaffold_evidence_matrix import build_candidate_matrix, with_relative_channels
from macfin.orchestration.scaffold.scaffold_evidence_plan import _comparison_packet
from macfin.orchestration.scaffold.scaffold_local_review import review_lookup
from macfin.orchestration.scaffold.scaffold_local_review import LOCAL_REVIEW_TASK, ScaffoldLocalReview
from macfin.orchestration.core.schemas import Stage
from test_scaffold_factoring import SETTINGS, short_packet


BRANCH = dict(formula_candidate_id="f", precursor_hypothesis_id="h")


def fixture():
    candidates = [dict(**BRANCH, subtype=name, family_id="family", status="eligible") for name in "ABC"]
    sources, screen = [], []
    common = dict(peak_id="p1", channel="shared")
    loss = dict(**BRANCH, candidate_id="L", source_kind="precursor", observation_id="o", loss_formula="H2O",
                to_fragment_id="ion", assignment_fields={"peak_id": "p3"})
    for name in "ABC":
        sources.append(dict(**BRANCH, subtype=name, adduct="[M+H]+", diagnostic_hits=[common],
            contrasting_channels=[], missing_peak_applicability=dict(status="recorded", reference_table="table"+name)))
        unit = dict(option_id=name, loss_candidate_id="L", observation_id="o", to_fragment_id="ion", loss_formula="H2O")
        screen.append(dict(formula_candidate_id="f", subtype=name, composition_options=[dict(option_id=name)],
                           direct_unit_loss_matches=[unit, dict(unit)]))
    a, b, c = sources
    a["diagnostic_hits"].append(dict(peak_id="p2", channel="partial"))
    c["diagnostic_hits"].append(dict(peak_id="p2", channel="partial"))
    b["diagnostic_hits"].extend([dict(peak_id="p3", channel="[M-H2O+H]+", compound=compound)
                                 for compound in ("ref1", "ref2")])
    b["diagnostic_hits"].append(dict(peak_id="p4", channel="[M-H2O+H]+"))
    a["contrasting_channels"].append(dict(peak_id="p3", channel="[M-H2O+H]+", source_class="tableB"))
    records = dict(peaks=[dict(peak_id=f"p{i}") for i in range(1, 5)], strict_relations=[loss],
                   rules=[dict(evidence_id="R")], diagnostic_rule_catalog=[], evidence_refs=["screen"],
                   conditions=dict(collision_energy_status="unknown", instrument_status="recorded",
                                   experiment_comparability="unverified"))
    plan = dict(packet=deepcopy(records), required_records=records, full_review_reasons=[],
                bound_sources=sources, candidates=candidates)
    payload = dict(formula_candidates=[dict(candidate_id="f", precursor_hypothesis_id="h")],
                   rules=records["rules"], scaffold_screen=dict(rows=screen, evidence_refs=["screen"]))
    return plan, payload


def test_one_row_per_witness_partial_overlap_and_soft_contrast():
    plan, payload = fixture()
    original = deepcopy((plan, payload))
    group, = build_candidate_matrix(plan, payload)
    assert (plan, payload) == original
    assert group["shared"]["strict_composition_count"] == 1
    assert [(r["kind"], r["support"]) for r in group["shared"]["rows"]] == [
        ("reference", list("ABC")), ("unit_loss", list("ABC"))]
    partial, contrast = group["differences"]
    assert partial["support"] == ["A", "C"] and partial["counter_reference"] == []
    assert contrast["support"] == ["B"] and contrast["counter_reference"] == ["A"]
    assert contrast["applicability"] == "aligned_composition" and contrast["loss_candidate_ids"] == ["L"]
    unknown, = group["pending"]
    assert unknown["applicability"] == "absolute_mz_only" and "support" not in unknown
    assert "collision_energy_status" in group["condition_refs"]
    assert group["indistinguishable_groups"] == []
    assert not any("score" in r or "weight" in r for r in group["differences"])


def test_branch_source_exclusions_and_invisible_relations():
    plan, payload = fixture()
    for name in ("A", "B"):
        foreign = dict(plan["candidates"][0], subtype=name, precursor_hypothesis_id="other")
        plan["candidates"].append(foreign)
    plan["candidates"].extend([dict(plan["candidates"][0], subtype="D", status="hard_conflict"),
                               dict(plan["candidates"][0], subtype="E", status="template_gap"),
                               dict(plan["candidates"][0], subtype="F", family_id="excluded")])
    payload["excluded_families"] = ["excluded"]
    plan["packet"]["strict_relations"] = []
    plan["packet"]["peaks"].pop()
    main, foreign = build_candidate_matrix(plan, payload)
    assert main["subtypes"] == list("ABC")
    assert [r["peak_id"] for r in main["pending"]] == ["p3"]
    assert not any(r.get("loss_candidate_id") or r.get("loss_candidate_ids")
                   for r in main["shared"]["rows"] + main["differences"])
    assert foreign["unverified_sources"] == ["A", "B"]
    assert foreign["indistinguishable_groups"] == [["A", "B"]]
    assert not foreign["differences"] and not foreign["shared"]["rows"]
    payload["allowed_backtrack_families"] = ["none"]
    assert build_candidate_matrix(plan, payload) == []


@pytest.mark.parametrize(("pct", "retained"), [("0.999", False), ("1", True), ("3", True)])
def test_ultraweak_reference_without_independent_support_cannot_split_ties(pct, retained):
    plan, payload = fixture()
    plan["packet"]["peaks"][1]["relative_intensity_pct"] = pct
    rec = plan["required_records"]
    rec["strong_peak_coverage"] = [dict(**BRANCH, peaks=[
        dict(peak_id="p2", is_strong=False), dict(peak_id="p3", is_strong=True)])]
    for source in plan["bound_sources"]:
        source["diagnostic_hits"] = [r for r in source["diagnostic_hits"] if r["peak_id"] != "p3"]
    before = deepcopy(plan)
    group, = build_candidate_matrix(plan, payload)
    assert plan == before
    assert all(type(r["is_strong"]) is bool for r in group["shared"]["rows"] + group["differences"])
    assert group["shared"]["rows"][-1]["is_strong"] is True
    if retained:
        assert [r["peak_id"] for r in group["differences"]] == ["p2"]
        assert group["indistinguishable_groups"] == [["A", "C"]]
    else:
        assert group["weak_reference_only"] == ["p2"]
        assert not group["differences"]
        assert group["indistinguishable_groups"] == [list("ABC")]
    assert [r["peak_id"] for r in group["pending"]] == ["p4"]


def test_weak_reference_survives_a_visible_same_branch_relation_or_a_checked_rule():
    plan, payload = fixture()
    rec = plan["required_records"]
    plan["packet"]["peaks"][1]["relative_intensity_pct"] = ".1"
    plan["packet"]["peaks"][2]["relative_intensity_pct"] = ".2"
    rec["strong_peak_coverage"] = [dict(**BRANCH, peaks=[dict(peak_id=k, is_strong=False) for k in ("p2", "p3")])]
    rule = dict(**BRANCH, rule_key="K", rule_ref="R", status="conditional_support",
                in_scope_subtypes=["A"], supporting_subtypes=["A"], experiment_scope={},
                unverified_conditions=[], signals=[dict(peak_id="p2", fragment_candidate_id="ff")])
    plan["program_rule_execution"] = dict(checks=[rule])
    group, = build_candidate_matrix(plan, payload)
    refs = [r for r in group["differences"] if r["kind"] == "reference"]
    assert [r["peak_id"] for r in refs] == ["p2", "p3"]
    assert all(not r["is_strong"] for r in refs)
    rule["precursor_hypothesis_id"] = "different"
    group, = build_candidate_matrix(plan, payload)
    assert group["weak_reference_only"] == ["p2"]


def relative_fixture():
    plan, payload = fixture()
    a, b, c = plan["bound_sources"]
    a["missing_peak_applicability"].update(rows=[dict(channel="[M-H2O+H]+")],
                                          total_missing_reference_entries=1)
    b["diagnostic_hits"].extend([dict(peak_id="p4", channel="[M-H2O-CO+H]+", compound="ref1")] * 2)
    c["missing_peak_applicability"]["rows"] = [dict(channel="[M-H2O-CO-H]-")]
    rec = plan["required_records"]
    rec["strong_peak_coverage"] = [dict(**BRANCH, peaks=[dict(peak_id="p3", is_strong=True),
                                                       dict(peak_id="p4", is_strong=False)])]
    other = dict(rec["strict_relations"][0], candidate_id="K", loss_formula="CH2O2",
                 assignment_fields={"peak_id": "p4"}, observation_id="v", to_fragment_id="other")
    rec["strict_relations"].extend([other, dict(other, candidate_id="secondary", source_kind="fragment",
                                              loss_formula="H2O"),
                                   dict(other, candidate_id="foreign", precursor_hypothesis_id="another",
                                        loss_formula="H2O")])
    plan["packet"] = deepcopy(rec)
    return plan, payload


def test_relative_context_separates_catalogue_alignment_and_mismatched_absolute_hits():
    plan, payload = relative_fixture()
    original = build_candidate_matrix(plan, payload)
    before = deepcopy((original, plan))
    group, = with_relative_channels(original, plan)
    assert (original, plan) == before
    context = group.pop("relative_channels")
    assert [group] == original
    assert context["losses"] == [
        dict(peak_id="p3", loss_formula="H2O", is_strong=True, listed_by=["A", "B"], loss_candidate_ids=["L"]),
        dict(peak_id="p4", loss_formula="CH2O2", is_strong=False, listed_by=["B"], loss_candidate_ids=["K"])]
    assert context["same_reference"] == [dict(subtype="B", compound="ref1", peak_ids=["p3", "p4"])]
    assert context["mz_only"] == [dict(peak_id="p4", expected="H2O", observed=["CH2O2"])]
    # Reordered, duplicate observations and alternate reference names cannot add votes.
    for row in plan["bound_sources"]:
        row["diagnostic_hits"] = list(reversed(row["diagnostic_hits"])) * 2
    plan["bound_sources"].reverse()
    plan["required_records"]["strict_relations"].reverse()
    assert with_relative_channels(build_candidate_matrix(plan, payload), plan)[0]["relative_channels"] == context


def test_channel_scope_never_invents_multiplets_from_invisible_or_unrelated_peaks():
    plan, payload = relative_fixture()
    def context():
        group, = with_relative_channels(build_candidate_matrix(plan, payload), plan)
        return group.get("relative_channels")
    for hit in plan["bound_sources"][1]["diagnostic_hits"]:
        if hit["peak_id"] == "p4":
            hit["compound"] = "different"
    assert context()["same_reference"] == []
    plan["packet"]["strict_relations"] = plan["packet"]["strict_relations"][:1]
    assert len(context()["losses"]) == 1 and not context()["mz_only"]
    plan["packet"]["peaks"] = plan["packet"]["peaks"][:2]
    assert context() is None
    plan["full_review_reasons"] = ["test"]
    assert len(context()["losses"]) == 2
    a, b, c = plan["bound_sources"]
    a["missing_peak_applicability"]["omitted_count"] = 1
    assert context() is None
    a["missing_peak_applicability"]["status"] = "unavailable"
    assert context()["losses"][0]["listed_by"] == ["B"]
    c["missing_peak_applicability"]["status"] = "unavailable"
    assert context() is None


def test_relative_catalogue_can_separate_tied_columns_without_absolute_hits():
    plan, payload = relative_fixture()
    for row in plan["bound_sources"]:
        row["diagnostic_hits"] = []
    original = build_candidate_matrix(plan, payload)
    assert original[0]["indistinguishable_groups"] == [["A", "B", "C"]]
    group, = with_relative_channels(original, plan)
    assert group["indistinguishable_groups"] == [["B", "C"]]
    assert not group["relative_channels"]["same_reference"]
    assert group["relative_channels"]["losses"][0]["listed_by"] == ["A"]


@pytest.mark.parametrize("adduct,channel", [("[M+H]+", "[M-CO+H]+"), ("[M-H]-", "[M−CO−H]−")])
def test_mislabeled_direct_channel_keeps_composition_and_raw_proposal(adduct, channel):
    plan, _ = relative_fixture()
    plan["bound_sources"][0]["adduct"] = adduct
    loss_id = "floss-123456abcdef"
    for source in (plan["required_records"], plan["packet"]):
        source["strict_relations"][0]["candidate_id"] = loss_id
    proposal = ScaffoldProposal(candidate_id="item", formula_candidate_id="f", family_id="flavonoid",
        subtype="A", evidence_refs=["screen"], peak_assignments=[dict(
            peak_id="p3", fragment_candidate_id="ion", loss_candidate_id=loss_id, loss_observation_id="o",
            explanation_basis="composition_relation", channel=channel)])
    checked, conflicts = check_assignment_channels(proposal, plan)
    conflict, = conflicts
    assert (conflict["channel"], conflict["observed"], conflict["expected"]) == (channel, "H2O", "CO")
    original, = proposal.peak_assignments
    assert original.channel == channel
    assert checked.peak_assignments == (original.model_copy(update={"channel": "composition_relation"}),)
    for changes in [dict(channel=channel.replace("CO", "H2O")), dict(channel="unparsed"),
                    dict(explanation_basis="rule_hypothesis"), dict(loss_observation_id="wrong"),
                    dict(fragment_candidate_id="other"), dict(peak_id="p2")]:
        variant = proposal.model_copy(update={"peak_assignments": (original.model_copy(update=changes),)})
        assert check_assignment_channels(variant, plan) == (variant, [])
    plan["packet"]["strict_relations"].pop(0)
    assert check_assignment_channels(proposal, plan) == (proposal, [])
    plan["full_review_reasons"] = ["test"]
    plan["required_records"]["strict_relations"][0]["source_kind"] = "fragment"
    assert check_assignment_channels(proposal, plan) == (proposal, [])


def test_unavailable_reference_cannot_create_specificity_and_wrong_unit_link_is_ignored():
    plan, payload = fixture()
    plan["bound_sources"][2]["missing_peak_applicability"]["status"] = "unavailable"
    payload["scaffold_screen"]["rows"][2]["direct_unit_loss_matches"][0]["observation_id"] = "other"
    group, = build_candidate_matrix(plan, payload)
    assert group["unverified_sources"] == ["C"]
    assert group["shared"]["rows"][0]["support"] == ["A", "B"]
    assert group["shared"]["rows"][1]["support"] == ["A", "B", "C"]
    payload["scaffold_screen"]["rows"][1]["direct_unit_loss_matches"] = []
    group, = build_candidate_matrix(plan, payload)
    unit, = [row for row in group["differences"] if row["kind"] == "unit_loss"]
    assert unit["support"] == ["A", "C"]
    assert "counter_reference" not in unit


def test_only_bound_rule_exceptions_and_no_support_outside_experiment():
    plan, payload = fixture()
    signal = dict(peak_id="p3", fragment_candidate_id="ion", loss_candidate_id="L")
    check = dict(**BRANCH, rule_key="K", rule_ref="R", status="conditional_support",
                 in_scope_subtypes=["B"], supporting_subtypes=["B"], experiment_scope={"energy": "unknown"},
                 unverified_conditions=["energy"], signals=[dict(signal, competing_loss_candidate_ids=["other"])])
    bindings = [dict(**BRANCH, **signal, channel_id="right")]
    bindings.extend([dict(bindings[0], channel_id="wrong", **changes)
                     for changes in (dict(precursor_hypothesis_id="other"), dict(loss_candidate_id="another"),
                                     dict(fragment_candidate_id="another"))])
    channels = [dict(channel_id=k, rule_key="K", observations=[
        dict(observation_id=k, relation="specificity_counterexample"),
        dict(observation_id="example", relation="reported_examples")]) for k in ("right", "wrong")]
    plan["program_rule_execution"] = dict(checks=[check], channel_evidence=dict(channels=channels, bindings=bindings))
    group, = build_candidate_matrix(plan, payload)
    rule, = [r for r in group["differences"] if r["kind"] == "rule"]
    assert rule["support"] == ["B"] and rule["exception_refs"] == ["right"]
    assert rule["condition_refs"] == ["energy"] and rule["alternative_loss_ids"] == ["other"]
    check["experiment_scope"]["energy"] = "conflict"
    group, = build_candidate_matrix(plan, payload)
    rule, = [r for r in group["pending"] if r["kind"] == "rule"]
    assert rule["support"] == [] and rule["applicability"] == "out_of_scope"


def test_supplement_prefers_difference_over_shared_hit_and_unrelated_ambiguity():
    plan, payload = fixture()
    matrix = build_candidate_matrix(plan, payload)
    target = dict(**BRANCH, subtype="B", support_peak_ids=["p1", "p2", "p3"], retention_anchor_peak_ids=["p1"])
    request = dict(candidates=[dict(formula_candidate_id="f", subtype="A")], candidate_targets=[target],
                   peak_targets=[dict(**BRANCH, peak_id="p4", alternatives=[{}, {}])])
    def lookup(visible):
        return review_lookup(None, {}, payload, dict(peak_ids=visible), request,
                             matrix=matrix, sources=plan["bound_sources"])
    result = lookup(["p1", "p2", "p3", "p4"])
    assert result["query"]["peak_id"] == "p3"
    assert result["query"]["subtypes"] == ["A", "B"]
    assert len(result["scaffolds"][1]["reference_hits"]) == 2
    assert lookup(["p1"]) is None
    target["precursor_hypothesis_id"] = "other"
    assert lookup(["p3"]) is None


def test_sparse_source_pool_round_trips_partial_overlap_and_duplicate_standards():
    rows = []
    hits = [dict(peak_id=f"p{i}", channel="example", compound=str(i), table_mz=i+1,
                 obs_mz=i+1.0, scope="soft reference " * 20) for i in range(10)]
    for n, name in enumerate("ABC"):
        rows.append(dict(**BRANCH, subtype=name, diagnostic_hits=hits[n:]+[hits[-1]],
            contrasting_channels=[dict(h, source_class="other", scope="soft counter") for h in hits[n:]],
            missing_peak_applicability=dict(status="recorded", rows=[])))
    data = dict(short_packet(), candidate_evidence_matrix=[dict(subtypes=list("ABC"))],
                raw_diagnostic_evidence=_comparison_packet(rows))
    packed = pack_scaffold_short_context(data, matrix_sources=rows)
    recipe = packed["scaffold_short_tables"]
    assert "diagnostic_sources" in recipe and "contrast_columns" in recipe
    for _ in range(2):
        assert json.dumps(unpack_scaffold_short_context(packed)) == json.dumps(data)
    changed = deepcopy(rows)
    changed[0]["diagnostic_hits"][0]["table_mz"] = 9
    assert "diagnostic_sources" not in pack_scaffold_short_context(data, matrix_sources=changed)["scaffold_short_tables"]


def test_shared_measurements_restore_before_rebuilding_contrasts():
    data = short_packet()
    hits = [dict(peak_id=p["peak_id"], channel="C", compound=str(i), table_mz=float(p["mz"]),
                 obs_mz=float(p["mz"]), obs_int=12.34567, scope="source " * 12)
            for i, p in enumerate(data["peaks"])]
    for p in data["peaks"]:
        p["relative_intensity_pct"] = "12.34567"
    rows = [dict(**BRANCH, subtype=name, diagnostic_hits=hits[i:],
                 contrasting_channels=[dict(hit, source_class="other") for hit in hits[i:]],
                 missing_peak_applicability=dict(status="recorded", rows=[]))
            for i, name in enumerate("ABC")]
    data.update(candidate_evidence_matrix=[dict(subtypes=list("ABC"))],
                raw_diagnostic_evidence=_comparison_packet(rows))
    wire = pack_scaffold_short_context(data, matrix_sources=rows)
    assert {"source_peak_columns", "contrast_columns"} <= wire["scaffold_short_tables"].keys()
    assert json.dumps(unpack_scaffold_short_context(wire)) == json.dumps(data)


def test_switch_changes_only_evidence_first_recovery(monkeypatch, tmp_path):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "fixture")
    for key in ("WORKFLOW_S3_CONTEXT_MODE", "WORKFLOW_S3_CANDIDATE_MATRIX", "WORKFLOW_S3_RELATIVE_CHANNELS"):
        monkeypatch.delenv(key, raising=False)
    config = tmp_path / "default.py"
    config.write_text('base_url = "https://offline.invalid"\nmodel = "fixture"\n', encoding="utf-8")
    defaults = ModelSettings.from_config(config)
    assert defaults.s3_context_mode == "evidence_first"
    assert defaults.s3_candidate_matrix and defaults.s3_relative_channels
    assert SETTINGS.s3_relative_channels
    monkeypatch.setenv("WORKFLOW_S3_RELATIVE_CHANNELS", "false")
    assert not ModelSettings.from_config(config).s3_relative_channels
    monkeypatch.setenv("WORKFLOW_S3_RELATIVE_CHANNELS", "true")
    assert ModelSettings.from_config(config).s3_relative_channels
    monkeypatch.setenv("WORKFLOW_S3_CANDIDATE_MATRIX", "false")
    assert not ModelSettings.from_config(config).s3_candidate_matrix
    for mode in ("evidence_first", "legacy", "legacy_table"):
        cfg = replace(SETTINGS, s3_context_mode=mode)
        before = fingerprint(cfg, "tools")[0]
        after = fingerprint(replace(cfg, s3_candidate_matrix=False), "tools")[0]
        assert (before != after) == (mode == "evidence_first")
        assert (before != fingerprint(replace(cfg, s3_relative_channels=False), "tools")[0]) == (mode == "evidence_first")
        assert after == fingerprint(replace(cfg, s3_candidate_matrix=False, s3_relative_channels=False), "tools")[0]


def test_local_prompt_requests_only_supported_pending_fields():
    def transport(request):
        prompt = json.loads(request.content)["messages"][0]["content"].split("JSON Schema:")[0]
        assert "pending_candidates" in prompt and "reason" in prompt
        assert "unresolved" not in prompt and "analysis.cautions" not in prompt
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    client = JsonModelClient(SETTINGS, transport=httpx.MockTransport(transport))
    try:
        client.request(Stage.SCAFFOLD, "review", dict(task=LOCAL_REVIEW_TASK), ScaffoldLocalReview)
    finally:
        client.close()


@pytest.mark.parametrize("full", [False, True])
def test_relative_channel_budget_falls_back_to_unchanged_base_matrix(full):
    plan, payload = relative_fixture()
    payload["rules"] = plan["packet"]["rules"] = plan["required_records"]["rules"] = []
    plan["packet"].update(scaffold_candidates=plan["candidates"], raw_diagnostic_evidence=[],
                          fragments=[], observations=[])
    if full:
        plan["full_review_reasons"] = ["test"]
    plan["loss_candidate_ids"] = [r["candidate_id"] for r in plan["packet"]["strict_relations"]]
    plan["candidate_evidence_matrix"] = build_candidate_matrix(plan, payload)

    def call(**changes):
        transport = httpx.MockTransport(lambda request: httpx.Response(200,
            json={"choices": [{"message": {"content": '{"candidates":[]}'}}]}))
        client = JsonModelClient(replace(SETTINGS, **changes), transport=transport)
        try:
            client.request(Stage.SCAFFOLD, "review", payload, ScaffoldChoice, scaffold_plan=plan)
            return client.records[0]
        finally:
            client.close()

    base, rich = call(s3_relative_channels=False), call()
    assert rich["request"] == call(s3_relative_channels=True)["request"]
    assert rich["scaffold_evidence_matrix"]["relative_channels"] == "included"
    assert "listed_by" in rich["request"]["messages"][0]["content"]
    assert rich["scaffold_input_scope"] == base["scaffold_input_scope"]
    before, after = map(recorded_request_payload, (base, rich))
    assert after["candidate_evidence_matrix"][0].pop("relative_channels")["same_reference"]
    assert before == after
    tight = call(s3_total_input_tokens=base["input_budget"]["estimated_input_tokens"])
    assert tight["scaffold_evidence_matrix"]["relative_channels"] == "budget_fallback"
    assert tight["request"] == base["request"]
    assert call(s3_relative_channels=False, s3_candidate_matrix=False)["request"] == call(s3_candidate_matrix=False)["request"]


@pytest.mark.parametrize("full", [False, True])
def test_matrix_is_first_on_both_routes_and_budget_fallback_keeps_original_request(full):
    plan, payload = fixture()
    matrix = build_candidate_matrix(plan, payload)
    def call(settings, with_matrix):
        transport = httpx.MockTransport(lambda request: httpx.Response(200,
            json={"choices": [{"message": {"content": '{"candidates":[]}'}}]}))
        client = JsonModelClient(settings, transport=transport)
        data = short_packet()
        source = dict(packet=data, loss_candidate_ids=[r["candidate_id"] for r in data["strict_relations"]])
        if full:
            source.update(full_review_reasons=["test"], required_records=data)
        if with_matrix:
            source["candidate_evidence_matrix"] = matrix
        try:
            client.attempt_id = "case:S3:1"
            for _ in range(2):
                client.request(Stage.SCAFFOLD, "review", {"rules":[]}, ScaffoldChoice, scaffold_plan=source)
            assert len(client.records) == 1
            return client.records[0]
        finally:
            client.close()
    before = call(SETTINGS, False)
    after = call(SETTINGS, True)
    decoded = recorded_request_payload(after)
    assert next(iter(decoded)) == "candidate_evidence_matrix"
    assert decoded.pop("candidate_evidence_matrix") == matrix
    assert decoded == recorded_request_payload(before)
    assert before["scaffold_input_scope"] == after["scaffold_input_scope"]
    assert call(replace(SETTINGS, s3_candidate_matrix=False), True)["request"] == before["request"]
    cap = before["input_budget"]["estimated_input_tokens"]
    tight = call(replace(SETTINGS, s3_total_input_tokens=cap), True)
    assert tight["request"] == before["request"]
    assert tight["scaffold_evidence_matrix"]["delivery"] == "budget_fallback"
