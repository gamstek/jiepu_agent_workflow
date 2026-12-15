"""Small offline regressions: knowledge selection, evidence boundaries and repair."""
import copy
import json

import pytest

from macfin.orchestration.spectrum.analysis_tools import core_decompositions,peak_assignment_audit
from macfin.orchestration.llm.rule_context import RuleRetriever,screen_modification_terms
from macfin.orchestration.core.schemas import PeakAudit,Stage,ReportSynthesis
from macfin.orchestration.reporting.reporting import validate_synthesis
from test_real_integration import ModelTransport,service,spectrum
from test_scaffold_definition_recovery import rewrite


def test_s3_arithmetic_methoxy_option_supplies_complete_oh_pmf_exception():
    screen=dict(rows=[dict(composition_options=core_decompositions("C17H14O5","C15H10O2"))])
    terms=screen_modification_terms(screen)
    assert "methoxy" in terms
    retriever=RuleRetriever()
    rules=retriever.retrieve(Stage.SCAFFOLD,["C17H14O5","flavone",*terms],"[M+H]+")
    dpi=next(text for e,text in rules if e.reference.endswith("pmf-flavone-dpi.md"))
    assert "FD-3" in dpi and "OH-PMF" in dpi
    assert "pmf_fragmentation" in retriever.last_selection["requested_topics"]
    assert len(retriever.last_selection["injected_rules"])<=6


def secondary_fixture():
    return dict(peaks=[dict(peak_id="source",mz="238.0620",relative_intensity_pct=2),
                       dict(peak_id="target",mz="210.0672",relative_intensity_pct=13)],
        precursor_mz=299.0909,computed_peak_ids=["source","target"],
        fragments=[dict(candidate_id="ff-source",peak_id="source",formula_candidate_id="f1",ion_formula="C15H10O3",charge=1,ppm_abs=1.9),
                   dict(candidate_id="ff-target",peak_id="target",formula_candidate_id="f1",ion_formula="C14H10O2",charge=1,ppm_abs=1.6)],
        paths=[],assignments=[dict(peak_id="target",fragment_candidate_id="ff-target",channel="Observed composition difference CO; mechanism unknown",
            explanation_basis="composition_relation",region="unknown",loss_candidate_id="floss-000000000001",loss_observation_id="loss1",confidence_level="strong")],
        formula_candidate_id="f1",allowed_rule_ids=[],formula_losses=[dict(candidate_id="floss-000000000001",observation_id="loss1",
            formula_candidate_id="f1",from_fragment_id="ff-source",to_fragment_id="ff-target",loss_formula="CO")],
        loss_observations=[dict(observation_id="loss1",from_peak_id="source",to_peak_id="target",delta_da="27.9948",tolerance_mda=5)])


def test_checked_secondary_relation_has_separate_layers_and_conservative_score():
    from macfin.orchestration.scoring.scoring import _peaks,load_scoring_config
    from types import SimpleNamespace
    result=peak_assignment_audit(**secondary_fixture())
    assert result["unexplained_strong_peak_ids"]==[] and result["invalid_assignments"]==[]
    row=result["rows"][1]
    assert row["status"]=="composition_supported"
    assert row["evidence_layers"]==dict(ion_formula="pass",element_difference="pass",rule_applicability="unknown",
        mechanism="unknown",region="unknown",position="unknown")
    audit=PeakAudit(target_id="mod",**{k:result[k] for k in ("rows","unexplained_strong_peak_ids","strong_threshold_pct")})
    config=load_scoring_config()
    untraced=_peaks(SimpleNamespace(peak_audit=audit),config)
    assert untraced["score"]==0 and not untraced["scored_composition_peak_ids"]
    audit=audit.model_copy(update={"evidence_refs":("call-secondary-audit",)})
    score=_peaks(SimpleNamespace(peak_audit=audit),config)
    assert score["score"]==100*config["assignment_factors"]["weak"]
    assert score["scored_composition_peak_ids"]==["target"]
    # Historic audit JSON remains readable without the new fields.
    legacy=audit.model_dump(mode="json");legacy["rows"][1].pop("evidence_layers")
    legacy["rows"][1]["status"]="proposed";legacy["rows"][1]["assignment"].pop("explanation_basis")
    assert PeakAudit(**legacy).rows[1].evidence_layers.mechanism=="unknown"


def test_invalid_relations_and_unjustified_ring_claims_still_block_strong_peaks():
    changes=[lambda d:d["formula_losses"][0].update(loss_formula="CO2"),
             lambda d:d["formula_losses"][0].update(from_fragment_id="missing"),
             lambda d:d["fragments"][0].update(formula_candidate_id="f2"),
             lambda d:d["fragments"][0].update(charge=-1),
             lambda d:d["loss_observations"][0].update(from_peak_id="target"),
             lambda d:d["loss_observations"][0].update(delta_da=28.2),
             lambda d:d["assignments"][0].update(region="A_ring"),
             lambda d:d["assignments"][0].update(path_id="invented"),
             lambda d:d["assignments"][0].update(rule_refs=["invented"]),
             lambda d:d["assignments"][0].pop("loss_candidate_id"),
             lambda d:d["assignments"][0].update(explanation_basis="rule_hypothesis")]
    for change in changes:
        data=secondary_fixture();change(data)
        result=peak_assignment_audit(**data)
        assert result["unexplained_strong_peak_ids"]==["target"]
        assert result["invalid_assignments"] and result["rows"][1]["assignment"] is None


def test_s4_annotation_error_is_repaired_without_claiming_balance_failure(tmp_path):
    saved=[];count=0
    def change(title,payload,answer):
        nonlocal count
        if title!="ModificationChoice":return
        count+=1
        if not saved:
            peak_map={p["peak_id"]:p for p in payload["peaks"]}
            saved.extend(copy.deepcopy(a) for a in payload["scaffolds"][0]["peak_assignments"]
                if abs(float(peak_map[a["peak_id"]]["mz"])-float(payload["spectrum_metadata"]["precursor_mz"]))>=.005)
        assignment=copy.deepcopy(saved[0])
        if count==1:assignment["rule_refs"]=[]
        else:
            target=payload["repair_task"]["targets"][0]
            assert "evidence_layers" in target["unexplained_peaks"][0]
        answer["candidates"][0]["peak_assignments"]=[assignment]
    remote=ModelTransport();run=service(tmp_path,rewrite(remote,change))
    run.run(spectrum(),run_id="layered-repair")
    attempts=[a for a in run.latest.attempt_history if a.stage_id==Stage.MODIFICATION]
    assert len(attempts)==2 and attempts[0].errors[0].error_type=="PeakAnnotationError"
    assert all(t.status=="pass" for c in attempts[0].result.candidates for t in c.consistency_checks if t.check_id.endswith(":balance"))
    assert run.latest.validation_report.decision=="candidate_set" and run.latest.backtrack_count==0
    packet=json.loads(remote.calls[-1]["messages"][1]["content"])
    assert any(f["fact_id"].endswith(":balance") and f["value"]=="pass" for f in packet["program_facts"])
    analysis=packet["peak_analysis"][0]
    audit_row=dict(zip(analysis["columns"],analysis["rows"][0],strict=True))
    assert audit_row["evidence_layers"] and audit_row["peak_id"] in {p.peak_id for p in run.latest.spectrum.peaks}
    raw=run.latest.validation_report.synthesis.model_dump(mode="json")
    raw["sections"][0]["statements"][0]["text"]="元素平衡失败"
    with pytest.raises(ValueError,match="元素平衡均通过"):
        validate_synthesis(ReportSynthesis(**raw),packet)
    raw["sections"][0]["statements"][0]["text"]="峰解释不足不代表元素平衡失败"
    validate_synthesis(ReportSynthesis(**raw),packet)
