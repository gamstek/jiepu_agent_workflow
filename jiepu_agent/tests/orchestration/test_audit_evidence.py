"""Offline checks for audit input reuse, persistence, and tool replay."""
from copy import deepcopy
from dataclasses import dataclass
from decimal import Decimal
import inspect
import json

import pytest

from macfin.orchestration.spectrum import peak_evidence
from macfin.orchestration.spectrum.analysis_tools import peak_assignment_audit
from macfin.orchestration.core.audit_evidence import AUDIT_ROW_IDS, materialize_tool_arguments
from macfin.orchestration.spectrum.calculations import ToolRunner
from macfin.orchestration.reporting.evidence_display import build_evidence_index
from macfin.orchestration.core.service import render_audit_report, render_report
from macfin.orchestration.core.workflow import WorkflowInterrupted
from test_precursor_peak_relations import precursor_fixture
from test_real_integration import ModelTransport, service, spectrum


@dataclass(frozen=True)
class AuditRow:
    row: dict

    def model_dump(self, *, mode):
        assert mode == "json"
        return deepcopy(self.row)


def arguments_with_paths():
    arguments = precursor_fixture()
    arguments["paths"] = [dict(path_id="path", peak_ids=["p"], fragment_candidate_ids=["ff"],
                               formula_candidate_ids=["f"], precursor_hypothesis_id="h")]
    arguments["assignments"][0]["path_id"] = "path"
    return arguments


def prepared_arguments(arguments):
    return {field: tuple(AuditRow(row) for row in value) if field in AUDIT_ROW_IDS else value
            for field, value in arguments.items()}


def bound_arguments(arguments):
    bound = inspect.signature(peak_assignment_audit).bind(**arguments)
    bound.apply_defaults()
    return json.loads(json.dumps(bound.arguments))


def test_reuse_dumps_once_and_recovers_the_original_arguments(monkeypatch):
    arguments = arguments_with_paths()
    arguments["loss_observations"] += [dict(arguments["loss_observations"][0], observation_id=f"loss-{i}")
                                       for i in range(400)]
    events, dumped = [], []
    original = AuditRow.model_dump

    def count(row, *, mode):
        dumped.append(row)
        return original(row, mode=mode)

    monkeypatch.setattr(AuditRow, "model_dump", count)
    prepared = prepared_arguments(arguments)
    runner = ToolRunner(emit=lambda *event: events.append(event))
    expected = peak_assignment_audit(**arguments)
    runner.begin_attempt("reuse:S3:1")
    for subtype in (None, "flavone", "flavone", None, None):
        data, reference = runner.call_peak_audit(**prepared, core_subtype=subtype)
        assert data == expected
        assert reference.reference == "tool_calls.json#" + runner.records[-1]["call_id"]
    assert len(dumped) == sum(len(arguments[field]) for field in AUDIT_ROW_IDS)

    first, second, third, *_ = runner.records
    assert set(first["argument_snapshots"]) == AUDIT_ROW_IDS.keys()
    assert all("argument_snapshots" not in row for row in runner.records[1:])
    assert first["argument_snapshot_refs"] == second["argument_snapshot_refs"]
    assert not second["cache_hit"] and third["cache_hit"] and third["source_call_id"] == second["call_id"]
    with pytest.raises(TypeError):
        first["argument_snapshots"]["paths"][0]["path_id"] = "changed"
    with pytest.raises(TypeError):
        first["argument_snapshots"]["paths"][0]["fragment_candidate_ids"][0] = "changed"

    logged = json.loads(json.dumps(runner.records))
    flattened = []
    for record in logged:
        recovery = materialize_tool_arguments(logged, record["call_id"])
        assert recovery == bound_arguments(dict(arguments, core_subtype=record["arguments"]["core_subtype"]))
        assert peak_assignment_audit(**recovery) == expected
        flat = {k: v for k, v in record.items() if k not in (
            "argument_snapshots", "argument_snapshot_refs", "arguments_sha256")}
        flattened.append(dict(flat, arguments=recovery))
    assert len(json.dumps(logged)) < len(json.dumps(flattened)) / 3
    for event, payload in events:
        if event == "tool_call":
            assert not AUDIT_ROW_IDS.keys() & payload["tool_args"].keys()
            assert payload["tool_args"]["source_reference"].startswith("tool_calls.json#call-")


def test_same_ids_changed_content_and_rules_invalidate_reused_audits():
    original = prepared_arguments(arguments_with_paths())
    runner = ToolRunner()
    before, _ = runner.call_peak_audit(**original)
    observation = original["loss_observations"][0]
    revised = dict(original, loss_observations=(AuditRow(dict(observation.row, delta_da=15.099)),))
    after, _ = runner.call_peak_audit(**revised)
    assert not before["invalid_assignments"] and after["invalid_assignments"]
    first, second = runner.records
    assert set(second["argument_snapshots"]) == {"loss_observations"}
    assert set(field for field in AUDIT_ROW_IDS
               if first["argument_snapshot_refs"][field] != second["argument_snapshot_refs"][field]) == {"loss_observations"}
    assert not second["cache_hit"]

    # A decimal formatting change is also preserved in the serialized evidence.
    peak = original["peaks"][0]
    revised = dict(original, peaks=(AuditRow(dict(peak.row, mz=str(Decimal(peak.row["mz"]).quantize(Decimal("0.00000"))))),))
    runner.call_peak_audit(**revised)
    assert set(runner.records[-1]["argument_snapshots"]) == {"peaks"}
    runner.call_peak_audit(**original, rule_sources={"r": "a"})
    runner.call_peak_audit(**original, rule_sources={"r": "b"})
    assert not runner.records[-2]["cache_hit"] and not runner.records[-1]["cache_hit"]
    assert "argument_snapshots" not in runner.records[-1]
    separate = ToolRunner()
    separate.call_peak_audit(**original)
    assert not separate.records[0]["cache_hit"] and set(separate.records[0]["argument_snapshots"]) == AUDIT_ROW_IDS.keys()


def test_cancel_resume_retry_verified_arguments_and_legacy_log():
    arguments = arguments_with_paths()
    prepared = prepared_arguments(arguments)
    cancelled = False
    saved = None

    def persist():
        nonlocal saved, cancelled
        saved = json.loads(json.dumps(first.records))
        cancelled = True

    first = ToolRunner(cancelled=lambda: cancelled, persist=persist)
    first.begin_attempt("cancel:S3:1")
    with pytest.raises(WorkflowInterrupted):
        first.call_peak_audit(**prepared)
    assert saved[0]["status"] == "success"

    resume = ToolRunner()
    resume.restore(saved)
    resume.begin_attempt("cancel:S3:1")
    result, evidence = resume.call_peak_audit(**prepared)
    assert result == peak_assignment_audit(**arguments)
    assert len(resume.records) == 1 and resume.records[0]["replay_count"] == 1
    assert evidence.evidence_id == "call-0001"

    resume.begin_attempt("cancel:S3:2")
    assert resume.call_peak_audit(**prepared)[1].evidence_id == "call-0002"
    assert resume.records[-1]["source_call_id"] == "call-0001"
    changed = dict(prepared, paths=(AuditRow(dict(prepared["paths"][0].row, path_id="changed")),))
    resume.begin_attempt("cancel:S3:1")
    with pytest.raises(RuntimeError, match="参数与已记录调用不一致"):
        resume.call_peak_audit(**changed)

    original = resume.records[0]
    legacy = {k: v for k, v in original.items() if k not in (
        "argument_snapshots", "argument_snapshot_refs", "arguments_sha256")}
    legacy["arguments"] = bound_arguments(arguments)
    assert materialize_tool_arguments([legacy], legacy["call_id"]) == legacy["arguments"]
    resume.restore([legacy])
    resume.begin_attempt("cancel:S3:1")
    assert resume.call_peak_audit(**prepared)[1].evidence_id == legacy["call_id"]
    resume.begin_attempt("cancel:S3:2")
    assert resume.call_peak_audit(**prepared)[1].evidence_id == "call-0002"
    assert resume.records[1]["cache_hit"] and set(resume.records[1]["argument_snapshots"]) == AUDIT_ROW_IDS.keys()


def test_failed_call_can_supply_snapshots_for_successful_retry(monkeypatch):
    prepared = prepared_arguments(arguments_with_paths())
    runner = ToolRunner()
    runner.begin_attempt("error:S3:1")

    def fail(*args, **kwargs):
        raise RuntimeError("audit failure")

    with monkeypatch.context() as patch:
        patch.setattr(peak_evidence, "composition_relation_check", fail)
        with pytest.raises(RuntimeError, match="audit failure"):
            runner.call_peak_audit(**prepared)
    resume = ToolRunner()
    resume.restore(json.loads(json.dumps(runner.records)))
    resume.begin_attempt("error:S3:1")
    output, ev = resume.call_peak_audit(**prepared)
    assert not output["invalid_assignments"] and ev.evidence_id == "call-0002"
    assert resume.records[0]["status"] == "error" and not resume.records[1]["cache_hit"]
    assert "argument_snapshots" not in resume.records[1]
    assert materialize_tool_arguments(resume.records, ev.evidence_id) == bound_arguments(arguments_with_paths())


def test_persisted_audits_keep_workflow_report_and_evidence_references(tmp_path):
    run = service(tmp_path, ModelTransport())
    run.run(spectrum(), run_id="audit-report")
    saved = json.loads((tmp_path / "tool_calls.json").read_text(encoding="utf-8"))
    expanded = []
    stages = set()
    for record in saved:
        if record["tool"] != "peak_assignment_audit":
            expanded.append(record)
            continue
        stages.add(record["stage"])
        arguments = materialize_tool_arguments(saved, record["call_id"])
        assert record["output"] == peak_assignment_audit(**arguments)
        flat = {k: v for k, v in record.items() if k not in (
            "argument_snapshots", "argument_snapshot_refs", "arguments_sha256")}
        expanded.append(dict(flat, arguments=arguments))
    assert stages == {"S3", "S4"}
    state, config = run.latest, run.scoring_configuration
    assert build_evidence_index(state, saved) == build_evidence_index(state, expanded)
    assert render_report(state, saved, config) == render_report(state, expanded, config)
    assert render_audit_report(state, saved, config) == render_audit_report(state, expanded, config)


@pytest.mark.parametrize("damage,message", [
    ("changed_rows", "快照哈希"), ("missing_snapshot", "缺少证据快照"), ("changed_arguments", "参数或证据快照引用"),
])
def test_recovery_rejects_corrupt_snapshots_or_bindings(damage, message):
    runner = ToolRunner()
    runner.call_peak_audit(**prepared_arguments(arguments_with_paths()))
    saved = json.loads(json.dumps(runner.records))
    if damage == "changed_rows":
        saved[0]["argument_snapshots"]["fragments"][0]["charge"] = -1
    elif damage == "missing_snapshot":
        saved[0]["argument_snapshots"].pop("fragments")
    else:
        saved[0]["arguments"]["formula_candidate_id"] = "changed"
    with pytest.raises(ValueError, match=message):
        materialize_tool_arguments(saved, "call-0001")
    with pytest.raises(ValueError, match=message):
        ToolRunner().restore(saved)
