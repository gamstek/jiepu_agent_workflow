"""Node boundary types, independent of the scheduling framework."""
from collections.abc import Callable
from dataclasses import dataclass

from .schemas import Evidence, StageResult, FactsResult, FormulaProposal
from .state import WorkflowState


class RetryableNodeError(RuntimeError):
    """A classified temporary/repairable node failure."""


class WorkflowInterrupted(RuntimeError):
    """Cooperative stop; the pending LangGraph node can be resumed explicitly."""


@dataclass(frozen=True)
class NodeOutput:
    result: StageResult | dict
    evidence: tuple[Evidence, ...] = ()
    supplemental_facts: FactsResult | None = None
    reviewed_formula_proposals: tuple[FormulaProposal, ...] | None = None


Node = Callable[[WorkflowState], NodeOutput | StageResult | dict]
