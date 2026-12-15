"""S6 synthesis is informative but cannot change program verdicts or evidence."""
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from pydantic import ValidationError

from macfin.orchestration.spectrum.calculations import TOOLS,ToolRunner
from macfin.orchestration.llm.context_policy import STAGE_TOOLS,SKILL_POLICY,skill_eligibility,workflow_catalog
from macfin.orchestration.core.real_nodes import RuleRetriever
from macfin.orchestration.core.schemas import CandidateAssessment,Stage
from macfin.orchestration.llm.stage_input import project_stage_input
from macfin.orchestration.reporting.evidence_display import build_evidence_index
from macfin.orchestration.reporting.report_compaction import _rules
from test_real_integration import ModelTransport,service,spectrum


def rewrite_s6(remote,change):
    def handler(request):
        response=remote(request)
        body=json.loads(request.content)
        schema=json.loads(body["messages"][0]["content"].split("JSON Schema:\n")[1])
        if schema["title"]=="ReportSynthesis":
            data=response.json();answer=json.loads(data["choices"][0]["message"]["content"])
            change(answer)
            data["choices"][0]["message"]["content"]=json.dumps(answer)
            return httpx.Response(200,json=data)
        return response
    return handler


def test_s6_analysis_and_audit_are_separate_and_preserve_program_verdict(tmp_path):
    remote=ModelTransport();run=service(tmp_path,remote);text=run.run(spectrum(),run_id="synthesis")
    report=run.latest.validation_report
    assert len(remote.calls)==5 and report.synthesis_status=="completed"
    assert report.selected_structure_ids==("str1",)
    assert report.synthesis.candidate_assessments[0].confidence_source=="model_self_assessment"
    assert not report.synthesis.candidate_assessments[0].calibrated
    assert "候选排序与置信度" in text and "未经过统计校准" in text and "40%" in text
    assert "|p0096|" not in text
    audit=(tmp_path/"audit_report.md").read_text(encoding="utf-8")
    assert "|p0095|" in audit and "未纳入本轮计算" in audit
    assert "Synthetic S6 synthesis" not in audit


@pytest.mark.parametrize("corruption",["verdict","candidate","citation","calibration"])
def test_bad_synthesis_has_bounded_retries_and_cannot_remove_valid_structures(tmp_path,corruption):
    def corrupt(answer):
        if corruption=="verdict":answer["decision"]="confirmed"
        if corruption=="candidate":answer["candidate_assessments"][0]["target_id"]="invented-structure"
        if corruption=="citation":answer["headline_evidence_refs"]=["invented-evidence"]
        if corruption=="calibration":answer["candidate_assessments"][0]["calibrated"]=True
    remote=ModelTransport();run=service(tmp_path,rewrite_s6(remote,corrupt))
    run.run(spectrum(),run_id="guarded-synthesis")
    assert len(remote.calls)==7
    assert sum(a.stage_id==Stage.REPORT for a in run.latest.attempt_history)==3
    assert run.latest.validation_report.decision=="candidate_set"
    assert run.latest.validation_report.selected_structure_ids==("str1",)
    assert run.latest.validation_report.synthesis_status=="unavailable"
    assert run.latest.validation_report.synthesis is None


def test_s6_analyzes_partial_results_without_inventing_a_deliverable_structure(tmp_path):
    remote=ModelTransport()
    def handler(request):
        response=remote(request)
        body=json.loads(request.content)
        schema=json.loads(body["messages"][0]["content"].split("JSON Schema:\n")[1])
        if schema["title"]=="ModificationChoice":
            return httpx.Response(200,json={"choices":[{"message":{"content":'{"candidates":[]}'}}]})
        return response
    run=service(tmp_path,handler);run.run(spectrum(),run_id="partial-synthesis")
    assert run.latest.validation_report.decision=="abstain"
    assert run.latest.validation_report.synthesis_status=="completed"
    assert not run.latest.validation_report.selected_structure_ids
    payload=json.loads(remote.calls[-1]["messages"][1]["content"])
    assert not payload["structures"] and payload["program_verdict"]["decision"]=="abstain"
    assert all(t["target_kind"]!="structure" for t in payload["report_targets"])


def test_stage_tool_permissions_are_enforced_before_execution_or_cache(tmp_path):
    runner=ToolRunner()
    runner.call("enumerate_formulas",neutral_mass=254)
    runner.begin_attempt("permissions:S2:1")
    with pytest.raises(PermissionError,match="S2"):
        runner.call("enumerate_formulas",neutral_mass=254)
    assert len(runner.records)==1
    runner.call("calc_exact_mass",formula="C15H10O4")
    runner.call("formula_program_checks",formulas=[],adduct="[M+H]+",observed_status="missing_input")
    assert [record["stage"] for record in runner.records[-2:]]==["S2","S2"]


def test_catalog_covers_all_registered_tools_and_all_project_skill_packages():
    catalog=workflow_catalog()
    assert {r["tool"] for r in catalog["tools"]}==set(TOOLS)
    skills=Path(__file__).resolve().parents[2]/"skills"
    assert set(SKILL_POLICY)=={p.parent.name for p in skills.glob("*/SKILL.md")}
    assert len(SKILL_POLICY)==23
    assert STAGE_TOOLS[Stage.REPORT]==()


@pytest.mark.parametrize("archived", [False, True])
def test_stage_protocol_source_is_traceable_and_deduplicated(archived):
    evidence, text = RuleRetriever().retrieve(Stage.SCAFFOLD, [], "[M+H]+")[0]
    path, stage = evidence.reference.split("#")
    assert stage == "S3"
    assert (Path(__file__).resolve().parents[2] / "macfin" / path).is_file()
    if archived:
        evidence = evidence.model_copy(update={"reference": "orchestration/protocol.py#S3"})
    protocol = dict(evidence_id=evidence.evidence_id, source=evidence.reference, excerpt=text)
    skill = dict(evidence_id="other", source="skills/example/rules/protocol.md", excerpt="# Rule\nExample")
    state = SimpleNamespace(facts_result=None, evidence_registry=(evidence,),
                            scaffold_assessment=None, modification_assessment=None)
    assert build_evidence_index(state)[0]["label"] == "阶段判谱协议 S3"

    payload = dict(fact_card=dict(peaks=[]), rules=[protocol, skill])
    view = project_stage_input(payload)
    assert view["stage_protocols_in_system"] == [dict(evidence_id=evidence.evidence_id, source=evidence.reference)]
    assert view["rules"] == [skill]
    _rules(payload, state, retry_level=0)
    assert payload["rules"] == [skill]
    assert payload["report_rule_selection"]["deferred"][0]["evidence_id"] == evidence.evidence_id


def test_package_polarity_blocks_a_negative_skill_even_with_generic_rule_title():
    retriever=RuleRetriever()
    retriever.files=[("flavonoid-proanthocyanidin-gallate-esi/rules/gallate.md","# Generic\ngalloyl gallate"),
        ("msms-decode/rules/ch2-basic-rules.md","# Generic\ngalloyl")]
    result=retriever.retrieve(Stage.MODIFICATION,["galloyl"],"[M+H]+")
    assert not any("gallate-esi" in e.reference for e,_ in result)
    assert any("极性" in s for s in retriever.last_selection["excluded_skills"])


def test_instrument_skill_requires_declared_capability_and_reference_skills_stay_unavailable():
    assert not skill_eligibility("flavonoid-dart-msms",Stage.SCAFFOLD,["flavone DART"],"[M+H]+")[0]
    assert skill_eligibility("flavonoid-dart-msms",Stage.SCAFFOLD,["flavone"],"[M+H]+",["dart_instrument"])[0]
    assert not skill_eligibility("flavonoid-qsrr-rt",Stage.REPORT,["flavone"],"[M+H]+")[0]


def test_actual_model_packets_record_legacy_sources_and_only_stage_context(tmp_path):
    remote=ModelTransport();run=service(tmp_path,remote);run.run(spectrum(),run_id="injection-audit")
    for call in remote.calls:
        assert "tools" not in call
        payload=json.loads(call["messages"][1]["content"])
        manifest=payload["context_manifest"]
        stage=Stage(manifest["stage"])
        assert manifest["tool_policy"]==list(STAGE_TOOLS[stage])
        assert manifest["legacy_prompt_sources"]
        assert len(manifest["injected_rules"])<=manifest["rule_file_budget"]
        assert sum(r["characters"] for r in manifest["injected_rules"])<=manifest["total_rule_character_budget"]
        assert all(r["section_boundary_preserved"] for r in manifest["injected_rules"])
        for source in manifest["legacy_prompt_sources"]:
            assert (Path(__file__).resolve().parents[2]/source["source"].split("#")[0]).is_file()
    for call in run.runner.records:
        assert call["tool"] in STAGE_TOOLS[Stage(call["stage"])]
    final=json.loads(remote.calls[-1]["messages"][1]["content"])
    assert len(final["context_manifest"]["inherited_rules"])<=4
    assert all(r["source"].startswith("skills/") for r in final["context_manifest"]["inherited_rules"])


def test_original_specialist_prompts_and_skeleton_chain_are_reused_without_importing_agents():
    from macfin.orchestration.llm.legacy_prompts import original_analysis
    from macfin.orchestration.llm.protocol import STAGE_INSTRUCTIONS
    for stage in (Stage.FORMULA,Stage.SCAFFOLD,Stage.MODIFICATION,Stage.ASSEMBLY,Stage.REPORT):
        original=original_analysis(stage)
        assert original and all(item["text"] in STAGE_INSTRUCTIONS[stage] for item in original)
    sources={r["source"] for r in original_analysis(Stage.REPORT)}
    assert "main_multi_agent.py#SKELETON_CLASS_CHEATSHEET" in sources


def test_non_methoxy_candidates_do_not_receive_pmf_identification_limits():
    assert not skill_eligibility("flavonoid-pmf-msms",Stage.REPORT,["flavan-3-ol","galloyl","hydroxy"],"[M+H]+")[0]
    assert skill_eligibility("flavonoid-pmf-msms",Stage.REPORT,["isoflavone","methoxy"],"[M+H]+")[0]
    retriever=RuleRetriever()
    for stage in (Stage.ASSEMBLY,Stage.REPORT):
        result=retriever.retrieve(stage,["flavan-3-ol","galloyl","hydroxy"],"[M+H]+")
        assert not any("flavonoid-pmf-msms" in e.reference for e,_ in result)


def test_s6_rechecks_inherited_rule_applicability():
    from macfin.orchestration.reporting.reporting import inherited_rule_excerpts
    from macfin.orchestration.core.schemas import Evidence
    source="skills/flavonoid-pmf-msms/rules/identification-limits.md"
    evidence=[Evidence(evidence_id="pmf",kind="rule",reference=source)]
    records=[dict(stage="S3",request=dict(messages=[dict(content=json.dumps(dict(rules=[dict(evidence_id="pmf",source=source,excerpt="PMF only")])))]))]
    assert not inherited_rule_excerpts(records,evidence,terms=["flavan-3-ol","galloyl"],adduct="[M+H]+")
    assert inherited_rule_excerpts(records,evidence,terms=["methoxy"],adduct="[M+H]+")


def test_s6_packet_preserves_direct_compositions_when_library_has_no_match():
    from macfin.orchestration.spectrum.calculations import FactCardBuilder
    from macfin.orchestration.spectrum.analysis_tools import formula_loss_candidates
    from macfin.orchestration.core.schemas import FormulaAssessment,ScaffoldAssessment,FragmentRelationships,Evidence
    from macfin.orchestration.core.state import WorkflowState
    from macfin.orchestration.reporting.reporting import report_packet
    state=WorkflowState.from_spectrum(run_id="precursor-evidence",spectrum=spectrum("ZGC0001-204060")).validated_update(current_attempt_id="precursor-evidence:S1:1")
    facts=FactCardBuilder(ToolRunner())(state);card=facts.fact_card
    f=next(f for f in card.formula_candidates if f.formula=="C22H18O11")
    data=formula_loss_candidates([f.model_dump(mode="json")],
        [f.model_dump(mode="json") for f in card.fragment_formula_candidates],
        [n.model_dump(mode="json") for n in card.neutral_losses],"[M+H]+")
    state=state.validated_update(facts_result=facts,
        formula_assessment=FormulaAssessment(attempt_id="s2",status="partial",active_formula_ids=(f.candidate_id,)),
        scaffold_assessment=ScaffoldAssessment(attempt_id="s3",status="partial",fragment_relationships=FragmentRelationships(scope="calculated fixture",formula_loss_candidates=data["rows"])))
    payload=report_packet(state,"abstain",(),(),[],{},Evidence(evidence_id="input",kind="input",reference="test"))
    table=payload["derived_precursor_losses"]
    formulas={dict(zip(table["columns"],row,strict=True))["loss_formula"] for row in table["rows"]}
    assert {"C7H4O4","C7H6O5"}<=formulas
    assert payload["precursor_losses"]
    assert payload["complementary_ions"]
    state=state.validated_update(scaffold_assessment=ScaffoldAssessment(attempt_id="s3",status="partial",
        fragment_relationships=FragmentRelationships(scope="computed without composition hits")))
    empty=report_packet(state,"abstain",(),(),[],{},Evidence(evidence_id="input",kind="input",reference="test"))
    assert empty["program_evidence_availability"]["direct_loss_compositions"]["status"]=="no_match"


def test_s6_repairs_a_missing_pair_claim_without_recomputing_chemistry(tmp_path):
    attempts=0
    def change(answer):
        nonlocal attempts
        attempts+=1
        if attempts==1:answer["sections"][3]["statements"][0]["text"]="缺少互补离子对证据"
    remote=ModelTransport();run=service(tmp_path,rewrite_s6(remote,change))
    run.run(spectrum(),run_id="presence-review")
    assert attempts==2 and run.latest.validation_report.synthesis_status=="completed"
    assert sum(r["tool"]=="enumerate_formulas" for r in run.runner.records)==len(run.latest.facts_result.fact_card.precursor_hypotheses)
    assert run.latest.validation_report.selected_structure_ids==("str1",)


def test_machine_result_uses_selected_structure_lineage_not_all_upstream_candidates(tmp_path):
    remote=ModelTransport()
    def handler(request):
        response=remote(request);body=json.loads(request.content)
        schema=json.loads(body["messages"][0]["content"].split("JSON Schema:\n")[1])
        payload=json.loads(body["messages"][1]["content"])
        data=response.json();answer=json.loads(data["choices"][0]["message"]["content"])
        if schema["title"]=="FormulaChoice":
            answer["active_formula_ids"]=[r["candidate_id"] for r in payload["formula_program_checks"]["candidates"] if r["eligible"]]
        if schema["title"]=="ScaffoldChoice":
            second=dict(answer["candidates"][0],candidate_id="sc2",family_id="anthraquinone",subtype="anthraquinone")
            answer["candidates"].append(second)
        data["choices"][0]["message"]["content"]=json.dumps(answer)
        return httpx.Response(200,json=data)
    run=service(tmp_path,handler);text=run.run(spectrum(),run_id="selected-lineage")
    assert len(run.latest.formula_assessment.active_formula_ids)>1
    assert len(run.latest.scaffold_assessment.candidates)==2
    batch=json.loads(text.split("<batch_result>")[1].split("</batch_result>")[0])
    assert batch["molecular_formula"]=="C15H10O4"
    assert batch["mother_core"]=="isoflavone"
