"""Control-flow tests use synthetic nodes and never call models or chemistry tools."""
import pytest

from macfin.orchestration.core.schemas import (
    CheckResult, Evidence, FactsResult, FormulaAssessment, ModificationAssessment,
    ModificationCandidate, ScaffoldAssessment, ScaffoldCandidate, SpectrumInput,
    Stage, StructureCandidates, ValidationReport, WorkflowError,
)
from macfin.orchestration.core.simulation import mock_nodes
from macfin.orchestration.core.state import WorkflowPolicy, WorkflowState
from macfin.orchestration.core.workflow import NodeOutput, RetryableNodeError, Workflow


@pytest.fixture
def initial():
    spectrum = SpectrumInput.from_peak_pairs(spectrum_id="synthetic", pairs=(("31.0542", "100"),),
                                             precursor_mz="31.0542", declared_adduct="[M+H]+")
    return WorkflowState.from_spectrum(run_id="test-run", spectrum=spectrum)


def test_fixed_order_and_snapshot_roundtrip(initial):
    final = Workflow(mock_nodes()).run(initial)
    assert [a.stage_id for a in final.attempt_history] == list(Stage)
    assert final.run_status == "finished"
    assert final.validation_report.decision == "candidate_set"
    assert all(r.status == "completed" and r.attempts == 1 for r in final.stages)
    assert WorkflowState.model_validate_json(final.model_dump_json()) == final
    assert initial.run_status == "not_started" and not initial.attempt_history


def test_schema_retry_receives_previous_validation_error(initial):
    nodes = mock_nodes()
    valid = nodes[Stage.FORMULA]
    seen = []

    def formula(state):
        seen.append(state)
        if len(seen) == 1:
            return {"attempt_id": state.current_attempt_id, "status": "completed", "unexpected": True}
        assert state.attempt_history[-1].errors[0].error_type == "OutputValidationError"
        assert state.formula_assessment is None
        return valid(state)

    nodes[Stage.FORMULA] = formula
    final = Workflow(nodes).run(initial)
    assert len(seen) == 2
    assert '"unexpected": true' in final.attempt_history[1].raw_output_json
    assert final.validation_report.decision == "candidate_set"
    assert sum(e.kind == "retry" for e in final.events) == 1


def test_schema_errors_exhaust_at_three_calls_then_partial_report(initial):
    nodes = mock_nodes()
    nodes[Stage.FORMULA] = lambda state: {"wrong": "shape"}
    final = Workflow(nodes).run(initial)
    attempts = [a for a in final.attempt_history if a.stage_id == Stage.FORMULA]
    assert len(attempts) == 3 and all(a.outcome == "invalid_output" for a in attempts)
    assert final.validation_report.decision == "abstain"
    assert final.facts_result is not None
    assert next(r for r in final.stages if r.stage_id == Stage.SCAFFOLD).status == "not_run"


def test_transient_failure_and_invalid_output_share_one_budget(initial):
    nodes = mock_nodes()
    valid = nodes[Stage.FORMULA]
    count = 0

    def formula(state):
        nonlocal count
        count += 1
        if count == 1:
            raise RetryableNodeError("temporary API failure (simulated)")
        if count == 2:
            return {"wrong": True}
        return valid(state)

    nodes[Stage.FORMULA] = formula
    final = Workflow(nodes).run(initial)
    assert count == 3 and final.validation_report.decision == "candidate_set"


def test_programming_error_is_not_blindly_retried(initial):
    nodes = mock_nodes()

    def broken(state):
        raise KeyError("l")

    nodes[Stage.FACTS] = broken
    final = Workflow(nodes).run(initial)
    assert [a.stage_id for a in final.attempt_history] == [Stage.FACTS, Stage.REPORT]
    assert final.attempt_history[0].errors[0].error_type == "KeyError"
    assert final.validation_report.decision == "abstain"


def test_report_failure_has_bounded_deterministic_fallback(initial):
    nodes = mock_nodes()
    nodes[Stage.REPORT] = lambda state: {"wrong": "report"}
    final = Workflow(nodes).run(initial)
    assert sum(a.stage_id == Stage.REPORT for a in final.attempt_history) == 3
    assert final.validation_report.attempt_id.endswith(":fallback")
    assert final.validation_report.decision == "candidate_set"
    assert final.validation_report.synthesis_status == "unavailable"
    assert any(e.kind == "report_fallback" for e in final.events)


def test_missing_nodes_still_finish(initial):
    final = Workflow({}).run(initial)
    assert len(final.attempt_history) == 2
    assert final.validation_report.decision == "abstain"
    assert final.run_status == "finished"


def test_wrong_stage_output_cannot_skip_to_report(initial):
    nodes = mock_nodes()
    nodes[Stage.FORMULA] = lambda state: ValidationReport(
        attempt_id=state.current_attempt_id, status="completed", decision="abstain", exit_reason="skip")
    final = Workflow(nodes).run(initial)
    assert sum(a.stage_id == Stage.FORMULA for a in final.attempt_history) == 3
    assert not any(a.stage_id == Stage.SCAFFOLD for a in final.attempt_history)


def test_one_backtrack_keeps_facts_and_invalidates_downstream(initial):
    nodes = mock_nodes("backtrack")
    scaffold = nodes[Stage.SCAFFOLD]
    seen = []

    def observe(state):
        seen.append(state)
        if state.backtrack_count:
            assert state.scaffold_assessment is None
            assert state.modification_assessment is None
            assert state.structure_candidates is None
            assert state.validation_report is None
            assert "mock-family-A" in state.excluded_family_ids
        return scaffold(state)

    nodes[Stage.SCAFFOLD] = observe
    final = Workflow(nodes).run(initial)
    assert [a.stage_id.value for a in final.attempt_history] == ["S1", "S2", "R", "S3", "S4", "S3", "S4", "S5", "S6"]
    assert final.backtrack_count == 1
    assert seen[0].facts_result.fact_card == seen[1].facts_result.fact_card
    backtrack = next(e for e in final.events if e.kind == "backtrack")
    assert backtrack.superseded_attempt_ids == ("test-run:S3:1", "test-run:S4:1")
    assert next(a for a in final.attempt_history if a.stage_id==Stage.SCAFFOLD).result.candidates[0].family_id == "mock-family-A"
    assert final.scaffold_assessment.candidates[0].family_id == "mock-family-B"
    assert next(r for r in final.stages if r.stage_id == Stage.SCAFFOLD).attempts == 2


def test_backtrack_budget_is_not_reset(initial):
    nodes = mock_nodes("backtrack")

    def always_fails(state):
        return ModificationAssessment(attempt_id=state.current_attempt_id, status="completed", candidates=(
            ModificationCandidate(candidate_id=f"m-{state.backtrack_count}",
                                  scaffold_candidate_id=state.scaffold_assessment.candidates[0].candidate_id,
                                  consistency_checks=(CheckResult(check_id="failure", target_id=f"m-{state.backtrack_count}",
                                                                  status="fail", reason="synthetic contradiction", failure_scope="family",
                                                                  evidence_refs=("mock-e1",)),)),))

    nodes[Stage.MODIFICATION] = always_fails
    final = Workflow(nodes).run(initial)
    assert final.backtrack_count == 1
    assert "backtrack budget exhausted" in final.termination_reason
    assert not any(a.stage_id == Stage.ASSEMBLY for a in final.attempt_history)


def test_unknown_evidence_does_not_trigger_backtrack(initial):
    final = Workflow(mock_nodes("unknown")).run(initial)
    assert final.backtrack_count == 0
    assert "evidence incomplete" in final.termination_reason
    assert final.validation_report.decision == "abstain"


def test_model_objection_does_not_override_tool_reject(initial):
    nodes = mock_nodes()
    nodes[Stage.SCAFFOLD] = lambda state: ScaffoldAssessment(
        attempt_id=state.current_attempt_id, status="completed", candidates=(
            ScaffoldCandidate(candidate_id="sc", formula_candidate_id="mock-f1", family_id="mock-A",
                              tool_verdict="reject", applicability="needs_review",
                              model_objection="model claims tool is wrong", evidence_refs=("mock-e1",)),))
    final = Workflow(nodes).run(initial)
    assert not any(a.stage_id == Stage.MODIFICATION for a in final.attempt_history)
    assert final.validation_report.decision == "abstain"


def test_missing_evidence_reference_is_invalid_output(initial):
    nodes = mock_nodes()
    nodes[Stage.FORMULA] = lambda state: FormulaAssessment(
        attempt_id=state.current_attempt_id, status="completed", active_formula_ids=("mock-f1",),
        evidence_refs=("nonexistent",))
    final = Workflow(nodes).run(initial)
    assert sum(a.stage_id == Stage.FORMULA for a in final.attempt_history) == 3
    assert final.formula_assessment is None


def test_invalid_assembly_is_corrected_in_place_not_backtracked(initial):
    nodes = mock_nodes()
    valid = nodes[Stage.ASSEMBLY]
    count = 0

    def assembly(state):
        nonlocal count
        count += 1
        if count < 3:
            return StructureCandidates(attempt_id=state.current_attempt_id, status="completed")
        return valid(state)

    nodes[Stage.ASSEMBLY] = assembly
    final = Workflow(nodes).run(initial)
    assert count == 3 and final.backtrack_count == 0
    assert final.validation_report.decision == "candidate_set"


def test_retries_can_be_disabled(initial):
    initial = initial.validated_update(policy=WorkflowPolicy(max_retries_per_stage=0))
    nodes = mock_nodes()
    nodes[Stage.FORMULA] = lambda state: {"bad": True}
    final = Workflow(nodes).run(initial)
    assert sum(a.stage_id == Stage.FORMULA for a in final.attempt_history) == 1


def test_early_exit_cannot_select_an_answer(initial):
    nodes = mock_nodes("unknown")
    nodes[Stage.REPORT] = lambda state: ValidationReport(
        attempt_id=state.current_attempt_id, status="completed", decision="candidate_set",
        selected_structure_ids=("invented",), exit_reason="pretend success")
    final = Workflow(nodes).run(initial)
    assert final.validation_report.decision == "abstain"
    assert final.validation_report.attempt_id.endswith(":fallback")


def test_a_finished_state_cannot_be_accidentally_run_again(initial):
    engine = Workflow(mock_nodes())
    final = engine.run(initial)
    with pytest.raises(ValueError, match="fresh state"):
        engine.run(final)


def test_scaffold_subtype_change_cannot_bypass_family_exclusion(initial):
    nodes = mock_nodes("backtrack")
    original = nodes[Stage.SCAFFOLD]

    def same_family(state):
        if not state.backtrack_count:
            return original(state)
        return ScaffoldAssessment(attempt_id=state.current_attempt_id, status="completed", candidates=(
            ScaffoldCandidate(candidate_id="new-subtype", formula_candidate_id="mock-f1",
                              family_id="mock-family-A", subtype="different-subtype",
                              tool_verdict="support", applicability="applicable", evidence_refs=("mock-e1",)),))

    nodes[Stage.SCAFFOLD] = same_family
    final = Workflow(nodes).run(initial)
    assert final.backtrack_count == 1
    assert not any(a.stage_id == Stage.ASSEMBLY for a in final.attempt_history)
    assert final.validation_report.decision == "abstain"


def test_backtrack_cannot_silently_introduce_an_undeclared_family(initial):
    nodes = mock_nodes("backtrack")
    original = nodes[Stage.SCAFFOLD]

    def undeclared_family(state):
        result = original(state)
        if not state.backtrack_count:
            return result
        candidate = result.candidates[0].model_dump()
        candidate["family_id"] = "undeclared-C"
        return ScaffoldAssessment(attempt_id=state.current_attempt_id, status="completed",
                                  candidates=(ScaffoldCandidate.model_validate(candidate),))

    nodes[Stage.SCAFFOLD] = undeclared_family
    final = Workflow(nodes).run(initial)
    assert final.allowed_backtrack_family_ids == ("mock-family-B",)
    assert final.validation_report.decision == "abstain"


def test_incomplete_candidate_is_filtered_but_preserved_in_history(initial):
    nodes = mock_nodes()
    original = nodes[Stage.SCAFFOLD]

    def mixed(state):
        result = original(state)
        unresolved = ScaffoldCandidate(candidate_id="unresolved", formula_candidate_id="mock-f1",
                                        family_id="unknown", evidence_refs=("mock-e1",))
        return ScaffoldAssessment(attempt_id=state.current_attempt_id, status="partial",
                                  candidates=result.candidates + (unresolved,))

    nodes[Stage.SCAFFOLD] = mixed
    final = Workflow(nodes).run(initial)
    assert len(final.scaffold_assessment.candidates) == 1
    old = next(a for a in final.attempt_history if a.stage_id == Stage.SCAFFOLD)
    assert len(old.result.candidates) == 2
    assert any(e.kind == "route" and e.retained_candidate_ids == ("mock-sc-0",) for e in final.events)


def test_explicit_retryable_failed_result_can_recover(initial):
    nodes = mock_nodes()
    valid = nodes[Stage.FORMULA]
    calls = 0

    def formula(state):
        nonlocal calls
        calls += 1
        if calls == 1:
            return FormulaAssessment(attempt_id=state.current_attempt_id, status="failed", errors=(
                WorkflowError(error_type="TransientServiceError", message="synthetic temporary failure", retryable=True),))
        return valid(state)

    nodes[Stage.FORMULA] = formula
    final = Workflow(nodes).run(initial)
    assert calls == 2 and final.validation_report.decision == "candidate_set"


def test_partial_facts_with_usable_chain_can_advance_without_retry(initial):
    nodes = mock_nodes()
    original = nodes[Stage.FACTS]

    def partial(state):
        result = original(state)
        return FactsResult(attempt_id=state.current_attempt_id, status="partial", fact_card=result.fact_card)

    nodes[Stage.FACTS] = partial
    final = Workflow(nodes).run(initial)
    assert sum(a.stage_id == Stage.FACTS for a in final.attempt_history) == 1
    assert final.validation_report.decision == "candidate_set"


def test_evidenced_applicability_review_can_admit_an_out_of_scope_tool(initial):
    nodes = mock_nodes()
    nodes[Stage.SCAFFOLD] = lambda state: ScaffoldAssessment(
        attempt_id=state.current_attempt_id, status="completed", candidates=(ScaffoldCandidate(
            candidate_id="reviewed", formula_candidate_id="mock-f1", family_id="mock-A",
            tool_verdict="reject", applicability="not_applicable", model_objection="synthetic objection",
            applicability_checks=(CheckResult(check_id="scope", target_id="reviewed", status="pass",
                                               reason="fixed adapter scope check (simulated)", evidence_refs=("mock-e1",)),),
            evidence_refs=("mock-e1",)),))
    final = Workflow(nodes).run(initial)
    assert final.validation_report.decision == "candidate_set"


def test_node_evidence_is_published_atomically_with_its_result(initial):
    nodes = mock_nodes()
    original = nodes[Stage.FORMULA]

    def formula(state):
        payload = original(state).model_dump()
        payload["evidence_refs"] = ("new-evidence",)
        return NodeOutput(FormulaAssessment.model_validate(payload), evidence=(
            Evidence(evidence_id="new-evidence", kind="tool", reference="mock:formula-adapter"),))

    nodes[Stage.FORMULA] = formula
    final = Workflow(nodes).run(initial)
    assert final.evidence_registry[0].evidence_id == "new-evidence"
    assert final.formula_assessment.evidence_refs == ("new-evidence",)


def test_invalid_output_does_not_leak_evidence_into_retry(initial):
    nodes = mock_nodes()
    original = nodes[Stage.FORMULA]
    calls = 0

    def formula(state):
        nonlocal calls
        calls += 1
        if calls == 1:
            return NodeOutput(FormulaAssessment(attempt_id=state.current_attempt_id, status="completed",
                                                 active_formula_ids=("missing",)), evidence=(
                Evidence(evidence_id="unused-evidence", kind="tool", reference="mock:failed-adapter"),))
        assert not state.evidence_registry
        return original(state)

    nodes[Stage.FORMULA] = formula
    final = Workflow(nodes).run(initial)
    assert final.validation_report.decision == "candidate_set"
    assert "unused-evidence" in final.attempt_history[1].raw_output_json


def test_repeated_assembly_failure_exits_without_chemical_backtrack(initial):
    nodes = mock_nodes()
    nodes[Stage.ASSEMBLY] = lambda state: StructureCandidates(attempt_id=state.current_attempt_id, status="partial")
    final = Workflow(nodes).run(initial)
    assert sum(a.stage_id == Stage.ASSEMBLY for a in final.attempt_history) == 3
    assert final.backtrack_count == 0
    assert final.validation_report.decision == "abstain"
