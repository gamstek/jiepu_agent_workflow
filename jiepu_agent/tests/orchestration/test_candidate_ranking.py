import json
from types import SimpleNamespace

import pytest

from macfin.orchestration.scoring.candidate_ranking import check_position_conclusions,rank_structures,score_text
from macfin.orchestration.reporting.candidate_display import CandidateLabels
from macfin.orchestration.core.schemas import CandidateAssessment,ReportSynthesis
from macfin.orchestration.reporting.reporting import validate_synthesis
from test_real_integration import ModelTransport,SMILES,service,spectrum
from test_scaffold_definition_recovery import rewrite


def assessment(cid,score):
    return CandidateAssessment(target_id=cid,target_kind="structure",confidence_level="weak",
        model_self_rating_pct=score,uncertainty="Synthetic uncertainty, not chemical evidence")


def test_ranking_uses_structure_self_scores_without_promoting_unselected_or_unscored_candidates():
    structures=[SimpleNamespace(candidate_id=k) for k in ["low","unscored","high","excluded"]]
    rows=rank_structures(structures,["low","unscored","high"],
        [assessment("low",20),assessment("high",80),assessment("excluded",99)])
    assert [r["candidate"].candidate_id for r in rows]==["high","low","unscored"]
    assert rows[-1]["score"] is None
    assert score_text(rows[0]["score"])=="80%" and score_text(None)=="未评分"


def test_equal_scores_preserve_order_without_inventing_a_winner():
    structures=[SimpleNamespace(candidate_id=k) for k in ["a","b"]]
    rows=rank_structures(structures,["a","b"],[assessment("a",50),assessment("b",50)])
    assert [r["candidate"].candidate_id for r in rows]==["a","b"]
    assert rows[0]["score"]==rows[1]["score"]


def test_report_keeps_unverified_positional_isomers_tied_despite_different_self_ratings(tmp_path):
    other="Oc1ccc(cc1)C1=COc2ccc(O)cc2C1=O"
    def change(title,payload,answer):
        if title=="StructureChoice":
            answer["candidates"]=[dict(candidate_id="str-low",modification_candidate_id="mod1",smiles=SMILES),
                dict(candidate_id="str-high",modification_candidate_id="mod1",smiles=other)]
        if title=="ReportSynthesis":
            assert payload["structure_comparison"]["top_candidate_ids"] == ["str-low", "str-high"]
            answer["headline"]="Synthetic positional alternatives str-low and str-high"
            for a in answer["candidate_assessments"]:
                a["model_self_rating_pct"]=80 if a["target_id"]=="str-high" else 55
    run=service(tmp_path,rewrite(ModelTransport(),change));report=run.run(spectrum(),run_id="ranked-report")
    assert run.latest.validation_report.selected_structure_ids==("str-low","str-high")
    labels=CandidateLabels(run.latest)
    high_label=labels.label("structure","str-high");low_label=labels.label("structure","str-low")
    assert "2 个结构并列最高分" in report and "六维评分明细" in report
    assert "模型自评：55%" in report
    assert report.index("|"+low_label+" / 结构|")<report.index("|"+high_label+" / 结构|")
    assert "Synthetic positional alternatives "+low_label+" and "+high_label in report
    batch=json.loads(report.split("<batch_result>")[1].split("</batch_result>")[0])
    first=next(c for c in run.latest.structure_candidates.candidates if c.candidate_id=="str-low")
    assert batch["smiles"].startswith(first.smiles)


def test_position_report_distinguishes_described_graph_from_confirmed_positions():
    synthesis=ReportSynthesis(headline="候选的取代位点已确证",headline_evidence_refs=["e"],
        sections=[dict(topic=t) for t in ["分子式","母核","取代基与位置","碎片与路径","结构与风险"]])
    with pytest.raises(ValueError, match="独立位点验证"):
        check_position_conclusions(synthesis)
    check_position_conclusions(synthesis.model_copy(update={"headline":"候选图展示连接位置，尚未确认取代位点"}))
    with pytest.raises(ValueError, match="并列最高"):
        check_position_conclusions(synthesis.model_copy(update={"headline":"结构a是唯一首选候选"}),
                                   top_candidate_ids=("a", "b"))


def test_different_scores_cannot_be_described_as_all_candidates_tied():
    synthesis=ReportSynthesis(headline="2个结构候选并列保留",headline_evidence_refs=["e"],
        sections=[dict(topic=t) for t in ["分子式","母核","取代基与位置","碎片与路径","结构与风险"]],
        candidate_assessments=[assessment("a",50),assessment("b",80)])
    payload=dict(program_verdict=dict(selected_structure_ids=["a","b"]),
        report_targets=[dict(target_id=k,target_kind="structure") for k in ["a","b"]],allowed_evidence_ids=["e"])
    with pytest.raises(ValueError,match="并列"):validate_synthesis(synthesis,payload)
