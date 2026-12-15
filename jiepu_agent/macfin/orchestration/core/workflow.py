"""LangGraph facade: native checkpoints, stepping, resume and graph inspection."""
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from .graph import build_graph
from .node_types import Node, NodeOutput, RetryableNodeError, WorkflowInterrupted
from .routing import RESULT_FIELDS
from .schemas import Stage
from .state import WorkflowState


class Workflow:
    def __init__(self,nodes,*,on_state=None,cancelled=None,checkpointer=None,evidence_provider=None):
        self.checkpointer=checkpointer or InMemorySaver(serde=JsonPlusSerializer(allowed_msgpack_modules=[]))
        self.graph=build_graph(nodes,checkpointer=self.checkpointer,on_state=on_state,cancelled=cancelled,evidence_provider=evidence_provider)

    @staticmethod
    def config(run_id):
        return {"configurable":{"thread_id":run_id},"recursion_limit":64}

    def run(self,initial:WorkflowState,*,single_step=False):
        state=WorkflowState.model_validate_json(initial.model_dump_json())
        if (state.run_status!="not_started" or state.current_stage!=Stage.FACTS or state.attempt_history
            or state.events or state.backtrack_count or state.formula_review_count or state.formula_review_request or state.formula_review_attempt_offsets
            or state.formula_review_trigger
            or state.excluded_family_ids or state.allowed_backtrack_family_ids
            or state.termination_reason or state.current_attempt_id
            or any(r.attempts or r.status!="not_run" for r in state.stages)
            or any(getattr(state,f) is not None for f in RESULT_FIELDS.values())):
            raise ValueError("run requires a fresh state; use resume(run_id) for a saved LangGraph thread")
        config=self.config(state.run_id)
        if self.graph.get_state(config).values:
            raise ValueError("run requires a fresh state/thread; checkpoint exists, use resume(run_id)")
        output=self.graph.invoke({"workflow":state.model_dump(mode="json"),"next_node":"S1"},config,
            interrupt_before=[Stage.FACTS.value] if single_step else None,durability="sync")
        return WorkflowState.model_validate(output["workflow"])

    def resume(self,run_id,*,single_step=False):
        snapshot=self.graph.get_state(self.config(run_id))
        if not snapshot.values:
            raise ValueError("no LangGraph checkpoint exists for this run")
        if not snapshot.next:
            return WorkflowState.model_validate(snapshot.values["workflow"])
        output=self.graph.invoke(None,self.config(run_id),
            interrupt_after=[s.value for s in Stage] if single_step else None,durability="sync")
        return WorkflowState.model_validate(output["workflow"])

    def inspect(self,run_id):
        snapshot=self.graph.get_state(self.config(run_id))
        if not snapshot.values:
            raise ValueError("no LangGraph checkpoint exists for this run")
        return dict(thread_id=run_id,checkpoint_id=snapshot.config.get("configurable",{}).get("checkpoint_id"),
            next_nodes=list(snapshot.next),finished=not snapshot.next,
            state=WorkflowState.model_validate(snapshot.values["workflow"]))

    def history(self,run_id):
        return [dict(checkpoint_id=s.config.get("configurable",{}).get("checkpoint_id"),
            created_at=s.created_at,next_nodes=list(s.next),metadata=s.metadata)
            for s in self.graph.get_state_history(self.config(run_id))]

    def mermaid(self):
        return self.graph.get_graph().draw_mermaid()


__all__=["Workflow","Node","NodeOutput","RetryableNodeError","WorkflowInterrupted"]
