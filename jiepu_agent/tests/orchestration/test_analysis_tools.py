"""Checks target the failure modes observed in the real server session."""
import pytest

from macfin.orchestration.spectrum.analysis_tools import (
    core_decompositions, evaluate_scaffold, formula_program_checks, fragment_relationships,
    modification_plan_check, peak_assignment_audit, scaffold_screen,
)


def test_half_integer_formula_has_explicit_conditional_failures():
    data=formula_program_checks([dict(candidate_id="f3",formula="C21H12N7O6",ppm_abs="0.62",dbe="19.5"),
        dict(candidate_id="f4",formula="C22H18O11",ppm_abs="0.63",dbe="14")],"[M+H]+","missing_input")
    a,b=data["candidates"]
    assert not a["eligible"] and b["eligible"]
    assert {c["name"] for c in a["checks"] if c["status"]=="fail"}=={"closed_shell_integer_dbe","neutral_nitrogen_rule"}
    assert next(c for c in b["checks"] if c["name"]=="observed_isotope_comparison")["status"]=="unknown"
    radical=formula_program_checks([dict(candidate_id="r",formula="C21H12N7O6",ppm_abs=1,dbe=19.5)],"[M]+","missing_input")
    assert radical["candidates"][0]["eligible"]
    assert radical["candidates"][0]["checks"][1]["status"]=="unknown"


def test_galloyl_modified_flavanol_uses_core_not_whole_molecule_c15():
    rows=core_decompositions("C22H18O11","C15H14O2")
    assert any({m["name"]:m["count"] for m in row["modifications"]}=={"galloyl":1,"hydroxy":5} for row in rows)
    screen=scaffold_screen([dict(candidate_id="f4",formula="C22H18O11")],[],"[M+H]+")
    result=evaluate_scaffold(dict(formula_candidate_id="f4",family_id="flavonoid",subtype="flavan-3-ol"),screen)
    assert result["applicability"]=="applicable" and result["tool_verdict"]=="weak"
    assert result["composition_options"]
    unknown=evaluate_scaffold(dict(formula_candidate_id="f4",family_id="other",subtype="unknown"),screen)
    assert unknown["applicability"]=="needs_review" and unknown["checks"][0]["status"]=="unknown"


def test_whole_formula_as_unidentified_core_does_not_pass_plan():
    result=modification_plan_check("C22H18O11",[],"C22H18O11",["C15H14O2"])
    assert result["matches"] and not result["core_supported"]
    bad=modification_plan_check("C15H10O2",[dict(name="hydroxy",count=2,element_deltas=[dict(element="C",count=1)])],"C17H10O2",["C15H10O2"])
    assert bad["matches"] and bad["modification_checks"][0]["status"]=="fail"


def loss(i,source,target,delta,formula):
    return dict(observation_id=i,from_peak_id=source,to_peak_id=target,delta_da=delta,match_status="available",
                matches=[dict(formula=formula)])


def test_paths_keep_repeated_losses_branches_and_ambiguity():
    losses=[loss("l1",None,"a",28,"CO"),loss("l2","a","b",28,"CO"),
            loss("l3",None,"b",56,"C2O2"),loss("l4","a","c",18,"H2O"),loss("l5","b","c",1,"H")]
    data=fragment_relationships(losses,{"a":100,"b":50,"c":25})
    chain=next(p for p in data["paths"] if p["loss_ids"]==["l1","l2"])
    assert chain["repeated_loss_formulas"]==["CO"]
    assert "a" in data["branch_peak_ids"] and "b" in data["convergence_peak_ids"]
    assert [None,"b"] in data["ambiguous_endpoint_pairs"]


def test_mass_match_does_not_automatically_explain_a_peak():
    kwargs=dict(peaks=[dict(peak_id="p1",mz="139.039",relative_intensity_pct="100")],
        precursor_mz="459.0919",computed_peak_ids=["p1"],
        fragments=[dict(candidate_id="ff1",formula_candidate_id="f1",peak_id="p1",ppm_abs="1",charge=1)],
        paths=[],formula_candidate_id="f1",allowed_rule_ids=["r1"])
    result=peak_assignment_audit(assignments=[],**kwargs)
    assert result["unexplained_strong_peak_ids"]==["p1"]
    assignment=dict(peak_id="p1",fragment_candidate_id="ff1",channel="hypothesis",rule_refs=["r1"])
    result=peak_assignment_audit(assignments=[assignment],**kwargs)
    assert result["rows"][0]["status"]=="proposed" and not result["invalid_assignments"]
    without_charge = {k: v for k, v in kwargs["fragments"][0].items() if k != "charge"}
    missing = peak_assignment_audit(assignments=[assignment], **dict(kwargs, fragments=[without_charge]))
    assert missing["invalid_assignments"] and missing["unexplained_strong_peak_ids"] == ["p1"]
    forged=peak_assignment_audit(assignments=[dict(assignment,fragment_candidate_id="ghost")],**kwargs)
    assert forged["invalid_assignments"] and forged["unexplained_strong_peak_ids"]==["p1"]


def test_peak_path_must_contain_the_claimed_peak():
    result=peak_assignment_audit(peaks=[dict(peak_id="p",mz=139,relative_intensity_pct=100)],precursor_mz=459,
        computed_peak_ids=["p"],fragments=[dict(candidate_id="ff",formula_candidate_id="f",peak_id="p",ppm_abs=1)],
        paths=[dict(path_id="path",peak_ids=[None,"other"])],assignments=[dict(peak_id="p",fragment_candidate_id="ff",
        path_id="path",rule_refs=["r"])],formula_candidate_id="f",allowed_rule_ids=["r"])
    assert result["invalid_assignments"]


def test_core_templates_have_verified_neutral_formulas():
    pytest.importorskip("rdkit")
    from macfin.orchestration.spectrum.analysis_tools import CORE_SMILES,CORE_TEMPLATES
    from macfin.orchestration.spectrum.calculations import validate_structure
    for subtype,smiles in CORE_SMILES.items():
        result=validate_structure(smiles,CORE_TEMPLATES[subtype][1],core_subtype=subtype)
        assert result["formula_match"] and result["core_match"]=="pass",subtype


def test_no_match_can_have_derived_composition_without_overwriting_library_result():
    from macfin.orchestration.spectrum.analysis_tools import formula_loss_candidates
    observation=dict(observation_id="l1",from_peak_id=None,to_peak_id="p",delta_da="170.02131284",tolerance_mda="5",
                     match_status="no_match",matches=[])
    result=formula_loss_candidates([dict(candidate_id="f4",formula="C22H18O11")],
        [dict(candidate_id="ff",formula_candidate_id="f4",peak_id="p",ion_formula="C15H13O6")],[observation],"[M+H]+")
    assert result["rows"][0]["loss_formula"]=="C7H6O5"
    assert result["rows"][0]["error_mda"]<1
    assert result["rows"][0]["library_match_status"]=="no_match"
    assert observation["matches"]==[] and observation["match_status"]=="no_match"


def test_positive_retrieval_excludes_negative_title_and_abbreviated_filename():
    from macfin.orchestration.core.real_nodes import RuleRetriever
    from macfin.orchestration.core.schemas import Stage
    retriever=RuleRetriever()
    retriever.files=[("x/rules/diagnostic-ions-neg.md","# 诊断\ngalloyl galloyl"),
        ("x/rules/gallate.md","# gallate 单元（负离子 ESI）\ngalloyl galloyl"),
        ("x/rules/positive.md","# 正离子规则\ngalloyl")]
    chosen=retriever.retrieve(Stage.MODIFICATION,["galloyl"],"[M+H]+")
    assert len(chosen)==2 and chosen[1][0].reference.endswith("positive.md")


def test_opposite_channel_polarity_is_a_recorded_annotation_error():
    result=peak_assignment_audit(peaks=[dict(peak_id="p",mz=139,relative_intensity_pct=100)],precursor_mz=459,
        computed_peak_ids=["p"],fragments=[dict(candidate_id="ff",formula_candidate_id="f",peak_id="p",ppm_abs=1,charge=1)],
        paths=[],assignments=[dict(peak_id="p",fragment_candidate_id="ff",channel="1,3A-",rule_refs=["r"])],
        formula_candidate_id="f",allowed_rule_ids=["r"])
    assert "极性" in result["invalid_assignments"][0]


def test_observed_loss_and_derived_loss_ids_are_distinct():
    from macfin.orchestration.core.schemas import PeakAssignment
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        PeakAssignment(peak_id="p",channel="CO loss",loss_candidate_id="loss3")
    assert PeakAssignment(peak_id="p",channel="CO loss",loss_observation_id="loss3").loss_observation_id=="loss3"


def test_modification_limits_and_duplicate_elements_are_not_silently_accepted():
    over=modification_plan_check("C15H10O2",[dict(name="hydroxy",count=13,element_deltas=[dict(element="O",count=1)])],
                                 "C15H10O15",["C15H10O2"])
    assert over["matches"] and over["modification_checks"][0]["status"]=="fail"
    duplicate=modification_plan_check("C15H10O2",[dict(name="hydroxy",count=1,element_deltas=[dict(element="O",count=1),dict(element="O",count=1)])],
                                      "C15H10O4",["C15H10O2"])
    assert duplicate["matches"] and duplicate["modification_checks"][0]["status"]=="fail"
