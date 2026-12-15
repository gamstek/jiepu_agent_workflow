import json

import pytest
from pydantic import ValidationError

from macfin.orchestration.spectrum.analysis_tools import basic_peak_relationships, formula_loss_candidates, fragment_relationships
from macfin.orchestration.core.schemas import FactCard
from macfin.orchestration.llm.shared_context import FACT_SUMMARY_VERSION
from test_real_integration import ModelTransport, service, spectrum


@pytest.fixture(scope="module")
def completed_run(tmp_path_factory):
    remote=ModelTransport()
    run=service(tmp_path_factory.mktemp("s1-precomputed"),remote)
    run.run(spectrum(),run_id="precomputed-integration")
    return run,remote


def test_s1_precomputes_all_formulas_and_s3_reuses_without_recalculating(completed_run):
    run,remote=completed_run
    state=run.latest;card=state.facts_result.fact_card
    assert card.schema_version=="0.3" and state.validation_report.decision=="candidate_set"
    assert len(remote.calls)==5  # Only the existing five model stages, all mocked.
    records=run.runner.records
    for tool in ("formula_loss_candidates","basic_peak_relationships"):
        calls=[r for r in records if r["tool"]==tool]
        assert len(calls)==len(card.precursor_hypotheses)
        assert all(c["stage"]=="S1" and not c["cache_hit"] for c in calls)
    sources=[r for r in records if r["tool"]=="formula_loss_candidates"]
    assert {f["candidate_id"] for r in sources for f in r["arguments"]["formulas"]}=={f.candidate_id for f in card.formula_candidates}
    assert set(card.formula_loss_search.evidence_refs)=={r["call_id"] for r in sources}
    assert card.formula_loss_candidates and card.basic_peak_relationships.edges
    path=next(r for r in records if r["tool"]=="fragment_relationships")
    assert path["stage"]=="S3" and not path["arguments"]["losses"]
    assert path["arguments"]["basic_relationships"]==card.basic_peak_relationships.model_dump(mode="json")
    active=set(state.formula_assessment.active_formula_ids)
    assert all(c["formula_candidate_id"] in active for c in path["arguments"]["formula_losses"])
    assert len(path["arguments"]["formula_losses"])<=len(card.formula_loss_candidates)
    derived=[c.model_dump(mode="json") for c in card.formula_loss_candidates if c.formula_candidate_id in active]
    hints={key:path["arguments"][key] for key in ("formula_hypotheses","strict_loss_candidate_ids","distinguishing_peak_ids")}
    assert hints["formula_hypotheses"]=={f.candidate_id:f.precursor_hypothesis_id for f in card.formula_candidates if f.candidate_id in active}
    assert set(hints["strict_loss_candidate_ids"]) <= {c["candidate_id"] for c in derived}
    legacy=fragment_relationships([n.model_dump(mode="json") for n in card.neutral_losses],
        {p.peak_id:float(p.relative_intensity_pct) for p in card.spectrum.peaks},formula_losses=derived,**hints)
    assert path["output"]==legacy
    assert all(p["precursor_hypothesis_id"] in hints["formula_hypotheses"].values() for p in legacy["paths"])
    saved=json.loads((run.output_dir/"fact_card_summary.json").read_text(encoding="utf-8"))
    assert saved["summary_version"]==FACT_SUMMARY_VERSION
    assert saved["formula_loss_summary"]["candidate_count"]==len(card.formula_loss_candidates)
    assert "edges" not in saved["basic_peak_relationship_summary"]  # Full graph stays out of the shared prompt.


def test_active_formula_filter_precedes_path_budget_and_never_rebuilds_base_graph(monkeypatch):
    losses=[dict(observation_id="base",from_peak_id=None,to_peak_id="a",delta_da=18,
                match_status="available",matches=[dict(formula="H2O")]),
        dict(observation_id="drop",from_peak_id="a",to_peak_id="b",delta_da=18,match_status="no_match",matches=[]),
        dict(observation_id="keep",from_peak_id="a",to_peak_id="c",delta_da=28,match_status="no_match",matches=[])]
    derived=[dict(candidate_id="drop-candidate",observation_id="drop",formula_candidate_id="rejected",loss_formula="H2O"),
        dict(candidate_id="keep-candidate",observation_id="keep",formula_candidate_id="active",loss_formula="CO")]
    intensities=dict(a=100,b=1000,c=1)
    graph=basic_peak_relationships(losses,derived)
    assert len(graph["edges"])==3
    # Ranking all formulas first spends the sole slot on the rejected formula.
    all_paths=fragment_relationships(losses,intensities,max_paths=1,formula_losses=derived)
    assert all_paths["paths"][0]["peak_ids"][-1]=="b"
    selected=derived[1:]
    expected=fragment_relationships(losses,intensities,max_paths=1,formula_losses=selected)
    import macfin.orchestration.spectrum.analysis_tools as module
    def unexpected(*args,**kwargs):raise AssertionError("S3 must reuse the S1 graph")
    monkeypatch.setattr(module,"basic_peak_relationships",unexpected)
    actual=fragment_relationships(peak_intensities=intensities,max_paths=1,formula_losses=selected,basic_relationships=graph)
    assert actual==expected and actual["paths"][0]["peak_ids"][-1]=="c"
    assert actual["paths"][0]["formula_candidate_ids"]==["active"]
    assert "a" not in actual["branch_peak_ids"]


def test_fact_card_validates_references_and_retains_unsupported_status(completed_run):
    card=completed_run[0].latest.facts_result.fact_card
    raw=card.model_dump(mode="json")
    raw["formula_loss_candidates"][0]["to_fragment_id"]="unknown"
    with pytest.raises(ValidationError,match="fragment ID"):
        FactCard.model_validate(raw)
    raw=card.model_dump(mode="json")
    raw["basic_peak_relationships"]["edges"].pop()
    with pytest.raises(ValidationError,match="retain all supported"):
        FactCard.model_validate(raw)
    result=formula_loss_candidates([],[],[],"[M+Na]+")
    assert result["status"]=="unavailable" and result["rows"]==[]
