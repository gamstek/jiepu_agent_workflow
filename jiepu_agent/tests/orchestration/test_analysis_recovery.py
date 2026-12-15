"""Regression for missing rules, partial peak analysis and report fact errors."""
import json

import httpx
import pytest

from macfin.orchestration.spectrum.calculations import validate_structure
from macfin.orchestration.core.real_nodes import RuleRetriever
from macfin.orchestration.llm.rule_context import complete_sections
from macfin.orchestration.core.schemas import Stage,ReportSynthesis
from macfin.orchestration.reporting.reporting import validate_synthesis
from test_real_integration import ModelTransport,service,spectrum


def test_pmf_rules_include_full_loss_definitions_not_just_screen_and_limits():
    retriever=RuleRetriever()
    rules=retriever.retrieve(Stage.MODIFICATION,["flavone","methoxy","hexosyl"],"[M+H]+")
    text=next(t for e,t in rules if e.reference.endswith("pmf-flavone-dpi.md"))
    assert "## 规则 FD-1" in text and "## 规则 FD-2" in text
    assert "30.0469" in text and "43.0184" in text
    assert sum(r["characters"] for r in retriever.last_selection["injected_rules"])<=16000
    assert all(r["section_boundary_preserved"] for r in retriever.last_selection["injected_rules"])


def test_requested_topic_can_activate_an_appropriate_rule_without_filename_access():
    retriever=RuleRetriever()
    rules=retriever.retrieve(Stage.MODIFICATION,["C21H22O8"],"[M+H]+",requested_topics=("pmf_fragmentation",))
    assert any(e.reference.endswith("pmf-flavone-dpi.md") for e,_ in rules)
    wrong=retriever.retrieve(Stage.MODIFICATION,["C21H22O8"],"[M-H]-",requested_topics=("pmf_fragmentation",))
    assert not any("flavonoid-pmf-msms" in e.reference for e,_ in wrong)


def test_rule_sections_are_never_cut_mid_definition():
    full="# Title\n\n## Rule A\ncondition\n\nconclusion\n\n## Rule B\n"+"word "*100
    excerpt,headings,omitted=complete_sections(full,["Rule B"],90)
    assert "word" not in excerpt and "conclusion" in excerpt and omitted
    assert all(heading in full for heading in headings)


def test_focused_repair_with_valid_partial_evidence_can_generate_candidates(tmp_path):
    remote=ModelTransport(omit_peak_assignments=True);s4=0;counts=[]
    def handler(request):
        nonlocal s4
        response=remote(request);body=json.loads(request.content)
        title=json.loads(body["messages"][0]["content"].split("JSON Schema:\n")[1])["title"]
        if title!="ModificationChoice":return response
        s4+=1
        if s4==1:return response
        payload=json.loads(body["messages"][1]["content"]);target=payload["repair_task"]["targets"][0]
        rows=target["unexplained_peaks"];counts.append(len(rows))
        assert payload["previous_attempt"]["program_outputs"]
        data=response.json();answer=json.loads(data["choices"][0]["message"]["content"])
        selected=rows[:-1] if s4==2 else rows
        assert selected
        answer["candidates"][0]["peak_assignments"]=[dict(peak_id=r["peak"]["peak_id"],
            fragment_candidate_id=r["fragment_candidates"][0]["candidate_id"],channel="synthetic repair hypothesis",
            rule_refs=[payload["rules"][0]["evidence_id"]]) for r in selected]
        data["choices"][0]["message"]["content"]=json.dumps(answer)
        return httpx.Response(200,json=data)
    run=service(tmp_path,handler);run.run(spectrum(),run_id="repair-strong")
    attempts=[a for a in run.latest.attempt_history if a.stage_id==Stage.MODIFICATION]
    assert [a.outcome for a in attempts]==["failed","partial"]
    assert len(counts)==1 and counts[0]>1
    assert len(run.latest.modification_assessment.candidates[0].peak_audit.unexplained_strong_peak_ids)==1
    assert run.latest.validation_report.selected_structure_ids==("str1",)
    assert sum(r["tool"]=="enumerate_formulas" for r in run.runner.records)==len(run.latest.facts_result.fact_card.precursor_hypotheses)


def test_failed_repair_budget_preserves_unknown_peaks_and_exits_without_structure(tmp_path):
    run=service(tmp_path,ModelTransport(omit_peak_assignments=True));run.run(spectrum(),run_id="no-peak-repair")
    attempts=[a for a in run.latest.attempt_history if a.stage_id==Stage.MODIFICATION]
    assert len(attempts)==3 and attempts[-1].outcome=="partial"
    assert run.latest.modification_assessment.candidates[0].peak_audit.unexplained_strong_peak_ids
    assert run.latest.validation_report.decision=="abstain"
    assert not any(a.stage_id==Stage.ASSEMBLY for a in run.latest.attempt_history)
    assert not run.latest.excluded_family_ids


@pytest.mark.parametrize("text",["S4未执行。","isoflavone未进入S4。","六甲氧基对应heptamethoxyflavone。"])
def test_report_rejects_false_program_facts_and_inconsistent_count_labels(tmp_path,text):
    remote=ModelTransport();run=service(tmp_path,remote);run.run(spectrum(),run_id="report-facts")
    payload=json.loads(remote.calls[-1]["messages"][1]["content"])
    answer=run.latest.validation_report.synthesis.model_dump(mode="json")
    answer["sections"][0]["statements"][0]["text"]=text
    with pytest.raises(ValueError):validate_synthesis(ReportSynthesis(**answer),payload)


def test_report_can_describe_limits_and_compare_different_substitution_counts(tmp_path):
    remote=ModelTransport();run=service(tmp_path,remote);run.run(spectrum(),run_id="report-qualification")
    payload=json.loads(remote.calls[-1]["messages"][1]["content"])
    answer=run.latest.validation_report.synthesis.model_dump(mode="json")
    answer["sections"][0]["statements"][0]["text"]="不能声称S4未执行。六甲氧基与七甲氧基是不同候选。"
    fact=payload["program_facts"][0];answer["program_fact_assertions"]=[dict(fact_id=fact["fact_id"],value=fact["value"])]
    validate_synthesis(ReportSynthesis(**answer),payload)
    answer["program_fact_assertions"][0]["value"]="wrong"
    with pytest.raises(ValueError):validate_synthesis(ReportSynthesis(**answer),payload)


@pytest.mark.parametrize("smiles,formula,formula_match",[("C.C","C2H8",True),("[NH4+]","H4N",False)])
def test_delivery_checks_distinguish_legal_smiles_from_neutral_single_molecule(smiles,formula,formula_match):
    result=validate_structure(smiles,formula)
    assert result["smiles_valid"] and result["formula_match"]==formula_match and result["molecule_scope"]=="fail"


def test_original_claimed_equivalent_smiles_are_individually_checked():
    first=validate_structure("COc1ccc(cc1OC)-c1cc(=O)c2c(OC)c(OC)c(OC)c(OC)c2o1","C21H22O8",core_subtype="flavone")
    second=validate_structure("COc1cc(ccc1OC)c1oc(=O)c2c(OC)c(OC)c(OC)c(OC)c2c1","C21H22O8",core_subtype="flavone")
    assert first["formula_match"] and second["formula_match"]
    assert first["core_match"]=="pass" and second["core_match"]=="fail" and first["smiles"]!=second["smiles"]
