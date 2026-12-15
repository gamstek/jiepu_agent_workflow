"""Core-definition errors are repairable proposals, not chemical vetoes."""
import copy
import json
from dataclasses import replace

import httpx
import pytest

from macfin.orchestration.spectrum.analysis_tools import (
    CORE_SMILES,evaluate_scaffold,modification_plan_check,scaffold_screen,
)
from macfin.orchestration.core.schemas import Stage
from test_real_integration import SETTINGS,ModelTransport,service,spectrum
from test_template_fallback import NitrogenModel,nitrogen_spectrum

# The historical transport reads full fact fields and previous_attempt.program_outputs.
DEFINITION_SETTINGS = replace(SETTINGS, s3_context_mode="legacy")


def flavone_screen():
    return scaffold_screen([dict(candidate_id="f2",formula="C21H22O8")],[],"[M+H]+")


def test_registered_selection_uses_program_definition_and_exposes_it_in_catalog():
    screen=flavone_screen()
    proposal=dict(candidate_id="sc",formula_candidate_id="f2",family_id="flavonoid",subtype="flavone")
    result=evaluate_scaffold(proposal,screen)
    assert result["core_formula"]=="C15H10O2" and result["core_smiles"]==CORE_SMILES["flavone"]
    assert result["applicability"]=="applicable"
    assert next(r for r in screen["catalog"] if r["subtype"]=="flavone")["core_smiles"]==CORE_SMILES["flavone"]


@pytest.mark.parametrize("smiles",["O=C1C=COc2ccccc12",CORE_SMILES["isoflavone"]])
def test_wrong_redundant_definition_is_reported_with_registered_repair_not_silently_accepted(smiles):
    proposal=dict(candidate_id="sc",formula_candidate_id="f2",family_id="flavonoid",subtype="flavone",
                  core_formula="C15H10O2",core_smiles=smiles)
    screen=flavone_screen();bad=evaluate_scaffold(proposal,screen)
    assert bad["checks"][0]["status"]=="fail" and not bad["composition_options"]
    assert bad["registered_definition"]["core_smiles"]==CORE_SMILES["flavone"]
    repaired={k:v for k,v in proposal.items() if k not in ("core_formula","core_smiles")}
    good=evaluate_scaffold(repaired,screen)
    assert good["applicability"]=="applicable"
    assert any([(m["name"],m["count"]) for m in o["modifications"]]==[("methoxy",6)] for o in good["composition_options"])


def test_combined_subtypes_are_repair_errors_not_generic_core_identities():
    result=evaluate_scaffold(dict(candidate_id="sc",formula_candidate_id="f2",family_id="flavonoid",
        subtype="flavanone or chalcone"),flavone_screen())
    assert result["checks"][0]["name"]=="subtype_identity" and result["checks"][0]["status"]=="fail"
    assert result["tool_verdict"]!="reject"


def rewrite(remote,change):
    def handler(request):
        response=remote(request);body=json.loads(request.content)
        title=json.loads(body["messages"][0]["content"].split("JSON Schema:\n")[1])["title"]
        payload=json.loads(body["messages"][1]["content"])
        data=response.json();answer=json.loads(data["choices"][0]["message"]["content"])
        change(title,payload,answer)
        data["choices"][0]["message"]["content"]=json.dumps(answer)
        return httpx.Response(200,json=data)
    return handler


def test_registered_core_gets_focused_s3_repair_and_then_reaches_assembly(tmp_path):
    remote=ModelTransport();calls=[]
    def change(title,payload,answer):
        if title!="ScaffoldChoice":return
        calls.append(payload)
        if len(calls)==1:
            answer["candidates"][0].update(core_formula="C15H10O2",core_smiles="O=C1C=COc2ccccc12")
        else:
            feedback=payload["previous_attempt"]
            assert feedback["repair_candidate_ids"]==["sc1"]
            check=feedback["program_outputs"][0]
            assert "screen" not in check["arguments"] and "C9H6O2" in check["output"]["checks"][0]["reason"]
            assert check["output"]["registered_definition"]["core_smiles"]==CORE_SMILES["isoflavone"]
    run=service(tmp_path,rewrite(remote,change),settings=DEFINITION_SETTINGS);run.run(spectrum(),run_id="registered-repair")
    assert [a.outcome for a in run.latest.attempt_history if a.stage_id==Stage.SCAFFOLD]==["failed","partial"]
    assert run.latest.validation_report.selected_structure_ids==("str1",)
    assert run.latest.scaffold_assessment.candidates[0].core_smiles==CORE_SMILES["isoflavone"]
    assert not run.latest.excluded_family_ids and run.latest.backtrack_count==0


def test_incremental_s3_repair_keeps_previously_accepted_candidates_and_peak_evidence(tmp_path):
    remote=ModelTransport();count=0
    def change(title,payload,answer):
        nonlocal count
        if title!="ScaffoldChoice":return
        count+=1
        if count==1:
            bad=copy.deepcopy(answer["candidates"][0]);bad.update(candidate_id="sc2",core_formula="C15H10O2",core_smiles="O=C1C=COc2ccccc12")
            answer["candidates"].append(bad)
        else:
            answer["candidates"][0]["candidate_id"]="sc2"
    run=service(tmp_path,rewrite(remote,change),settings=DEFINITION_SETTINGS);run.run(spectrum(),run_id="incremental-core-repair")
    attempts=[a for a in run.latest.attempt_history if a.stage_id==Stage.SCAFFOLD]
    assert len(attempts)==2
    first=next(c for c in attempts[0].result.candidates if c.candidate_id=="sc1")
    kept=next(c for c in attempts[1].result.candidates if c.candidate_id=="sc1")
    assert kept==first and kept.peak_assignments
    assert {c.candidate_id for c in attempts[1].result.candidates}=={"sc1","sc2"}


def test_generic_core_definition_can_be_repaired_in_s3_without_changing_family(tmp_path):
    remote=NitrogenModel(bad_core=True);count=0
    def change(title,payload,answer):
        nonlocal count
        if title=="ScaffoldChoice":
            count+=1
            if count>1:answer["candidates"][0]["core_smiles"]="c1ccncc1"
    run=service(tmp_path,rewrite(remote,change));run.run(nitrogen_spectrum(),run_id="generic-core-repair")
    assert count==2 and run.latest.validation_report.selected_structure_ids==("str-N",)
    assert not run.latest.excluded_family_ids


def test_exhausted_registered_repair_preserves_class_hypothesis_without_structure(tmp_path):
    # Exercise three failed definitions. Identical retries are discarded before evaluation.
    attempts = iter(("O=C1C=COc2ccccc12", "O=C1CCOc2ccccc12", "O=C1CCc2ccccc21"))
    def change(title,payload,answer):
        if title=="ScaffoldChoice":
            answer["candidates"][0].update(core_formula="C15H10O2",core_smiles=next(attempts))
    run=service(tmp_path,rewrite(ModelTransport(),change),settings=DEFINITION_SETTINGS);run.run(spectrum(),run_id="unrepaired-core")
    assert len([a for a in run.latest.attempt_history if a.stage_id==Stage.SCAFFOLD])==3
    assert run.latest.validation_report.decision=="abstain"
    assert run.latest.scaffold_assessment.candidates[0].subtype=="isoflavone"
    assert not any(a.stage_id==Stage.ASSEMBLY for a in run.latest.attempt_history)
    assert not run.latest.excluded_family_ids


def test_repeated_failed_definition_is_rejected_but_first_hypothesis_remains_in_history(tmp_path):
    def change(title,payload,answer):
        if title=="ScaffoldChoice":
            answer["candidates"][0].update(core_formula="C15H10O2",core_smiles="O=C1C=COc2ccccc12")
    run=service(tmp_path,rewrite(ModelTransport(),change),settings=DEFINITION_SETTINGS)
    run.run(spectrum(),run_id="repeated-core")
    attempts=[a for a in run.latest.attempt_history if a.stage_id==Stage.SCAFFOLD]
    assert len(attempts)==3 and attempts[0].result.candidates[0].subtype=="isoflavone"
    for attempt in attempts[1:]:
        assert not attempt.result.candidates
        assert any("重复提交" in row.reason for row in attempt.result.rejected)
    assert run.latest.validation_report.decision=="abstain"
    assert not any(a.stage_id==Stage.ASSEMBLY for a in run.latest.attempt_history)
    assert not run.latest.excluded_family_ids


def test_balance_does_not_allow_modification_to_replace_parent_core():
    result=modification_plan_check("C15H12O2",[],"C15H12O2",["C15H12O2"],
        inherited_core_formula="C15H10O2")
    assert result["matches"] and result["parent_core_binding"]["status"]=="fail"
    result=modification_plan_check("C4H4N2",[],"C4H4N2",[],validated_core_smiles="n1ncccc1",
        core_subtype="custom-diazine",family_id="alkaloid",inherited_core_formula="C4H4N2",
        inherited_core_smiles="n1ccncc1")
    assert result["generic_core_definition"]["status"]=="pass" and result["parent_core_binding"]["status"]=="fail"


def test_s4_wrong_same_formula_topology_is_retried_instead_of_ignored(tmp_path):
    count=0
    def change(title,payload,answer):
        nonlocal count
        if title=="ModificationChoice":
            count+=1
            if count==1:answer["candidates"][0]["core_smiles"]=CORE_SMILES["flavone"]
    run=service(tmp_path,rewrite(ModelTransport(),change),settings=DEFINITION_SETTINGS);run.run(spectrum(),run_id="bound-parent-core")
    assert count==2 and run.latest.validation_report.selected_structure_ids==("str1",)
    failed=next(a for a in run.latest.attempt_history if a.stage_id==Stage.MODIFICATION)
    assert any(c.check_id.endswith(":parent_core_binding") and c.status=="fail" for c in failed.result.candidates[0].consistency_checks)
