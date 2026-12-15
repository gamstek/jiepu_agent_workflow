"""Offline audit persistence, including a worker killed between HTTP and checkpoint."""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

import httpx
import pytest

from macfin.orchestration.core import audit_log
from macfin.orchestration.core.audit_log import AuditError, CallJournal
from macfin.orchestration.core.recovery import read_json
from macfin.orchestration.core.service import WorkflowService
from test_real_integration import ModelTransport, PROJECT, SETTINGS, service, spectrum


def test_deltas_preserve_earlier_nested_edits_and_ignore_unchanged_rows(tmp_path):
    journal = CallJournal(tmp_path, "model", "run")
    rows = [dict(request={"prompt": "原始内容"}, status="requesting", notes={"items": []})]
    journal.record(rows)
    rows[0].update(status="returned", response="回复")
    journal.record(rows)
    rows.append(dict(request={"prompt": "follow-up"}, status="returned", response="more"))
    journal.record(rows)
    rows[0]["notes"]["items"].append("核对")
    rows[0].pop("status")
    journal.record(rows)
    journal.record(rows)
    events = [json.loads(line) for line in journal.path.read_bytes().splitlines()]
    assert [e["index"] for e in events] == [0, 0, 1, 0]
    assert events[1]["set"] == {"status": "returned", "response": "回复"}
    assert events[-1]["remove"] == ["status"]
    assert CallJournal(tmp_path, "model", "run").restore() == rows


@pytest.mark.parametrize("corruption", [b"invalid\n", b'{"run_id":"other"}\n',
                                         b'{"run_id":"run","seq":3,"index":0,"set":{}}\n'])
def test_corrupt_or_unrelated_events_do_not_silently_fall_back(tmp_path, corruption):
    log = CallJournal(tmp_path, "model", "run")
    log.path.write_bytes(corruption)
    with pytest.raises(AuditError):
        log.restore()
    assert log.path.read_bytes() == corruption


def test_a_published_reply_cannot_be_downgraded_to_requesting(tmp_path):
    log = CallJournal(tmp_path, "model", "run")
    log.record([dict(request_key="q", status="requesting")])
    log.snapshot.write_text(json.dumps([dict(request_key="q", status="returned", response="ok")]))
    with pytest.raises(AuditError, match="快照"):
        CallJournal(tmp_path, "model", "run").restore()
    assert read_json(log.snapshot)[0]["response"] == "ok"


def test_hard_exit_after_http_replays_unsnapshotted_reply_without_request(tmp_path):
    # os._exit bypasses the service's ExitStack and all Python file cleanup.
    worker = """
import os, sys
sys.path.insert(0, 'tests/orchestration')
from test_real_integration import ModelTransport, service, spectrum
def exit_on_usage(kind, payload):
    if kind == 'token_usage':
        os._exit(73)
service(sys.argv[1], ModelTransport(), emit=exit_on_usage).run(spectrum(), run_id='hard-exit')
"""
    result = subprocess.run([sys.executable, "-B", "-c", worker, str(tmp_path)],
                            cwd=PROJECT, capture_output=True, timeout=90)
    assert result.returncode == 73, result.stderr.decode(errors="replace")
    assert WorkflowService.inspect_saved(tmp_path)["next_nodes"] == ["S2"]
    assert read_json(tmp_path / "model_calls.json") == []
    models = tmp_path / "model_events.jsonl"
    tools = tmp_path / "tool_events.jsonl"
    assert json.loads(models.read_bytes().splitlines()[-1])["set"]["status"] == "returned"
    # Complete JSON missing only its delimiter, plus a torn UTF-8 tail in the other log.
    models.write_bytes(models.read_bytes().rstrip(b"\n"))
    with tools.open("ab") as stream:
        stream.write(b'{"incomplete":"\xe4')
    remote = ModelTransport()
    resumed = service(tmp_path, remote)
    resumed.resume(single_step=True)
    assert not remote.calls and resumed.graph_info["next_nodes"] == ["R"]
    assert resumed.client.usage == [dict(stage="S2", total_tokens=100)]
    assert resumed.client.records[0]["replay_count"] == 1
    assert any(row.get("replay_count") for row in resumed.runner.records)
    for kind in ("tool", "model"):
        restored = CallJournal(tmp_path, kind, "hard-exit").restore()
        assert restored == read_json(tmp_path / f"{kind}_calls.json")
    assert [e["operation"] for e in resumed.control_events] == ["start", "step"]


def test_failed_journal_write_stops_before_transport_and_can_resume(tmp_path, monkeypatch):
    remote = ModelTransport()
    original = audit_log._append

    def fail_model_log(path, entry):
        if path.name == "model_events.jsonl":
            raise OSError("disk full")
        original(path, entry)

    with monkeypatch.context() as patch:
        patch.setattr(audit_log, "_append", fail_model_log)
        with pytest.raises(AuditError):
            service(tmp_path, remote).run(spectrum(), run_id="storage-failure")
    assert not remote.calls
    assert WorkflowService.inspect_saved(tmp_path)["next_nodes"] == ["S2"]
    service(tmp_path, remote).resume(single_step=True)
    assert len(remote.calls) == 1


def test_snapshot_writes_are_bounded_and_match_full_export_after_retry(tmp_path, monkeypatch):
    writes = Counter()
    replace = Path.replace
    remote = ModelTransport()

    def count_replace(source, target):
        if target.parent == tmp_path and target.suffix == ".json":
            assert source == target.with_suffix(".json.tmp")
            writes[target.name] += 1
        return replace(source, target)

    def transient(request):
        if not remote.calls:
            remote.calls.append(json.loads(request.content))
            return httpx.Response(503)
        return remote(request)

    monkeypatch.setattr(Path, "replace", count_replace)
    job = service(tmp_path, transient)
    report = job.run(spectrum(), run_id="retry")
    bundle = read_json(tmp_path / "workflow.json")
    assert bundle["state"] == job.latest.model_dump(mode="json")
    assert bundle["state"]["run_status"] == "finished"
    assert (tmp_path / "report.md").read_text(encoding="utf-8") == report
    assert [r["status"] for r in job.client.records[:2]] == ["http_error", "returned"]
    assert len(remote.calls) == len(bundle["model_calls"]) == 6
    assert writes["workflow.json"] <= len(job.latest.attempt_history) + 1
    assert writes["tool_calls.json"] < len(job.runner.records)
    assert writes["model_calls.json"] <= len(job.client.records) + 1
    assert writes["control_events.json"] == 1
    for kind in ("tool", "model"):
        name = f"{kind}_calls"
        assert bundle[name] == read_json(tmp_path / (name + ".json"))
        assert bundle[name] == CallJournal(tmp_path, kind, "retry").restore()
    for name in ("workflow.json", "tool_calls.json", "model_calls.json"):
        assert b"\n" not in (tmp_path / name).read_bytes()
    for log in tmp_path.glob("*.jsonl"):
        assert SETTINGS.api_key.encode() not in log.read_bytes()
    events = [json.loads(line) for line in (tmp_path / "events.jsonl").read_bytes().splitlines()]
    assert events == [dict(event, run_id="retry") for event in bundle["state"]["events"]]
