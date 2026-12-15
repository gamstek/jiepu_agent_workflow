"""Regression for ambiguous parentmass; no network, history answers or relaxed gates."""
import copy
import json
from decimal import Decimal

import httpx
import pytest
from pydantic import ValidationError

from macfin.orchestration.spectrum.analysis_tools import formula_program_checks, formula_loss_candidates, fragment_relationships
from macfin.orchestration.spectrum.calculations import FactCardBuilder,ToolRunner
from macfin.orchestration.spectrum.input_parser import parse_spectrum
from macfin.orchestration.spectrum.peak_evidence import composition_relation_check
from macfin.orchestration.spectrum.precursors import formula_precursor
from macfin.orchestration.core.schemas import FactCard
from macfin.orchestration.llm.shared_context import compact_fact_card
from macfin.orchestration.core.state import WorkflowState
from macfin.orchestration.core.service import precursor_report_lines
from macfin.web.workflow_records import record_review
from test_real_integration import service

SPECTRUM = """>compound ambiguous-mass-regression
>parentmass 286.04773804
>ionization [M+H]+
>ms2peaks
89.0380 0.158158
117.0340 0.126126
135.0440 0.232232
153.0180 1.000000
161.0230 0.146146
287.0530 0.135135
288.0560 0.031031
"""


def build(text=SPECTRUM,**kwargs):
    source=parse_spectrum(text,spectrum_id="test")
    state=WorkflowState.from_spectrum(run_id="mass",spectrum=source).validated_update(current_attempt_id="mass:S1:1")
    runner=ToolRunner()
    result=FactCardBuilder(runner,**kwargs)(state)
    return state,result.fact_card,runner


def checks(card):
    return formula_program_checks([f.model_dump(mode="json") for f in card.formula_candidates],card.spectrum.declared_adduct,
        "missing_input",precursor_mz=card.spectrum.precursor_mz,peaks=[p.model_dump(mode="json") for p in card.spectrum.peaks],
        fragment_support=compact_fact_card(card)["fragment_summary"]["by_formula"],
        precursor_hypotheses=[h.model_dump(mode="json") for h in card.precursor_hypotheses])


def test_ambiguous_mass_preserves_raw_input_and_recovers_eligible_formula():
    state,card,runner=build()
    assert card.spectrum==state.spectrum and card.spectrum.raw_text==SPECTRUM
    assert card.spectrum.precursor_mz==Decimal("286.04773804")
    assert [(h.hypothesis_id,h.mass_convention,h.confirmed) for h in card.precursor_hypotheses]==[
        ("h1","ion_mz",False),("h2","neutral_mass",False)]
    formula=next(f for f in card.formula_candidates if f.formula=="C15H10O6")
    assert formula.precursor_hypothesis_id=="h2" and formula.dbe==11
    assert formula_precursor(card,formula.candidate_id).mz==Decimal("287.055014492")
    result=checks(card)
    assert next(r for r in result["candidates"] if r["candidate_id"]==formula.candidate_id)["eligible"]
    summary={h["hypothesis_id"]:h for h in result["hypothesis_comparison"]}
    assert "p0004" in summary["h1"]["strong_matched_peak_ids"]
    assert "p0004" in summary["h1"]["expanded_strong_matched_peak_ids"]
    assert "p0004" not in summary["h1"]["strict_strong_matched_peak_ids"]
    assert "p0004" in summary["h2"]["strict_strong_matched_peak_ids"]
    assert not result["input_consistency"]["automatic_correction"]
    assert FactCard.model_validate_json(card.model_dump_json())==card
    assert len(card.formula_searches)==2
    assert sum(r["tool"]=="enumerate_formulas" for r in runner.records)==2


@pytest.mark.parametrize("convention",["ion_mz","neutral_mass"])
def test_explicit_mass_convention_runs_one_search(convention):
    _,card,runner=build(SPECTRUM.replace(">ms2peaks",f">mass_convention {convention}\n>ms2peaks"))
    assert len(card.precursor_hypotheses)==1
    assert card.precursor_hypotheses[0].mass_convention==convention
    assert sum(r["tool"]=="enumerate_formulas" for r in runner.records)==1
    assert any(f.formula=="C15H10O6" for f in card.formula_candidates)==(convention=="neutral_mass")


def test_mgf_pepmass_stays_ion_mz_and_unsupported_conventions_fail():
    _,card,runner=build("BEGIN IONS\nPEPMASS=287.055014492\nIONIZATION=[M+H]+\n153.0180 100\nEND IONS")
    assert card.spectrum.mass_field=="PEPMASS" and card.spectrum.mass_convention=="ion_mz"
    assert len(card.precursor_hypotheses)==1
    assert any(f.formula=="C15H10O6" for f in card.formula_candidates)
    with pytest.raises(ValueError,match="MGF PEPMASS"):
        build("BEGIN IONS\nPEPMASS=286.04773804\nMASS_CONVENTION=neutral_mass\nIONIZATION=[M+H]+\n153.0180 100\nEND IONS")
    with pytest.raises(ValidationError):
        parse_spectrum(SPECTRUM.replace(">ms2peaks",">mass_convention execute-code\n>ms2peaks"),spectrum_id="bad")


def test_per_hypothesis_budgets_and_computation_statuses_are_auditable():
    _,card,_=build(max_formulas=1)
    assert len(card.formula_candidates)==2
    assert all(s.max_retained==1 for s in card.formula_searches)
    assert card.formula_search.total_found==sum(s.total_found for s in card.formula_searches)
    assert card.formula_search.retained_count==2
    assert all(o.precursor_hypothesis_id in ("h1","h2") for o in card.formula_search.omitted)
    # Different hypotheses can compute different peaks; global union is not a per-formula claim.
    statuses={(r.formula_candidate_id,r.peak_id):r.status.value for r in card.fragment_computations}
    assert all(statuses[(f.candidate_id,"p0006")]=="not_run" for f in card.formula_candidates)


def test_precursor_relations_and_paths_cannot_cross_hypotheses():
    _,card,_=build()
    formula=next(f for f in card.formula_candidates if f.formula=="C15H10O6")
    fragment_map={f.candidate_id:f.model_dump(mode="json") for f in card.fragment_formula_candidates}
    observations={n.observation_id:n.model_dump(mode="json") for n in card.neutral_losses}
    parent=next(c for c in card.formula_loss_candidates if c.formula_candidate_id==formula.candidate_id and c.from_fragment_id is None)
    fragment=fragment_map[parent.to_fragment_id]
    hypothesis=formula_precursor(card,formula.candidate_id)
    kwargs=dict(precursor_mz=hypothesis.mz,adduct=hypothesis.adduct,
        formulas=[formula.model_dump(mode="json")],precursor_hypotheses=[h.model_dump(mode="json") for h in card.precursor_hypotheses])
    args=({},fragment,parent.model_dump(mode="json"),fragment_map,observations,
        {p.peak_id:p.model_dump(mode="json") for p in card.spectrum.peaks},formula.candidate_id)
    assert composition_relation_check(*args,**kwargs)[0]
    assert not composition_relation_check(*args,**{**kwargs,"precursor_mz":card.spectrum.precursor_mz})[0]
    changed=copy.deepcopy(observations)
    changed[parent.observation_id]["precursor_hypothesis_id"]="h1"
    assert not composition_relation_check({},fragment,parent.model_dump(mode="json"),fragment_map,changed,args[5],formula.candidate_id,**kwargs)[0]
    raw=card.model_dump(mode="json")
    loss=next(n for n in raw["neutral_losses"] if n["observation_id"]==parent.observation_id)
    loss["precursor_hypothesis_id"]="h1"
    with pytest.raises(ValidationError,match="same-formula"):
        FactCard.model_validate(raw)
    derived=formula_loss_candidates([f.model_dump(mode="json") for f in card.formula_candidates],list(fragment_map.values()),list(changed.values()),hypothesis.adduct)
    assert not any(r["formula_candidate_id"]==formula.candidate_id and r["observation_id"]==parent.observation_id for r in derived["rows"])
    paths=fragment_relationships(basic_relationships=card.basic_peak_relationships.model_dump(mode="json"),
        formula_losses=[c.model_dump(mode="json") for c in card.formula_loss_candidates])
    for path in paths["paths"]:
        assert {observations[lid]["precursor_hypothesis_id"] for lid in path["loss_ids"]}=={path["precursor_hypothesis_id"]}


@pytest.mark.parametrize("retain_both",[False,True])
def test_s2_sees_both_branches_and_retrieval_uses_selected_branch(tmp_path,retain_both):
    seen=[]
    def transport(request):
        body=json.loads(request.content);payload=json.loads(body["messages"][1]["content"]);seen.append(payload)
        assert payload["precursor_interpretation"]["declared_mass_convention"]=="unknown"
        formula=next(f for f in payload["formula_candidates"] if f["formula"]=="C15H10O6")
        assert formula["candidate_id"] in payload["eligible_formula_ids"]
        selected=[formula["candidate_id"]]
        if retain_both:
            selected.append(next(f["candidate_id"] for f in payload["formula_candidates"] if
                f["precursor_hypothesis_id"]=="h1" and f["candidate_id"] in payload["eligible_formula_ids"]))
        return httpx.Response(200,json={"choices":[{"message":{"content":json.dumps({"active_formula_ids":selected})}}]})
    run=service(tmp_path,transport)
    source=parse_spectrum(SPECTRUM,spectrum_id="test")
    run.run(source,run_id="mass-integration",single_step=True)
    for _ in range(6):
        if run.latest.formula_assessment:break
        run=service(tmp_path,transport)
        run.resume(single_step=True)
    assert len(seen)==1 and len(seen[0]["formula_program_checks"]["hypothesis_comparison"])==2
    for _ in range(4):
        if run.latest.retrieval_result:break
        run=service(tmp_path,transport)
        run.resume(single_step=True)
    searches=[r for r in run.runner.records if r["tool"]=="search_spectral_library"]
    assert len(searches)==(2 if retain_both else 1)
    assert Decimal("287.055014492") in {Decimal(r["arguments"]["precursor_mz"]) for r in searches}
    assert {s.precursor_hypothesis_id for s in run.latest.retrieval_result.hypothesis_searches}==({"h1","h2"} if retain_both else {"h2"})
    assert "按中性质量解释" in "\n".join(precursor_report_lines(run.latest))
    review=record_review({"state":run.latest.model_dump(mode="json"),"tool_calls":run.runner.records,"model_calls":[]})
    assert len(review["reviews"]["S1"]["precursor_interpretation"]["hypotheses"])==2



@pytest.mark.parametrize("strict,expanded,eligible", [
    (["p1"], ["p2"], True),
    (["p1", "p2"], [], True),
    ([], ["p1", "p2"], False),
    (["p1"], [], False),
    ([], [], False),
])
def test_mass_conflict_hypothesis_requires_a_strict_peak_and_two_verified_peaks(strict, expanded, eligible):
    formula=dict(candidate_id="f1",formula="C15H10O6",ppm_abs="12",dbe="11",
                 origin="fragment_hypothesis",mass_conflict=True,support_peak_ids=["p1","p2"])
    support=dict(formula_candidate_id="f1",strong_matched_peak_ids=["p1","p2"],
                 strict_strong_matched_peak_ids=strict,expanded_strong_matched_peak_ids=expanded)
    row=formula_program_checks([formula],"[M+H]+","missing_input",fragment_support=[support])["candidates"][0]
    assert row["eligible"] is eligible
    assert row["scope"]==("mass_conflict_hypothesis_only" if eligible else "standard_mass_window")
    assert row["checks"][0]["status"]=="fail"
