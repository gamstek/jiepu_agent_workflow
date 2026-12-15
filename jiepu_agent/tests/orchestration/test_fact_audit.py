"""Fact-card coverage semantics and operator-reviewed family backtracking."""
import json
import csv

import httpx
import pytest
from pydantic import ValidationError

from macfin.orchestration.spectrum.calculations import FactCardBuilder,ToolRunner
from macfin.orchestration.spectrum.family_review import FamilyReviews,family_review_check
from macfin.orchestration.core.real_nodes import RuleRetriever
from macfin.orchestration.core.schemas import FactCard,Stage
from macfin.orchestration.core.state import WorkflowState,spectrum_input_hash
from test_real_integration import ModelTransport,SETTINGS,service,spectrum


def build_card(max_formulas=12):
    runner=ToolRunner();source=spectrum()
    state=WorkflowState.from_spectrum(run_id="audit",spectrum=source).validated_update(current_attempt_id="audit:S1:1")
    return FactCardBuilder(runner,max_formulas=max_formulas)(state).fact_card,runner


def test_card_records_scope_truncation_and_every_peak_formula_pair():
    card,runner=build_card(max_formulas=1)
    assert card.schema_version=="0.3"
    assert card.formula_search.total_found==sum(s.total_found for s in card.formula_searches)
    assert len(card.formula_search.omitted)==card.formula_search.total_found-len(card.formula_candidates)
    assert len(card.fragment_computations)==len(card.spectrum.peaks)*len(card.formula_candidates)
    assert {r.status.value for r in card.fragment_computations}=={"available","no_match","not_run"}
    assert card.formula_candidates[0].neutral_ppm_abs is not None
    assert card.formula_candidates[0].theoretical_precursor_mz is not None
    assert not any(r["tool"]=="calc_exact_mass" for r in runner.records)
    assert all(f.theoretical_mz is not None for f in card.fragment_formula_candidates)
    assert card.complementary_search.status in ("available","no_match")
    assert next(r for r in card.input_fields if r.field=="instrument").source=="missing"


def test_card_rejects_false_coverage_status_and_unaccounted_truncation():
    card,_=build_card(max_formulas=1)
    raw=card.model_dump(mode="json")
    row=next(r for r in raw["fragment_computations"] if r["status"]=="no_match")
    row["status"]="available"
    with pytest.raises(ValidationError,match="status disagrees"):FactCard.model_validate(raw)
    raw=card.model_dump(mode="json");raw["formula_search"]["omitted"]=[]
    with pytest.raises(ValidationError,match="counts"):FactCard.model_validate(raw)


def review_record(source,fid="f1"):
    rules=RuleRetriever().retrieve(Stage.SCAFFOLD,["C15H10O4"],"[M+H]+")
    rid=next(e.evidence_id for e,_ in rules if e.reference.startswith("skills/"))
    return dict(review_id="synthetic-review",input_hash=spectrum_input_hash(source),family_id="flavonoid",
        formula_candidate_ids=[fid],peak_ids=["p0002"],evidence_refs=["call-0001"],rule_refs=[rid],
        reviewer="TEST FIXTURE ONLY",reason="Synthetic reviewed exclusion to test routing, not a chemical claim",
        decision="reviewed_family_contradiction")


@pytest.mark.parametrize("invalid",["input","formula","peak","evidence","rule"])
def test_family_review_rejects_wrong_input_scope_or_references(invalid):
    r=review_record(spectrum())
    kwargs=dict(input_hash=r["input_hash"],active_formula_ids=["f1"],scaffolds=[dict(candidate_id="sc",family_id="flavonoid")],
        peak_ids=["p0002"],evidence_ids=["call-0001"],rule_ids=r["rule_refs"])
    key={"input":"input_hash","formula":"formula_candidate_ids","peak":"peak_ids","evidence":"evidence_refs","rule":"rule_refs"}[invalid]
    r[key]="0"*64 if invalid=="input" else ["unknown"]
    result=family_review_check(**kwargs,reviews=dict(reviews=[r]))
    assert result["rows"][0]["status"]=="unknown" and result["rejected_reviews"]


def test_real_s4_node_routes_reviewed_family_veto_back_to_s3(tmp_path):
    source=spectrum();card,_=build_card()
    fid=next(f.candidate_id for f in card.formula_candidates if f.formula=="C15H10O4")
    review=tmp_path/"review.json";review.write_text(json.dumps(dict(reviews=[review_record(source,fid)])),encoding="utf-8")
    remote=ModelTransport();seen=[]
    def transport(request):
        body=json.loads(request.content);schema=json.loads(body["messages"][0]["content"].split("JSON Schema:\n")[1])
        payload=json.loads(body["messages"][1]["content"])
        if schema["title"]=="ScaffoldChoice":
            seen.append(payload)
            if payload["excluded_families"]:
                return httpx.Response(200,json={"choices":[{"message":{"content":json.dumps(dict(candidates=[],unresolved=[dict(question="synthetic alternative unavailable")]))}}]})
        response=remote(request)
        if schema["title"]=="ScaffoldChoice":
            data=response.json();answer=json.loads(data["choices"][0]["message"]["content"])
            answer["alternative_family_ids"]=["anthraquinone"]
            data["choices"][0]["message"]["content"]=json.dumps(answer)
            return httpx.Response(200,json=data)
        return response
    run=service(tmp_path/"run",transport,family_review_path=review)
    run.run(source,run_id="reviewed-backtrack")
    assert run.latest.backtrack_count==1 and run.latest.excluded_family_ids==("flavonoid",)
    stages=[a.stage_id for a in run.latest.attempt_history]
    assert stages[:5]==[Stage.FACTS,Stage.FORMULA,Stage.RETRIEVAL,Stage.SCAFFOLD,Stage.MODIFICATION]
    assert stages[-1]==Stage.REPORT and all(stage==Stage.SCAFFOLD for stage in stages[5:-1])
    assert 1 <= len(stages[5:-1]) <= run.latest.policy.max_retries_per_stage
    veto=next(a.result for a in run.latest.attempt_history if a.stage_id==Stage.MODIFICATION)
    assert veto.candidates[0].consistency_checks[0].failure_scope=="family"
    assert seen[1]["allowed_backtrack_families"]==["anthraquinone"]
    assert sum(r["tool"]=="enumerate_formulas" for r in run.runner.records)==len(card.precursor_hypotheses)
    assert run.latest.validation_report.decision=="abstain"
    assert "人工审阅" in (tmp_path/"run"/"audit_report.md").read_text(encoding="utf-8")


def test_empty_review_policy_never_excludes_a_family(tmp_path):
    run=service(tmp_path,ModelTransport());run.run(spectrum(),run_id="no-default-veto")
    assert not run.latest.backtrack_count
    assert run.latest.modification_assessment.family_checks[0].status=="unknown"
    assert run.latest.validation_report.decision=="candidate_set"


def test_changing_review_policy_refuses_resume_without_overwriting_logs(tmp_path):
    review=tmp_path/"review.json";review.write_text('{"reviews":[]}',encoding="utf-8")
    folder=tmp_path/"run";service(folder,ModelTransport(),family_review_path=review).run(spectrum(),run_id="policy-guard",single_step=True)
    before=(folder/"workflow.json").read_bytes()
    review.write_text(json.dumps(dict(reviews=[review_record(spectrum())])),encoding="utf-8")
    with pytest.raises(ValueError,match="已变化"):service(folder,ModelTransport(),family_review_path=review).resume()
    assert (folder/"workflow.json").read_bytes()==before


def test_offline_export_uses_only_spectrum_input_and_never_overwrites(tmp_path):
    from macfin.orchestration.spectrum.export_fact_cards import export
    source=tmp_path/"source.csv"
    with source.open("w",encoding="utf-8",newline="") as handle:
        writer=csv.DictWriter(handle,fieldnames=["input","smiles","mother_core"])
        writer.writeheader();writer.writerow(dict(input=spectrum().raw_text,smiles="REFERENCE_MUST_NOT_LEAK",mother_core="REFERENCE_MUST_NOT_LEAK"))
    output=tmp_path/"cards"
    result=export(source,output,1)
    assert result["generated_count"]==1 and not result["reference_columns_used"] and result["model_calls"]==0
    for name in ("fact_card.json","fact_card_summary.json","fact_card_evidence.json","input.txt","tool_calls.json"):
        assert "REFERENCE_MUST_NOT_LEAK" not in (output/"01"/name).read_text(encoding="utf-8")
    from macfin.orchestration.core.schemas import FactCard
    from macfin.orchestration.llm.shared_context import compact_fact_card
    evidence=json.loads((output/"01/fact_card_evidence.json").read_text(encoding="utf-8"))
    summary=json.loads((output/"01/fact_card_summary.json").read_text(encoding="utf-8"))
    assert summary==compact_fact_card(FactCard.model_validate(evidence))
    assert evidence==json.loads((output/"01/fact_card.json").read_text(encoding="utf-8"))
    assert result["samples"][0]["summary_file"]=="01/fact_card_summary.json"
    assert "01/fact_card_summary.json" in (output/"README.md").read_text(encoding="utf-8")
    assert (output/"01/input.txt").read_text(encoding="utf-8").startswith(">compound")
    with pytest.raises(ValueError,match="已存在"):export(source,output,1)


def test_offline_export_does_not_count_duplicate_spectra_as_new_examples(tmp_path):
    from macfin.orchestration.spectrum.export_fact_cards import export
    source=tmp_path/"source.csv"
    with source.open("w",encoding="utf-8",newline="") as handle:
        writer=csv.DictWriter(handle,fieldnames=["input"]);writer.writeheader()
        writer.writerow(dict(input=spectrum().raw_text));writer.writerow(dict(input=spectrum().raw_text))
    with pytest.raises(ValueError,match="不同谱图"):export(source,tmp_path/"cards",2)
    assert not (tmp_path/"cards").exists()


@pytest.mark.parametrize("stage",[Stage.FORMULA,Stage.SCAFFOLD,Stage.MODIFICATION,Stage.ASSEMBLY])
def test_each_stage_receives_its_protocol_and_preferred_rule(stage):
    from macfin.orchestration.llm.protocol import RULE_PRIORITIES
    retriever=RuleRetriever()
    preferred=RULE_PRIORITIES[stage][0]
    retriever.files=[(preferred,"# 通用规则\nscoped evidence"),("other/rules/other.md","# 通用\nunrelated")]
    result=retriever.retrieve(stage,["scoped","hexosyl","methoxy"],"[M+H]+")
    assert result[0][0].reference.endswith("#"+stage.value)
    assert any(e.reference=="skills/"+preferred for e,_ in result)
    assert len(result)<=3


def test_negative_mode_retrieval_excludes_positive_rules():
    retriever=RuleRetriever()
    retriever.files=[("x/rules/positive.md","# 正离子\nneedle needle needle"),
        ("x/rules/negative.md","# 负离子\nneedle")]
    result=retriever.retrieve(Stage.SCAFFOLD,["needle"],"[M-H]-")
    assert len(result)==2 and result[1][0].reference.endswith("negative.md")
