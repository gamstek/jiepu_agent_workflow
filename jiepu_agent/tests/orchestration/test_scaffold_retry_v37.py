"""Three targeted offline checks; remote replies use an in-memory transport."""
from macfin.orchestration.llm.model_client import ModelSettings
from macfin.orchestration.core.schemas import Stage
from test_real_integration import service
from test_scaffold_definition_recovery import rewrite
from test_template_fallback import NitrogenModel, nitrogen_spectrum


def test_stage_output_defaults_and_environment_overrides(tmp_path, monkeypatch):
    settings=ModelSettings("https://test.invalid", "test-only", "offline")
    assert settings.output_budget("S2")==8192
    assert settings.output_budget("S6")==16384
    assert settings.output_budget("S5")==4096
    assert settings.output_budget("S2", [dict(stage="S2",status="truncated")])==16384
    assert settings.output_budget("S6", [dict(stage="S6",status="truncated")])==16384
    config=tmp_path / "config.py"
    config.write_text("base_url='https://test.invalid'\napi_key='test-only'\nmodel='offline'\n",encoding="utf-8")
    monkeypatch.setattr("dotenv.load_dotenv",lambda *args,**kwargs:None)
    for name in ("WORKFLOW_S2_MAX_TOKENS","WORKFLOW_S6_MAX_TOKENS"):
        monkeypatch.delenv(name,raising=False)
    loaded=ModelSettings.from_config(config)
    assert loaded.output_budget("S2")==8192 and loaded.output_budget("S6")==16384
    monkeypatch.setenv("WORKFLOW_S2_MAX_TOKENS","12288")
    monkeypatch.setenv("WORKFLOW_S6_MAX_TOKENS","12000")
    loaded=ModelSettings.from_config(config)
    assert loaded.output_budget("S2")==12288 and loaded.output_budget("S6")==12000


def impossible(candidate, candidate_id):
    return dict(candidate_id=candidate_id,formula_candidate_id=candidate["formula_candidate_id"],
        family_id="flavonoid",subtype="flavone",evidence_refs=candidate["evidence_refs"])


def test_no_core_retries_different_combination_and_ignores_renamed_failure(tmp_path):
    remote=NitrogenModel();calls=[]
    def change(title,payload,answer):
        if title!="ScaffoldChoice":return
        calls.append(payload)
        bad=impossible(answer["candidates"][0],"bad-"+str(len(calls)))
        if len(calls)==1:
            answer["candidates"]=[bad]
        else:
            task=payload["scaffold_repair_task"]
            assert task["require_different_combination"] and task["reason"]=="no_usable_scaffold"
            assert task["previous_failed_definitions"][0]["candidate_id"]=="bad-1"
            assert "C:core=15,target=6" in task["previous_failed_definitions"][0]["reason"]
            assert task["remaining_attempts_after_this"]==1
            answer["candidates"].insert(0,bad)  # Same failed content, different ID; valid pyridine follows.
    run=service(tmp_path,rewrite(remote,change))
    run.run(nitrogen_spectrum(),run_id="different-core")
    state=run.latest
    attempts=[a for a in state.attempt_history if a.stage_id==Stage.SCAFFOLD]
    assert [a.outcome for a in attempts]==["failed","partial"]
    assert attempts[0].errors[0].error_type=="ScaffoldCombinationIncomplete"
    assert state.validation_report.selected_structure_ids==("str-N",)
    assert state.formula_review_count==state.backtrack_count==0
    evaluations=[t for t in run.runner.records if t["tool"]=="evaluate_scaffold"]
    assert len(evaluations)==2  # The renamed failure was never recalculated.


def test_no_core_retries_are_bounded_even_with_repeats_and_empty_reply(tmp_path):
    remote=NitrogenModel();calls=[]
    def change(title,payload,answer):
        if title!="ScaffoldChoice":return
        calls.append(payload)
        answer["candidates"]=([impossible(answer["candidates"][0],"bad-"+str(len(calls)))]
            if len(calls)<3 else [])
    run=service(tmp_path,rewrite(remote,change))
    run.run(nitrogen_spectrum(),run_id="bounded-core")
    state=run.latest
    attempts=[a for a in state.attempt_history if a.stage_id==Stage.SCAFFOLD]
    assert [a.outcome for a in attempts]==["failed","failed","partial"]
    assert len(calls)==3 and calls[-1]["scaffold_repair_task"]["require_different_combination"]
    assert calls[-1]["scaffold_repair_task"]["previous_failed_definitions"]
    assert len([t for t in run.runner.records if t["tool"]=="evaluate_scaffold"])==1
    assert state.validation_report.decision=="abstain" and state.termination_reason.startswith("S3:")
    assert not any(a.stage_id in (Stage.MODIFICATION,Stage.ASSEMBLY) for a in state.attempt_history)
    assert state.formula_review_count==state.backtrack_count==0 and not state.excluded_family_ids
