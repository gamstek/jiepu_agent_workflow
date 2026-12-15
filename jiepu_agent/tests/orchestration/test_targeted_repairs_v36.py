"""Three bounded offline checks; no real model, log replay or batch spectra."""
import json
from types import SimpleNamespace

import httpx
import pytest
from pydantic import BaseModel, ConfigDict

from macfin.orchestration.llm.response_repair import parse_content, remove_benign_candidate_metadata, scalar_tokens
from macfin.orchestration.llm.model_client import JsonModelClient, ModelSettings
from macfin.orchestration.core.workflow import RetryableNodeError
from macfin.orchestration.core.schemas import Stage, CheckResult, ModificationCandidate, PeakAudit, PeakAuditRow, PeakAssignment
from macfin.orchestration.scaffold.scaffold_constraints import core_element_excess, scaffold_fingerprint
from macfin.orchestration.spectrum.analysis_tools import evaluate_scaffold
from macfin.orchestration.assembly.modification_scope import modification_scope, scope_modification_payload, closed_submission
from macfin.orchestration.core.real_nodes import modification_repair_needed


def test_local_repairs_preserve_chemical_values_and_only_remove_known_metadata():
    source=r'{"candidates":[{"candidate_id":"sc1","formula":"C18H16O7","smiles":"COc1cc(O)ccc1","note":"a,}b","confidence_source":"model_self_assessment","calibrated":false,}],"ppm":19.93,}'
    data, normalized, fixes=parse_content(source)
    assert fixes==["trailing_comma"]
    assert scalar_tokens(source)==scalar_tokens(normalized)
    assert data["candidates"][0]["note"]=="a,}b" and data["ppm"]==19.93
    assert len(remove_benign_candidate_metadata(data,"ScaffoldChoice"))==2
    assert data["candidates"][0]["formula"]=="C18H16O7"
    data["candidates"][0]["calibrated"]=True
    assert not remove_benign_candidate_metadata(data,"ScaffoldChoice")
    assert data["candidates"][0]["calibrated"] is True
    assert scalar_tokens(normalized)!=scalar_tokens(normalized.replace("19.93","0.0"))
    assert parse_content('{"formula":"C18H16O7"')[0]==dict(formula="C18H16O7")
    assert parse_content('{"formula":"C18H16O7')[0]==dict(formula="C18H16O7")
    with pytest.raises(ValueError):parse_content('{"formula":')
    assert not remove_benign_candidate_metadata(dict(candidates=None),"ScaffoldChoice")
    assert scalar_tokens('{"value":[1]}',include_containers=True)!=scalar_tokens('{"value":1}',include_containers=True)


def test_syntax_failure_uses_next_attempt_for_format_only_and_rejects_changed_values():
    class Reply(BaseModel):
        model_config=ConfigDict(extra="forbid")
        value:int
        note:str
    for repaired, accepted in [('{"value":1,"note":"same"}',True),('{"value":2,"note":"same"}',False)]:
        requests=[]
        def respond(request):
            requests.append(json.loads(request.content))
            content='{"value":1,,"note":"same"}' if len(requests)==1 else repaired
            return httpx.Response(200,json=dict(choices=[dict(message=dict(content=content),finish_reason="stop")],
                usage=dict(prompt_tokens=10,completion_tokens=5,total_tokens=15)))
        client=JsonModelClient(ModelSettings(base_url="https://example.test",api_key="test",model="offline"),transport=httpx.MockTransport(respond))
        try:
            payload=dict(fact_card={"large_input":"x"*10000})
            client.attempt_id="run:S3:1"
            with pytest.raises(RetryableNodeError):client.request(Stage.SCAFFOLD,"analyze",payload,Reply)
            client.attempt_id="run:S3:2"
            if accepted:assert client.request(Stage.SCAFFOLD,"analyze",payload,Reply).value==1
            else:
                with pytest.raises(RetryableNodeError,match="改动了键/值"):client.request(Stage.SCAFFOLD,"analyze",payload,Reply)
            sent=json.loads(requests[1]["messages"][-1]["content"])
            assert sent["task"]=="json_format_repair" and "fact_card" not in sent
            assert len(requests)==2 and len(client.usage)==2
            assert client.records[-1]["format_repair_for"]==client.records[0]["request_key"]
        finally:client.close()


def test_impossible_core_cannot_be_fixed_by_renaming_and_closed_s4_branch_is_retained():
    proposal=dict(candidate_id="sc1",formula_candidate_id="f1",family_id="flavonoid",subtype="flavone")
    target="C9H12N8O7"
    result=evaluate_scaffold(proposal,dict(rows=[],formula_definitions=[dict(candidate_id="f1",formula=target)]))
    assert result["proposal_failure_code"]=="core_exceeds_target"
    assert result["element_excess"]["C"]==dict(core=15,target=9)
    assert scaffold_fingerprint(proposal,target)==scaffold_fingerprint(dict(proposal,candidate_id="renamed"),target)
    assert not core_element_excess("C16H15N3O7","C15H10O2")
    check=CheckResult(check_id="mod-ready:balance",target_id="mod-ready",status="pass",reason="checked",evidence_refs=("call-1",))
    assignment=PeakAssignment(peak_id="p1",fragment_candidate_id="ff1",channel="composition")
    audit=PeakAudit(target_id="mod-ready",rows=(PeakAuditRow(peak_id="p1",relative_intensity_pct=50,
        is_strong=True,status="proposed",assignment=assignment,checks=(check,),
        evidence_layers=dict(ion_formula="pass",element_difference="pass")),),unexplained_strong_peak_ids=(),evidence_refs=("call-2",))
    ready=ModificationCandidate(candidate_id="mod-ready",scaffold_candidate_id="sc-ready",consistency_checks=(check,),peak_audit=audit)
    parents=[SimpleNamespace(candidate_id=sid,formula_candidate_id="f1",subtype="flavone") for sid in ("sc-ready","sc-open")]
    state=SimpleNamespace(scaffold_assessment=SimpleNamespace(candidates=parents),modification_assessment=SimpleNamespace(candidates=(ready,)),
        facts_result=SimpleNamespace(fact_card=SimpleNamespace(formula_candidates=[SimpleNamespace(candidate_id="f1",formula="C18H16O7")])),attempt_history=[])
    scope=modification_scope(state)
    assert scope["target_scaffold_ids"]==["sc-open"] and scope["retained_candidate_ids"]==["mod-ready"]
    scoped=scope_modification_payload(dict(scaffolds=[dict(candidate_id=p.candidate_id) for p in parents],modifications=[]),state,scope)
    assert [s["candidate_id"] for s in scoped["scaffolds"]]==["sc-open"]
    assert scoped["retained_modifications"][0]["candidate_id"]=="mod-ready"
    assert closed_submission(dict(scaffold_candidate_id="sc-ready",candidate_id="resubmit"),scope)
    assert not closed_submission(dict(scaffold_candidate_id="sc-open",candidate_id="new"),scope)
    assert state.modification_assessment.candidates==(ready,)
    assert not modification_repair_needed(passed=True,incomplete=False,context_requested=True,
        missing_definition=False,reference_errors=False,can_retry=True,branch_errors=False)
    assert modification_repair_needed(passed=True,incomplete=False,context_requested=False,
        missing_definition=False,reference_errors=False,can_retry=True,branch_errors=True)


def test_grammar_repairs_cover_only_unambiguous_punctuation():
    assert parse_content('{"a":1 "b":2}')[0]=={"a":1,"b":2}
    assert parse_content('[1 2 3]')[0]==[1,2,3]
    assert parse_content('{"c":[{"a":1}{"a":2}]}')[0]=={"c":[{"a":1},{"a":2}]}
    assert parse_content('{"candidates":[{"a":1}],"x":[]}')[0]=={"candidates":[{"a":1}],"x":[]}
    assert parse_content('{"a":{"b":[1,2]}')[0]=={"a":{"b":[1,2]}}
    assert parse_content('{"formula":"C18H16O7')[0]==dict(formula="C18H16O7")
    for unrepairable in ('{"a":','{"formula','{"a":1]','{"a":"x\\'):
        with pytest.raises((ValueError,json.JSONDecodeError)):parse_content(unrepairable)


def test_real_6418_char_response_regression_stays_bounded():
    from pathlib import Path
    path=Path(__file__).resolve().parents[3]/"workflow-20261125201347480762.json"
    if not path.exists():pytest.skip("run artifact not present")
    response=json.loads(path.read_text(encoding="utf-8"))["workflow"]["model_calls"][1]["response"]
    assert len(response)==6418
    data,normalized,fixes=parse_content(response)
    assert "inserted_container_closer" in fixes
    assert scalar_tokens(response)==scalar_tokens(normalized)
    assert "candidates" in data and "alternative_family_ids" in data


def test_branch_gaps_and_s5_feedback_name_actual_failures():
    from macfin.orchestration.spectrum.calculations import validate_structure
    from macfin.orchestration.assembly.structure_repair import assembly_repair_task
    from macfin.orchestration.core.real_nodes import branch_gap_details
    from macfin.orchestration.core.schemas import CandidateBranch, StructureCandidate
    core="O=C1CC(c2ccccc2)Oc2ccccc21";target="C18H16O8"
    modifications=[dict(name="methoxy",count=1),dict(name="acetyl",count=1),dict(name="hydroxy",count=4)]
    mod=SimpleNamespace(candidate_id="mod-f",scaffold_candidate_id="scaf-f",core_formula="C15H12O2",
        core_smiles=core,modifications=tuple(modifications))
    scaf=SimpleNamespace(candidate_id="scaf-f",formula_candidate_id="f4",core_smiles=core,
        core_formula="C15H12O2",subtype="flavanone")
    samples=(("wrong-a","COc1ccc(cc1)C2CC(=O)c3c(O)c(O)cc(O)c3O2"),
             ("wrong-b","COc1ccc(C2CC(=O)c3c(OC)c(OC)cc(O)c3O2)cc1"),
             ("invalid","not-a-smiles("))
    records=[];structures=[]
    for index,(name,smiles) in enumerate(samples,1):
        result=validate_structure(smiles,target,core_subtype="flavanone",core_smiles=core,
            core_formula="C15H12O2",modifications=modifications)
        call_id=f"call-{index}";records.append(dict(call_id=call_id,tool="validate_structure",status="success",output=result))
        structures.append(StructureCandidate(candidate_id=f"struct-{name}",modification_candidate_id="mod-f",
            smiles=smiles,generation_source="model",evidence_refs=(call_id,)))
    state=SimpleNamespace(scaffold_assessment=SimpleNamespace(candidates=(scaf,)),
        modification_assessment=SimpleNamespace(candidates=(mod,)),
        facts_result=SimpleNamespace(fact_card=SimpleNamespace(formula_candidates=(SimpleNamespace(candidate_id="f4",formula=target),))),
        formula_review_count=0,
        attempt_history=(SimpleNamespace(stage_id="S5",formula_review_round=0,attempt_number=1,
            result=SimpleNamespace(candidates=tuple(structures))),))
    task=assembly_repair_task(state,records,[r["call_id"] for r in records])["targets"][0]
    assert task["target_formula"]==target
    assert task["expected_modification_equation"]["computed_formula"]==target
    assert "C16H14O6" in task["actual_formulas"] and "C18H18O6" in task["actual_formulas"]
    invalid=[item for item in task["failed_checks"] if item["candidate_id"]=="struct-invalid"][0]["checks"]
    assert invalid[0]["check"]=="smiles_validity" and all(c["check"]!="formula_match" for c in invalid)
    wrong=[item for item in task["failed_checks"] if item["candidate_id"]=="struct-wrong-a"][0]["checks"]
    assert any(c["check"]=="formula_match" and c["element_difference"] for c in wrong)
    audit=PeakAudit(target_id="mod-p",rows=(
        PeakAuditRow(peak_id="p0043",relative_intensity_pct=10,is_strong=True,status="unexplained"),
        PeakAuditRow(peak_id="p0071",relative_intensity_pct=8,is_strong=True,status="unexplained")),
        unexplained_strong_peak_ids=("p0043","p0071"),evidence_refs=("call-1",))
    check=CheckResult(check_id="mod-p:strong_peak_audit",target_id="mod-p",status="unknown",reason="未解释",evidence_refs=("call-1",))
    pending=ModificationCandidate(candidate_id="mod-p",scaffold_candidate_id="scaf-p",
        consistency_checks=(check,),peak_audit=audit,evidence_refs=("call-1",))
    details=branch_gap_details((CandidateBranch(target_id="scaf-no-prop",status="not_proposed",reason="尚无候选"),
        CandidateBranch(target_id="scaf-p",status="pending",reason="未通过")),(pending,))
    assert details[0].endswith("尚无候选，需补母核定义/组成选项")
    assert "strong_peak_audit=unknown" in details[1]
    assert "已解释强峰数=0" in details[1] and "p0043" in details[1]


def test_program_fallback_is_global_only():
    from pathlib import Path
    from macfin.orchestration.core.real_nodes import program_fallback_needed, structure_branch_state
    from macfin.orchestration.core.schemas import StructureCandidate
    path=Path(__file__).resolve().parents[3]/"workflow-20261126101046164715.json"
    if not path.exists():pytest.skip("run artifact not present")
    state=json.loads(path.read_text(encoding="utf-8"))["workflow"]["state"]
    candidates=[StructureCandidate.model_validate(c) for c in state["structure_candidates"]["candidates"]]
    prior=[c for c in candidates if c.generation_source!="program-registered-substituents"]
    assert len(prior)==4
    assert program_fallback_needed(prior,True) is False
    assert program_fallback_needed(prior,False) is False
    assert program_fallback_needed([],True) is True
    status,reason=structure_branch_state([],[],False,True)
    assert status=="budget_exhausted" and "未收敛/预算耗尽" in reason and "非化学否决" in reason


def test_program_fallback_assembles_flavanone_branch_formula():
    from macfin.orchestration.core.real_nodes import program_fallback_needed
    from macfin.orchestration.assembly.structure_assembly import program_assembly
    from macfin.orchestration.spectrum.calculations import validate_structure
    assert program_fallback_needed([],True) is True
    core="O=C1CC(c2ccccc2)Oc2ccccc21"
    modifications=[dict(name="methoxy",count=1),dict(name="acetyl",count=1),dict(name="hydroxy",count=4)]
    built=program_assembly(core,modifications)
    assert built["status"]=="assembled" and built["position_status"]=="hypothesis_not_confirmed"
    result=validate_structure(built["smiles"],"C18H16O8",core_subtype="flavanone",core_smiles=core,
        core_formula="C15H12O2",modifications=modifications)
    assert result["formula_match"] and result["computed_formula"]=="C18H16O8"
    assert result["core_match"]=="pass" and result["molecule_scope"]=="pass"
