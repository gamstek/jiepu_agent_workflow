"""Six analysis stages plus an explicit spectral-library retrieval node."""
from typing import Any
from typing_extensions import TypedDict

from langgraph.graph import END, START, StateGraph

from .execution import StageExecutor
from .schemas import Stage
from .state import WorkflowState


class GraphState(TypedDict,total=False):
    workflow: dict[str,Any]
    next_node: str
    spectrum_text: str


DESTINATIONS={
    "S1":("S1","S2","S6"), "S2":("S2","R","S6"), "R":("R","S3","S6"),
    "S3":("S2","S3","S4","S6"), "S4":("S2","S4","S3","S5","S6"),
    "S5":("S5","S6"), "S6":("S6",END),
}


def build_graph(nodes,*,checkpointer=None,on_state=None,cancelled=None,prepare_input=None,evidence_provider=None):
    executor=StageExecutor(nodes,on_state=on_state,cancelled=cancelled,evidence_provider=evidence_provider)
    builder=StateGraph(GraphState)

    def bind(stage):
        def invoke(envelope:GraphState):
            state=WorkflowState.model_validate(envelope["workflow"])
            if state.current_stage!=stage:
                raise ValueError(f"graph node {stage.value} does not match checked domain state {state.current_stage.value}")
            state,success,retryable=executor.attempt(state)
            state,destination=executor.transition(state,success,retryable)
            return {"workflow":state.model_dump(mode="json"),"next_node":destination}
        return invoke

    if prepare_input:
        builder.add_node("prepare_input",prepare_input)
        builder.add_conditional_edges(START,lambda state:"S1" if state.get("workflow") else "prepare_input",
                                      {"S1":"S1","prepare_input":"prepare_input"})
        builder.add_edge("prepare_input","S1")
    else:
        builder.add_edge(START,Stage.FACTS.value)
    for stage in Stage:
        builder.add_node(stage.value,bind(stage))
        builder.add_conditional_edges(stage.value,lambda state:state["next_node"],
                                      {name:name for name in DESTINATIONS[stage.value]})
    return builder.compile(checkpointer=checkpointer,name="jiepu_workflow")
