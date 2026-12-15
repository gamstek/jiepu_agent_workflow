"""Offline 95-peak workload. Run from jiepu_agent with Python and the test dependencies."""
from collections import defaultdict
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from macfin.orchestration.scaffold.legacy_scaffold_table import unpack_scaffold_short_context
from test_real_integration import ModelTransport, SETTINGS, WorkflowInterrupted, service, spectrum


def measure():
    source = spectrum("ZGC0119-204060")
    assert len(source.peaks) == 95
    settings = replace(SETTINGS, s3_context_mode="evidence_first", s3_kg_rule_execution=True)
    formula = ModelTransport()
    writes = defaultdict(list)
    replace_file = Path.replace
    requests = []

    def transport(request):
        body = json.loads(request.content)
        requests.append(body)
        record = job.client.records[-1]
        if record["stage"] == "S4":
            raise WorkflowInterrupted("offline benchmark reached S4")
        if record["stage"] == "S2":
            return formula(request)
        assert record["stage"] == "S3"
        answer = {}
        if record["purpose"] != "scaffold_local_review":
            packet = unpack_scaffold_short_context(json.loads(body["messages"][-1]["content"]))
            candidate = next(c for c in packet["scaffold_candidates"] if c["subtype"] == "isoflavone")
            answer = dict(candidates=[dict(candidate_id="sc1", formula_candidate_id=candidate["formula_candidate_id"],
                family_id=candidate["family_id"], subtype=candidate["subtype"], evidence_refs=candidate["evidence_refs"])])
        return httpx.Response(200, json=dict(choices=[dict(message=dict(content=json.dumps(answer)),
            finish_reason="stop")], usage=dict(prompt_tokens=1500, total_tokens=1600)))

    def count_replace(source, target):
        result = replace_file(source, target)
        if target.name in ("workflow.json", "tool_calls.json", "model_calls.json"):
            writes[target.name].append(target.stat().st_size)
        return result

    with TemporaryDirectory(prefix="workflow-io-") as directory:
        root = Path(directory) / "run"
        job = service(root, transport, settings=settings)
        with patch.object(Path, "replace", count_replace):
            started = perf_counter()
            try:
                job.run(source, run_id="bench-io")
            except WorkflowInterrupted:
                pass
            elapsed = perf_counter() - started
        assert [r["stage"] for r in job.client.records] == ["S2", "S3", "S3", "S4"]
        assert len(requests) == 4 and job.latest.run_status == "interrupted"
        bundle = json.loads((root / "workflow.json").read_bytes())
        for key in ("tool_calls", "model_calls"):
            assert bundle[key] == json.loads((root / f"{key}.json").read_bytes())
        # These logs only append in this uninterrupted process. Count their actual bytes too.
        for log in root.glob("*.jsonl"):
            with log.open("rb") as stream:
                writes[log.name] = [len(line) for line in stream]
        return dict(seconds=round(elapsed, 4), tool_calls=len(job.runner.records),
                    requests_sha256=hashlib.sha256(json.dumps(requests, sort_keys=True).encode()).hexdigest(),
                    files={k: dict(writes=len(v), bytes=sum(v)) for k, v in writes.items()},
                    total_bytes=sum(sum(v) for v in writes.values()))


if __name__ == "__main__":
    print(json.dumps(measure()))
