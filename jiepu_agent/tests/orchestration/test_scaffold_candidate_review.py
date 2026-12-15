import pytest

from macfin.orchestration.scaffold.scaffold_candidate_review import scaffold_candidate_review


def _case():
    scope = {"reviewed_pairs": [["f1", "flavanone"], ["f1", "isoflavone"]]}
    branch = dict(formula_candidate_id="f1", precursor_hypothesis_id="h1")
    candidates = [
        dict(branch, subtype=subtype, family_id="flavonoid", status="eligible", core_formula="C15H12O2",
             evidence_refs=["call-formula", "call-screen"])
        for subtype in ("flavanone", "chalcone", "isoflavone", "flavanonol")
    ]
    observed = {"flavanone": [{"peak_id": "p1", "evidence_tier": "reference"}],
                "isoflavone": [{"peak_id": "p2", "evidence_tier": "weak_reference"}]}
    comparables = [
        dict(branch, subtype=subtype, adduct="[M+H]+", diagnostic_hits=observed.get(subtype, []),
             contrasting_channels=[], missing_peak_applicability={"status": "recorded" if subtype in observed else "unavailable"})
        for subtype in ("flavanone", "chalcone", "isoflavone", "flavanonol")
    ]
    records = dict(evidence_refs=["call-screen"], raw_diagnostic_evidence=comparables,
                   peaks=[{"peak_id": "p1"}, {"peak_id": "p2"}],
                   fragments=[dict(branch, ppm_abs=2, candidate_id=f"ff{i}", peak_id=f"p{i}") for i in (1, 2)],
                   strict_relations=[])
    plan = dict(candidates=candidates, required_records=records)
    rule = dict(evidence_id="rule-pmf", source="skills/flavonoid-pmf-msms/rules/pmf-chalcone-rda.md",
                excerpt="规则 CR-3 适用限制")
    payload = dict(allowed_evidence_ids=["rule-pmf", "call-formula", "call-screen"],
                   formula_candidates=[dict(candidate_id="f1", precursor_hypothesis_id="h1", formula="C15H12O4")], rules=[rule])
    options = [{"option_id": "bound"}]
    screen = {"rows": [dict(c, composition_options=options) for c in candidates]}
    return plan, payload, screen, candidates, scope


def test_review_only_observed_candidates_and_explicit_ambiguity():
    plan, payload, screen, candidates, scope = _case()
    review = scaffold_candidate_review(plan, payload, screen, candidates[:1], scope)
    assert {row["subtype"]: row["support_peak_ids"] for row in review} == {
        "isoflavone": ["p2"], "chalcone": ["p1"],
    }
    ambiguity, direct = review
    assert direct["observed_support"][0]["channel_observation"]["evidence_tier"] == "weak_reference"
    assert ambiguity["support_evidence_refs"] == ["rule-pmf", "call-screen"]
    assert ambiguity["composition_options"] == [{"option_id": "bound"}]
    assert ambiguity["formula"] == "C15H12O4"
    assert ambiguity["retention_anchor_peak_ids"] == ["p1"]


def test_ambiguity_requires_rule_and_observation_bound_to_the_same_formula():
    plan, payload, screen, candidates, scope = _case()
    payload["allowed_evidence_ids"].remove("rule-pmf")
    plan["required_records"]["fragments"][1]["formula_candidate_id"] = "f2"
    assert scaffold_candidate_review(plan, payload, screen, candidates[:1], scope) == []


def test_linked_channel_step_does_not_fix_the_parent_loss_or_make_shared_loss_an_anchor():
    plan, payload, screen, candidates, scope = _case()
    branch = dict(formula_candidate_id="f1", precursor_hypothesis_id="h1")
    records = plan["required_records"]
    rows = records["raw_diagnostic_evidence"]
    rows[0]["missing_peak_applicability"]["reference_table"] = "flavonol"
    rows[2]["missing_peak_applicability"]["reference_table"] = "isoflavone"
    for i in (2, 3, 4):
        records["peaks"].append(dict(peak_id=f"test{i}", relative_intensity_pct=str(i * 5)))
        records["fragments"].append(dict(branch, peak_id=f"test{i}", candidate_id=f"test_ff{i}", ppm_abs=2))
    rows[2]["diagnostic_hits"] = [
        dict(peak_id="test2", channel="[M-CH3+H]+", compound="RefA", evidence_tier="weak_reference"),
        dict(peak_id="test3", channel="[M-CH3-CO+H]+", compound="RefA", evidence_tier="weak_reference"),
    ]
    records["strict_relations"] = [
        dict(branch, source_kind="precursor", to_fragment_id=f"test_ff{i}", candidate_id=f"loss{i}",
             loss_formula=formula, assignment_fields={"peak_id":f"test{i}"}, observation_id=f"obs{i}",
             evidence_refs=["call-screen"], error_mda=0.2)
        for i, formula in ((2, "C2H5O2"), (3, "C3H5O3"), (4, "CH3"))
    ]
    records["strict_relations"].append(dict(branch, source_kind="fragment", from_fragment_id="test_ff2",
        to_fragment_id="test_ff3", candidate_id="stepCO", loss_formula="CO", observation_id="stepobs",
        evidence_refs=["call-screen"], error_mda=0.2))
    records["diagnostic_rule_catalog"] = [dict(branch, peak_id="test3", fragment_candidate_id="test_ff3",
        rule_ref="call-screen", rule_key="DI-1", subtypes=["isoflavone", "flavanone"])]
    review = scaffold_candidate_review(plan, payload, screen, candidates[:1], scope)
    target = next(row for row in review if row["subtype"] == "isoflavone")
    assert [row["channel_binding"] for row in target["observed_support"]] == ["absolute_reference_only"] * 2
    (step,) = target["verified_fragment_steps"]
    assert step["loss_candidate_id"] == "stepCO"
    (relative,) = target["aligned_precursor_channels"]
    assert relative["peak"]["peak_id"] == "test4"
    assert "flavanone" in relative["other_subtypes_with_same_reference_loss"]
    assert target["rule_ion_matches"][0]["subtypes"] == ["isoflavone", "flavanone"]
    assert not target["retention_anchor_peak_ids"]


def _direct_loss_case(subtype, loss_formula):
    plan, payload, screen, candidates, scope = _case()
    branch = dict(formula_candidate_id="f1", precursor_hypothesis_id="h1")
    records = plan["required_records"]
    rows = records["raw_diagnostic_evidence"]
    source = rows[2]
    candidates[2]["subtype"] = screen["rows"][2]["subtype"] = source["subtype"] = subtype
    for row, table in zip(rows, ("flavanone", "flavone", subtype, "flavanonol"), strict=True):
        row["missing_peak_applicability"].update(status="recorded", reference_table=table)
    source["diagnostic_hits"] = []
    records["peaks"][1]["relative_intensity_pct"] = "7"
    records["strict_relations"].append(dict(branch, source_kind="precursor", to_fragment_id="ff2", candidate_id="direct",
        loss_formula=loss_formula, observation_id="obs2", evidence_refs=["call-screen"], error_mda=0.2,
        assignment_fields={"peak_id": "p2"}))
    return plan, payload, screen, candidates, scope


def test_local_lookup_does_not_reintroduce_a_filtered_methyl_loss_from_the_static_catalogue():
    plan, payload, screen, candidates, scope = _direct_loss_case("isoflavone", "CH3")
    def targets():
        return {r["subtype"] for r in scaffold_candidate_review(plan, payload, screen, candidates[:1], scope)}

    assert "isoflavone" in targets()
    plan["bound_sources"] = [dict(candidates[2], composition_inapplicable={
        "missing_reference_entries": [dict(channel="[M-CH3+H]+")]})]
    assert "isoflavone" not in targets()


@pytest.mark.parametrize(("subtype", "loss_formula"), [("isoflavone", "C2O2"), ("flavanol", "C2H2O")])
def test_scoped_precursor_match_can_be_reviewed_without_absolute_reference_hit(subtype, loss_formula):
    plan, payload, screen, candidates, scope = _direct_loss_case(subtype, loss_formula)
    target = next(row for row in scaffold_candidate_review(plan, payload, screen, candidates[:1], scope)
                  if row["subtype"] == subtype)
    assert target["observed_support"] == []
    assert target["unverified_comparison_subtypes"] == []
    assert target["retention_anchor_peak_ids"] == ["p2"]
    assert target["aligned_precursor_channels"][0]["loss_candidate_id"] == "direct"
    assert target["retention_anchors"] == [
        {"peak_id": "p2", "kind": "aligned_precursor_channel", "evidence_refs": ["call-screen"],
         "loss_candidate_id": "direct"},
    ]


@pytest.mark.parametrize("gap", ["unavailable_source", "missing_table", "unsupported_adduct"])
def test_precursor_match_with_rival_comparison_gap_stays_pending(gap):
    plan, payload, screen, candidates, scope = _direct_loss_case("flavanol", "C2H2O")
    rival = plan["required_records"]["raw_diagnostic_evidence"][3]
    if gap == "unavailable_source":
        rival["missing_peak_applicability"]["status"] = "unavailable"
    elif gap == "missing_table":
        del rival["missing_peak_applicability"]["reference_table"]
    else:
        rival["adduct"] = "[M+Na]+"
    target = next(row for row in scaffold_candidate_review(plan, payload, screen, candidates[:1], scope)
                  if row["subtype"] == "flavanol")
    assert target["unverified_comparison_subtypes"] == ["flavanonol"]
    assert target["aligned_precursor_channels"][0]["loss_candidate_id"] == "direct"
    assert target["retention_anchor_peak_ids"] == []


@pytest.mark.parametrize(("index", "channel"), [(2, "1,3A+"), (3, "0,2A+")])
def test_absolute_ring_reference_is_visible_without_becoming_an_anchor(index, channel):
    plan, payload, screen, candidates, scope = _case()
    source = plan["required_records"]["raw_diagnostic_evidence"][index]
    source["diagnostic_hits"] = [dict(peak_id="p2", channel=channel, compound="Reference",
                                     evidence_tier="weak_reference")]
    target = next(row for row in scaffold_candidate_review(plan, payload, screen, candidates[:1], scope)
                  if row["subtype"] == source["subtype"])
    (observation,) = target["observed_support"]
    assert observation["channel_observation"]["channel"] == channel
    assert observation["channel_binding"] == "not_a_precursor_loss"
    assert target["retention_anchor_peak_ids"] == []


@pytest.mark.parametrize("rule_scope", [("isoflavone",), ("isoflavone", "flavanone")])
def test_rule_anchor_uses_declared_positive_scope_with_table_gaps(rule_scope):
    plan, payload, screen, candidates, scope = _case()
    records = plan["required_records"]
    branch = dict(formula_candidate_id="f1", precursor_hypothesis_id="h1")
    payload["allowed_evidence_ids"].append("rule-ion")
    payload["rules"].append(dict(evidence_id="rule-ion", source="skills/diagnostic-ions.md", excerpt="Scoped ion rule"))
    records["fragments"][1].update(ion_formula="C8H5O4", charge=1)
    records["diagnostic_rule_catalog"] = [dict(branch, peak_id="p2", fragment_candidate_id="ff2",
        ion_formula="C8H5O4", charge=1, rule_ref="rule-ion", rule_key="scoped-test", subtypes=list(rule_scope))]
    target = next(row for row in scaffold_candidate_review(plan, payload, screen, candidates[:1], scope)
                  if row["subtype"] == "isoflavone")
    assert target["unverified_comparison_subtypes"]
    assert target["rule_ion_matches"][0]["subtypes"] == list(rule_scope)
    if len(rule_scope) == 1:
        assert target["retention_anchor_peak_ids"] == ["p2"]
        assert any(anchor["peak_id"] == "p2" and anchor["kind"] == "rule_ion"
                   and "rule-ion" in anchor["evidence_refs"] for anchor in target["retention_anchors"])
    else:
        assert target["retention_anchor_peak_ids"] == []
