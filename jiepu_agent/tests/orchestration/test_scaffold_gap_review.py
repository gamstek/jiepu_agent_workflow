"""Local ranking-gap hydration stays attached to the exact original witness."""

from types import SimpleNamespace

import pytest

from macfin.orchestration.scaffold.scaffold_gap_review import hydrate_scaffold_ranking_gaps


def test_hydrates_comparable_source_without_removing_other_repair_reason():
    plan, ledger = gap_fixture()
    plan["full_review_reasons"].append("candidate_reference_repair")
    revised = hydrate_scaffold_ranking_gaps(plan, ledger)
    assert revised["full_review_reasons"] == ["candidate_reference_repair"]
    assert plan["full_review_reasons"][0] == "material_rival_diagnostic_source_unavailable"
    review = revised["ranking_gap_review"]
    assert revised["packet"]["ranking_gap_review"] == revised["required_records"]["ranking_gap_review"] == review
    (comparison,) = review["comparisons"]
    assert comparison["status"] == "local_source_available"
    (witness,) = comparison["witnesses"]
    assert witness["observation_id"] == "o" and witness["applicable_channel_ids"] == ["c"]


@pytest.mark.parametrize("uncertainty", ["experiment", "caps", "second_witness", "missing_channel"])
def test_preserves_original_fallback_when_local_source_or_witness_is_unverified(uncertainty):
    plan, ledger = gap_fixture()
    check = plan["program_rule_execution"]["checks"][0]
    if uncertainty == "experiment":
        check["experiment_scope"]["activation"] = "unknown"
    if uncertainty == "caps":
        check["unverified_conditions"] = ["subtype_specificity"]
    if uncertainty == "second_witness":
        plan["ranking_gaps"][0]["witnesses"].append(dict(peak_id="p", observation_id="o-not-proof"))
    if uncertainty == "missing_channel":
        plan["program_rule_execution"]["channel_evidence"]["channels"].clear()
    actual = hydrate_scaffold_ranking_gaps(plan, ledger)
    assert actual["full_review_reasons"] == plan["full_review_reasons"]
    assert actual["ranking_gap_review"]["comparisons"][0]["status"] == "source_still_unverified"


def gap_fixture():
    reason = "material_rival_diagnostic_source_unavailable"
    witness = dict(peak_id="p", loss_candidate_id="loss", observation_id="o", source_kind="precursor")
    branch = dict(formula_candidate_id="f", precursor_hypothesis_id="h")
    check = dict(branch, rule_key="r", rule_ref="reference", status="conditional_support",
                 supporting_subtypes=["flavone"], unverified_conditions=[], experiment_scope={"activation": "match"},
                 signals=[dict(peak_id="p", fragment_candidate_id="frag", loss_candidate_id="loss")])
    execution = dict(checks=[check], channel_evidence=dict(
        channels=[dict(channel_id="c", rule_key="r", observations=[dict(observation_id="standard")])],
        bindings=[dict(branch, channel_id="c", peak_id="p", fragment_candidate_id="frag", loss_candidate_id="loss")]))
    plan = dict(ranking_gaps=[dict(branch, subtype="flavone", reason=reason, witnesses=[witness])],
                full_review_reasons=[reason], packet={"rules": [{"evidence_id": "reference"}]},
                required_records={}, program_rule_execution=execution)
    relation = SimpleNamespace(loss_candidate_id="loss", observation_id="o", fragment_candidate_id="frag",
                               source_kind="precursor")
    group = SimpleNamespace(**branch, peak_id="p", alternatives=[relation])
    return plan, (group,)
