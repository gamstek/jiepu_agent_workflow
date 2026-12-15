"""Template absence must not become an unsupported chemical veto.

Synthetic N-containing inputs exercise real calculations and RDKit. Model
responses are fixtures, so these tests make no chemical-identification claim.
"""
import json

import httpx
import pytest

from macfin.orchestration.spectrum.analysis_tools import evaluate_scaffold, scaffold_screen, validate_core_definition
from macfin.orchestration.spectrum.calculations import validate_structure
from macfin.orchestration.core.schemas import SpectrumInput
from test_real_integration import assert_program_assembly_fallback, service


def nitrogen_spectrum():
    return SpectrumInput.from_peak_pairs(spectrum_id="synthetic-N",precursor_mz="94.06512567",
        declared_adduct="[M+H]+",precursor_source="user_declared",
        pairs=(("94.06512567","20"),("80.04947561","100")))


class NitrogenModel:
    def __init__(self,*,bad_core=False,unknown_mod=False,invalid_structure=False,omit_core=False,repair_core=False):
        self.bad_core,self.unknown_mod,self.invalid_structure=bad_core,unknown_mod,invalid_structure
        self.omit_core,self.repair_core=omit_core,repair_core
        self.payloads={}

    def __call__(self,request):
        body=json.loads(request.content)
        schema=json.loads(body["messages"][0]["content"].split("JSON Schema:\n",1)[1])
        payload=json.loads(body["messages"][1]["content"])
        title=schema["title"];self.payloads.setdefault(title,[]).append(payload)
        fid=next(f["candidate_id"] for f in payload["formula_candidates"] if f["formula"]=="C6H7N")
        refs=next(f["evidence_refs"] for f in payload["formula_candidates"] if f["candidate_id"]==fid)
        if title=="FormulaChoice":
            answer=dict(active_formula_ids=[fid])
        elif title=="ScaffoldChoice":
            assignments=[dict(peak_id=p["peak_id"],fragment_candidate_id=next(f["candidate_id"]
                for f in payload["fragment_formula_candidates"] if f["formula_candidate_id"]==fid and f["peak_id"]==p["peak_id"]),
                channel="synthetic hypothesis only",rule_refs=[payload["rules"][0]["evidence_id"]])
                for p in payload["peaks"] if abs(float(p["mz"])-94.06512567)>.005]
            answer=dict(candidates=[dict(candidate_id="sc-N",formula_candidate_id=fid,family_id="alkaloid",
                subtype="pyridine",core_formula="C5H5N",core_smiles="c1ccccc1" if self.bad_core else "c1ccncc1",
                evidence_refs=refs,peak_assignments=assignments)])
            if self.omit_core:
                answer["candidates"][0].pop("core_formula");answer["candidates"][0].pop("core_smiles")
        elif title=="ModificationChoice":
            answer=dict(candidates=[dict(candidate_id="mod-N",scaffold_candidate_id="sc-N",core_formula="C5H5N",
                modifications=[dict(name="unregistered" if self.unknown_mod else "methyl",count=1,
                    element_deltas=[dict(element="C",count=1),dict(element="H",count=2)])],evidence_refs=refs)])
            if self.omit_core and not self.repair_core:answer["candidates"][0].pop("core_formula")
            if self.repair_core:answer["candidates"][0]["core_smiles"]="c1ccncc1"
        elif title=="StructureChoice":
            assert payload["modifications"][0]["core_formula"]=="C5H5N"
            answer=dict(candidates=[dict(candidate_id="str-N",modification_candidate_id="mod-N",
                smiles="CC" if self.invalid_structure else "Cc1ccccn1")])
        elif title=="ReportSynthesis":
            ref=payload["input_evidence_id"]
            answer=dict(headline="Synthetic hypotheses only",headline_evidence_refs=[ref],
                sections=[dict(topic=t,statements=[dict(text="Synthetic evidence, not experimental confirmation",evidence_refs=[ref])])
                    for t in ("分子式","母核","取代基与位置","碎片与路径","结构与风险")],
                candidate_assessments=[dict(**t,confidence_level="weak",supports=[],uncertainty="Synthetic fixture")
                    for t in payload["report_targets"]])
        else:raise AssertionError(title)
        return httpx.Response(200,json=dict(choices=[dict(finish_reason="stop",message=dict(content=json.dumps(answer)))],
            usage=dict(prompt_tokens=1750,completion_tokens=250,total_tokens=2000)))


def test_nitrogen_formula_has_explicit_template_coverage_and_generic_definition():
    screen=scaffold_screen([dict(candidate_id="fN",formula="C6H7N")],[],"[M+H]+")
    assert not screen["rows"] and screen["template_coverage"][0]["status"]=="out_of_scope"
    proposal=dict(candidate_id="sc",formula_candidate_id="fN",family_id="alkaloid",subtype="pyridine")
    absent=evaluate_scaffold(proposal,screen)
    assert absent["applicability"]=="needs_review" and absent["checks"][-1]["status"]=="unknown"
    result=evaluate_scaffold(dict(proposal,core_formula="C5H5N",core_smiles="c1ccncc1"),screen)
    assert result["applicability"]=="needs_review" and result["tool_verdict"]=="not_run"
    assert result["checks"][-1]["status"]=="pass"


@pytest.mark.parametrize("formula,smiles,target,subtype,family",[
    ("C5H5N","c1ccccc1","C6H7N",None,None),
    ("C5H5N","invalid","C6H7N",None,None),
    ("C5H5N","c1ccncc1","C4H5N",None,None),
    ("C5H6N","c1cc[nH+]cc1","C6H7N",None,None),
    ("C5H5N","c1ccncc1","C22H18NO11","flavan-3-ol","flavonoid"),
    ("C2H8","C.C","C6H7N",None,None),
])
def test_bad_or_relabelled_core_is_never_admitted(formula,smiles,target,subtype,family):
    assert validate_core_definition(formula,smiles,target,subtype,family)["status"]=="fail"


def test_nitrogen_generic_path_reaches_structure_with_real_program_checks(tmp_path):
    model=NitrogenModel();run=service(tmp_path,model);run.run(nitrogen_spectrum(),run_id="N-generic")
    state=run.latest
    assert [a.stage_id.value for a in state.attempt_history]==["S1","S2","R","S3","S4","S5","S6"]
    assert state.validation_report.selected_structure_ids==("str-N",)
    assert state.scaffold_assessment.candidates[0].applicability=="needs_review"
    checks={c.check_id.split(":")[-1]:c.status for c in state.modification_assessment.candidates[0].consistency_checks}
    assert checks["registered_composition"]=="unknown" and checks["generic_core_definition"]=="pass"
    assert state.structure_candidates.candidates[0].computed_formula=="C6H7N"
    assert all(c.status=="pass" for c in state.structure_candidates.candidates[0].checks)
    packet=model.payloads["ReportSynthesis"][0]
    assert packet["template_coverage"][0]["status"]=="out_of_scope"
    assert packet["conclusion_layers"]["structure"]["status"]=="program_valid_candidates"


@pytest.mark.parametrize("options,stop_stage",[(dict(bad_core=True),"S3"),(dict(unknown_mod=True),"S4")])
def test_unverified_definition_or_modification_preserves_hypothesis_without_assembly(tmp_path,options,stop_stage):
    model=NitrogenModel(**options);run=service(tmp_path,model);run.run(nitrogen_spectrum(),run_id="N-limited")
    assert "StructureChoice" not in model.payloads
    assert run.latest.validation_report.decision=="abstain" and run.latest.termination_reason.startswith(stop_stage)
    packet=model.payloads["ReportSynthesis"][0]
    assert packet["task"]=="abstention_summary"
    assert packet["program_verdict"]["selected_structure_ids"]==[]
    assert not run.latest.excluded_family_ids
    if stop_stage=="S3":
        assert "ModificationChoice" not in model.payloads
        assert any(check.status=="fail" for attempt in run.latest.attempt_history
            if attempt.stage_id=="S3" and attempt.result for candidate in attempt.result.candidates
            for check in candidate.evaluation_checks)
    else:
        assert "ModificationChoice" in model.payloads and packet["scaffolds"]


def test_invalid_structure_does_not_erase_upstream_hypotheses(tmp_path):
    model=NitrogenModel(invalid_structure=True);run=service(tmp_path,model)
    run.run(nitrogen_spectrum(),run_id="N-invalid-assembly")
    packet=model.payloads["ReportSynthesis"][0]
    assert_program_assembly_fallback(run.latest)
    assert "str-N" not in run.latest.validation_report.selected_structure_ids
    assert packet["conclusion_layers"]["scaffold"]["candidate_ids"]==["sc-N"]
    assert packet["conclusion_layers"]["modification"]["candidate_ids"]==["mod-N"]
    assert len(packet["structure_validation_summary"])==3
    assert packet["structure_validation_summary"][0]["candidates"][0]["formula_match"]=="fail"
    assert not run.latest.excluded_family_ids


def test_generic_topology_check_still_rejects_wrong_core():
    result=validate_structure("Nc1ccccc1","C6H7N",core_subtype="pyridine",core_formula="C5H5N",core_smiles="c1ccncc1")
    assert result["formula_match"] and result["core_match"]=="fail"


def test_missing_core_definition_still_gets_modification_agent_analysis(tmp_path):
    model=NitrogenModel(omit_core=True);run=service(tmp_path,model)
    run.run(nitrogen_spectrum(),run_id="N-analysis-only")
    assert "ModificationChoice" in model.payloads and "StructureChoice" not in model.payloads
    assert run.latest.validation_report.decision=="abstain"
    assert run.latest.modification_assessment.candidates[0].core_formula is None
    packet=model.payloads["ReportSynthesis"][0]
    assert packet["task"]=="abstention_summary"
    assert any(row["candidate_id"]=="mod-N" for row in packet["modifications"])


def test_modification_agent_can_complete_unverified_core_definition(tmp_path):
    model=NitrogenModel(omit_core=True,repair_core=True);run=service(tmp_path,model)
    run.run(nitrogen_spectrum(),run_id="N-core-completed-in-S4")
    assert run.latest.validation_report.selected_structure_ids==("str-N",)
    assert run.latest.scaffold_assessment.candidates[0].core_smiles is None
    assert run.latest.modification_assessment.candidates[0].core_smiles


def test_s2_omission_is_audited_separately_from_rejection(tmp_path):
    from test_real_integration import ModelTransport,spectrum
    run=service(tmp_path,ModelTransport());run.run(spectrum(),run_id="selection-records")
    records=run.latest.formula_assessment.selection_records
    assert len(records)==len(run.latest.facts_result.fact_card.formula_candidates)
    assert {r.candidate_id for r in records if r.disposition=="retained"}==set(run.latest.formula_assessment.active_formula_ids)
    omitted={r.candidate_id for r in records if r.disposition=="not_selected"}
    assert omitted and omitted.isdisjoint(r.candidate_id for r in run.latest.formula_assessment.rejected)


def test_element_scope_and_retention_budget_are_configurable_and_fingerprinted(monkeypatch,tmp_path):
    from macfin.orchestration.spectrum.calculations import search_configuration
    from macfin.orchestration.core.recovery import fingerprint
    from test_real_integration import SETTINGS
    monkeypatch.setenv("WORKFLOW_ELEMENTS","CHNOPS");monkeypatch.setenv("WORKFLOW_MAX_FORMULAS","40")
    config=search_configuration()
    assert config==dict(elements="CHNOPS",max_formulas=40,max_peaks=20)
    run=service(tmp_path,NitrogenModel())
    assert run.nodes.facts.elements=="CHNOPS" and run.nodes.facts.max_formulas==40
    fp,_=fingerprint(SETTINGS,run.runner.version,execution_scope=config)
    changed,_=fingerprint(SETTINGS,run.runner.version,execution_scope=dict(config,max_formulas=12))
    assert fp!=changed
    monkeypatch.setenv("WORKFLOW_ELEMENTS","CHNON")
    with pytest.raises(ValueError):search_configuration()


def test_one_diagnostic_peak_is_not_counted_as_multiple_independent_observations():
    screen=scaffold_screen([dict(candidate_id="f4",formula="C22H18O11")],
        [dict(mz=139.039,intensity=100)],"[M+H]+")
    row=next(r for r in screen["rows"] if r["subtype"]=="flavan-3-ol")
    assert row["diagnostic_reference_hit_count"]>1 and row["unique_reported_diagnostic_mz_count"]==1
    result=evaluate_scaffold(dict(formula_candidate_id="f4",family_id="flavonoid",subtype="flavan-3-ol"),screen)
    reason=next(c["reason"] for c in result["checks"] if c["name"]=="diagnostic_channels")
    assert "不是独立实验峰" in reason


@pytest.mark.parametrize("extra",[dict(core_formula="C15H14O2"),dict(core_smiles="OC1Cc2ccccc2OC1c1ccccc1")])
def test_registered_core_can_use_its_catalog_definition_when_optional_field_is_omitted(extra):
    screen=scaffold_screen([dict(candidate_id="f4",formula="C22H18O11")],[],"[M+H]+")
    result=evaluate_scaffold(dict(formula_candidate_id="f4",family_id="flavonoid",subtype="flavan-3-ol",**extra),screen)
    assert result["applicability"]=="applicable" and result["core_smiles"]


def test_s6_packet_preserves_deferred_scaffold_from_actual_attempt_history():
    from macfin.orchestration.core.simulation import mock_nodes
    from macfin.orchestration.core.workflow import Workflow
    from macfin.orchestration.core.state import WorkflowState
    from macfin.orchestration.core.schemas import Evidence,ScaffoldAssessment,ScaffoldCandidate,Stage
    from macfin.orchestration.reporting.reporting import report_packet
    nodes=mock_nodes();original=nodes[Stage.SCAFFOLD]
    def mixed(state):
        result=original(state)
        deferred=ScaffoldCandidate(candidate_id="deferred",formula_candidate_id="mock-f1",family_id="unknown",evidence_refs=("mock-e1",))
        return ScaffoldAssessment(attempt_id=state.current_attempt_id,status="partial",candidates=result.candidates+(deferred,))
    nodes[Stage.SCAFFOLD]=mixed
    initial=WorkflowState.from_spectrum(run_id="deferred-report",spectrum=SpectrumInput.from_peak_pairs(
        spectrum_id="synthetic",pairs=(("31.0542","100"),),precursor_mz="31.0542",declared_adduct="[M+H]+"))
    state=Workflow(nodes).run(initial)
    packet=report_packet(state,state.validation_report.decision,state.validation_report.selected_structure_ids,(),[],{},
        Evidence(evidence_id="input-test",kind="input",reference="synthetic"))
    assert packet["deferred_hypotheses"]["S3"][0]["candidate_id"]=="deferred"
    assert not any(t["target_id"]=="deferred" for t in packet["allowed_assessment_targets"])
