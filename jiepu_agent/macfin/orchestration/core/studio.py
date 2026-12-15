"""Native graph factory for LangGraph CLI/Studio; Agent Server owns checkpoints.

Input: {"spectrum_text": ">parentmass ...\n>ionization ...\n>ms2peaks ..."}.
Building/inspecting this graph does not load credentials or call an API.
"""
import hashlib
from datetime import datetime,timezone
from pathlib import Path
from langchain_core.runnables import RunnableConfig

from macfin.orchestration.core.graph import build_graph
from macfin.orchestration.spectrum.input_parser import parse_spectrum
from macfin.orchestration.llm.model_client import ModelSettings
from macfin.orchestration.core.recovery import ENGINE_VERSION,fingerprint,read_json,run_lease
from macfin.orchestration.core.schemas import Stage
from macfin.orchestration.core.service import WorkflowService,write_json,render_report,render_audit_report,write_fact_card_artifacts
from macfin.orchestration.spectrum.calculations import ToolRunner,search_configuration
from macfin.orchestration.reporting.evidence_display import build_evidence_index
from macfin.orchestration.core.state import WorkflowState,WorkflowPolicy
from macfin.orchestration.llm.experience import memory_configuration
from macfin.orchestration.scoring.scoring import load_scoring_config,score_candidates
from macfin.orchestration.reporting.candidate_display import candidate_progress


STUDIO_RESULT_ROOT=Path(__file__).resolve().parents[3]/"result"/"langgraph_studio"


def build_studio_graph(config:RunnableConfig):
    project=Path(__file__).resolve().parents[3]
    thread_id=config.get("configurable",{}).get("thread_id")
    trusted=[]

    def directory():
        if not thread_id:raise ValueError("执行Studio图需要thread_id；仅查看图不需要")
        return STUDIO_RESULT_ROOT/hashlib.sha256(str(thread_id).encode()).hexdigest()

    def prepare(envelope):
        if not envelope.get("spectrum_text"):raise ValueError("请提供spectrum_text单谱输入")
        spectrum=parse_spectrum(envelope["spectrum_text"],spectrum_id="studio-input")
        settings=ModelSettings.from_config(project/"config"/"default.py")
        state=WorkflowState.from_spectrum(run_id=str(thread_id),spectrum=spectrum,code_version=ENGINE_VERSION,model_profile=settings.model,
            policy=WorkflowPolicy(memory_read=memory_configuration()["mode"]=="read_only"))
        return {"workflow":state.model_dump(mode="json"),"next_node":"S1"}

    def publish(state):
        path=directory()
        manifest=read_json(path/"run.json")
        if manifest:
            settings=ModelSettings.from_config(project/"config"/"default.py")
            current,_=fingerprint(settings,ToolRunner().version,execution_scope=dict(search=search_configuration(),memory=memory_configuration(),scoring=load_scoring_config()))
            if manifest.get("fingerprint")!=current or manifest.get("input_hash")!=state.input_hash:
                raise ValueError("Studio检查点与当前输入/版本不兼容，请创建新thread")
        data=read_json(path/"workflow.json",{})
        data.update(engine="workflow",orchestration="langgraph-agent-server",state=state.model_dump(mode="json"),
                    tool_calls=read_json(path/"tool_calls.json",[]),model_calls=read_json(path/"model_calls.json",[]))
        data["evidence_index"]=build_evidence_index(state,data["tool_calls"])
        data["candidate_progress"]=candidate_progress(state)
        write_json(path/"candidate_progress.json",data["candidate_progress"])
        data["candidate_scores"]=score_candidates(state)
        write_json(path/"candidate_scores.json",data["candidate_scores"])
        write_json(path/"evidence_index.json",data["evidence_index"])
        write_json(path/"workflow.json",data)
        if state.facts_result:
            write_fact_card_artifacts(path,state.facts_result.fact_card)
        if state.run_status=="finished":
            (path/"report.md").write_text(render_report(state,data["tool_calls"]),encoding="utf-8")
            (path/"audit_report.md").write_text(render_audit_report(state,data["tool_calls"]),encoding="utf-8")

    def bind(stage):
        def invoke(state):
            path=directory()
            with run_lease(path):
                settings=ModelSettings.from_config(project/"config"/"default.py")
                service=WorkflowService(settings,output_dir=path)
                try:
                    current,packages=fingerprint(settings,service.runner.version,execution_scope=service.execution_configuration)
                    manifest=read_json(path/"run.json")
                    if manifest and (manifest.get("fingerprint")!=current or manifest.get("input_hash")!=state.input_hash):
                        raise ValueError("Studio运行的输入或版本已改变，请创建新thread")
                    if not manifest:
                        write_json(path/"run.json",dict(run_id=str(thread_id),input_hash=state.input_hash,
                            fingerprint=current,packages=packages,engine_version=ENGINE_VERSION,checkpoint_owner="agent_server",
                            family_reviews=service.family_reviews.model_dump(mode="json"),
                            memory_configuration=service.memory_configuration,
                            created_at=datetime.now(timezone.utc).isoformat()))
                    service.runner.restore(read_json(path/"tool_calls.json",[]))
                    service.client.restore(read_json(path/"model_calls.json",[]))
                    service.runner.begin_attempt(state.current_attempt_id)
                    service.client.attempt_id=state.current_attempt_id
                    return service.nodes.mapping()[stage](state)
                finally:
                    trusted[:]=service.nodes.trusted_evidence(state,include_current=True)
                    service.client.close()
        return invoke

    # No local saver here: LangGraph Agent Server injects its own checkpointer.
    return build_graph({s:bind(s) for s in Stage},on_state=publish,prepare_input=prepare,
        evidence_provider=lambda state,include_current:tuple(e for e in trusted) if include_current else ())
