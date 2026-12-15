"""Constructed precursor edges and a mocked flow; no session-log replay."""
import copy
import json

import pytest

from macfin.orchestration.spectrum.analysis_tools import peak_assignment_audit
from macfin.orchestration.spectrum.calculations import calc,formula_counts
from macfin.orchestration.core.schemas import Stage,ReportSynthesis
from macfin.orchestration.reporting.reporting import validate_synthesis
from test_real_integration import ModelTransport,service,spectrum
from test_scaffold_definition_recovery import rewrite


def precursor_fixture():
    return dict(peaks=[dict(peak_id="p",mz="270.0521",relative_intensity_pct=20.5)],precursor_mz=285.0754,
        computed_peak_ids=["p"],fragments=[dict(candidate_id="ff",peak_id="p",formula_candidate_id="f",ion_formula="C15H10O5",charge=1,ppm_abs=.65)],
        paths=[],assignments=[dict(peak_id="p",fragment_candidate_id="ff",loss_candidate_id="floss-000000000001",
            loss_observation_id="loss",region="unknown",channel="declared precursor minus CH3 composition",explanation_basis="composition_relation")],
        formula_candidate_id="f",allowed_rule_ids=[],adduct="[M+H]+",
        formulas=[dict(candidate_id="f",formula="C16H12O5",precursor_hypothesis_id="h")],
        precursor_hypotheses=[dict(hypothesis_id="h",mz=285.0754,adduct="[M+H]+",confirmed=False)],
        formula_losses=[dict(candidate_id="floss-000000000001",observation_id="loss",formula_candidate_id="f",
            from_fragment_id=None,to_fragment_id="ff",loss_formula="CH3")],
        loss_observations=[dict(observation_id="loss",precursor_hypothesis_id="h",from_peak_id=None,to_peak_id="p",delta_da=15.0233,tolerance_mda=5)])


def test_declared_positive_precursor_relation_passes_without_claiming_mechanism():
    args=precursor_fixture();before=copy.deepcopy(args)
    result=peak_assignment_audit(**args);row=result["rows"][0]
    assert row["status"]=="composition_supported" and not result["invalid_assignments"] and not result["unexplained_strong_peak_ids"]
    assert row["evidence_layers"]["element_difference"]=="pass"
    assert all(row["evidence_layers"][key]=="unknown" for key in ("mechanism","region","position"))
    check=next(c for c in row["checks"] if c["check_id"].endswith(":composition-relation"))
    assert "C16H13O5" in check["reason"] and "未因此独立确证" in check["reason"]
    assert args==before and not args["precursor_hypotheses"][0]["confirmed"]


def test_deprotonated_precursor_uses_minus_h_and_negative_charge():
    args=precursor_fixture()
    precursor=calc._cf.calc_exact_mass(formula_counts("C16H12O5"))+calc.ADDUCTS_NEG["[M-H]-"]
    loss=calc._cf.calc_exact_mass(formula_counts("CH3"))
    args.update(precursor_mz=precursor,adduct="[M-H]-")
    args["precursor_hypotheses"][0].update(mz=precursor,adduct="[M-H]-")
    args["peaks"][0]["mz"]=precursor-loss
    args["fragments"][0].update(ion_formula="C15H8O5",charge=-1,ppm_abs=0)
    args["loss_observations"][0]["delta_da"]=loss
    result=peak_assignment_audit(**args)
    assert not result["invalid_assignments"] and result["rows"][0]["evidence_layers"]["element_difference"]=="pass"
    assert "C16H11O5" in result["rows"][0]["checks"][-1]["reason"]


def test_invalid_precursor_bindings_composition_charge_and_mass_still_block():
    changes=[lambda a:a.update(formulas=[]),lambda a:a.update(precursor_hypotheses=[]),
        lambda a:a.update(adduct="[M+Na]+"),
        lambda a:a["formulas"][0].update(formula="C16H12O4"),
        lambda a:a["formulas"][0].update(precursor_hypothesis_id="missing"),
        lambda a:a["precursor_hypotheses"][0].update(adduct="[M-H]-"),
        lambda a:a["precursor_hypotheses"][0].update(mz=285.2),
        lambda a:a["loss_observations"][0].update(precursor_hypothesis_id="other"),
        lambda a:a["loss_observations"][0].update(from_peak_id="fragment"),
        lambda a:a["loss_observations"][0].update(delta_da=15.1),
        lambda a:a["formula_losses"][0].update(loss_formula="CH4"),
        lambda a:a["fragments"][0].update(charge=-1),
        lambda a:a["fragments"][0].update(ion_formula="C15H11O5"),
        lambda a:a["assignments"][0].update(region="A_ring")]
    for change in changes:
        args=precursor_fixture();change(args);result=peak_assignment_audit(**args)
        assert result["unexplained_strong_peak_ids"]==["p"] and result["invalid_assignments"]


def test_fixed_flow_passes_precursor_edges_and_reports_actual_stage_names(tmp_path):
    replaced=[]
    def change(title,payload,answer):
        if title!="ScaffoldChoice":return
        relations=payload["fragment_relationships"]["formula_loss_candidates"]
        for candidate in answer["candidates"]:
            for assignment in candidate["peak_assignments"]:
                loss=next((r for r in relations if r["from_fragment_id"] is None and r["to_fragment_id"]==assignment["fragment_candidate_id"]),None)
                if loss:
                    assignment.update(explanation_basis="composition_relation",loss_candidate_id=loss["candidate_id"],
                        loss_observation_id=loss["observation_id"],region="unknown",rule_refs=[],channel="declared precursor composition relation")
                    replaced.append(assignment["peak_id"])
                    break
    remote=ModelTransport();run=service(tmp_path,rewrite(remote,change));run.run(spectrum(),run_id="precursor-relations")
    assert replaced and run.latest.validation_report.decision=="candidate_set"
    assert len([a for a in run.latest.attempt_history if a.stage_id==Stage.MODIFICATION])==1
    assert len([a for a in run.latest.attempt_history if a.stage_id==Stage.ASSEMBLY])==1
    audits=[r for r in run.runner.records if r["tool"]=="peak_assignment_audit"]
    assert any(row["peak_id"] in replaced and row["status"]=="composition_supported" for r in audits for row in r["output"]["rows"])
    assert all(r["arguments"]["formulas"] and r["arguments"]["precursor_hypotheses"] for r in audits)
    packet=json.loads(remote.calls[-1]["messages"][1]["content"])
    assert "取代基" in packet["stage_definitions"]["S4"] and "组装" in packet["stage_definitions"]["S5"]
    raw=run.latest.validation_report.synthesis.model_dump(mode="json")
    raw["headline"]="S4 结构组装阶段未通过"
    with pytest.raises(ValueError,match="阶段名称不符"):validate_synthesis(ReportSynthesis(**raw),packet)
    raw["headline"]="S4取代基分析完成，S5结构组装已执行"
    validate_synthesis(ReportSynthesis(**raw),packet)
