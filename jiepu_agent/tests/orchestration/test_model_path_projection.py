"""Real request encoding, mocked transport, local provenance preserved."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import PureWindowsPath

import httpx
import pytest

from macfin.orchestration.scaffold.legacy_scaffold_table import recorded_request_payload
from macfin.orchestration.llm.model_client import JsonModelClient
from macfin.orchestration.llm.model_paths import model_view
from macfin.orchestration.core.real_nodes import ScaffoldChoice
from macfin.orchestration.scaffold.scaffold_evidence_plan import _library_context
from macfin.orchestration.core.schemas import Stage
from macfin.orchestration.llm.stage_input import project_stage_input
from test_library_and_repairs import config
from test_real_integration import SETTINGS, ModelTransport, service, spectrum
from test_scaffold_factoring import short_packet


def library(root):
    path = root + "/spectra.json"
    search = dict(sources=[dict(name="local", path=path, sha256="b" * 64)],
                  matches=[dict(source_path=path, source_sha256="b" * 64, record_id="r1")])
    return dict(status="matched", search=search, hypothesis_searches=[dict(search=deepcopy(search))])


def test_short_shared_sources_keep_source_match_join_and_digest():
    raw = library(r"C:\private\lab A")
    original = deepcopy(raw)
    view = _library_context(raw)
    assert view["shared_sources"][0]["path"] == "spectra.json#bbbbbbbbbbbb"
    for search in (view["search"], view["hypothesis_searches"][0]["search"]):
        assert search["matches"][0]["source_path"] == view["shared_sources"][0]["path"]
        assert "sources" not in search
    assert raw == original and view == _library_context(library("/var/other folder"))
    assert model_view(view) == view
    assert model_view({"path": "/another/spectra.json", "sha256": "a"*64})["path"] != view["shared_sources"][0]["path"]


def test_paths_in_metadata_and_errors_preserve_scientific_text():
    unchanged = ["https://example.org/a/b", "skills/x/rules/a.md", r"C/C=C\C", "m/z",
                 "−CH3·/H2O/CO", "ESI/APCI/EI", "[M+H]+/[M-H]-/[M+Na]+", "call-/rule-/input-",
                 "1,3A⁺/1,3B⁺/0,2B⁺", "C2O2", "#/$defs/Peak"]
    data = dict(mixed=(r"\\private\share\test.mgf", "file:///tmp/private/run/test.mgf",
                       PureWindowsPath("E:/private/sub/test.mgf"), "/mnt/private/sample/test.mgf"),
                errors=["missing '/private/my sample/test.mgf'", r"failed C:\private\test.mgf",
                        "源文件 /tmp/private/test.mgf 行 2"], text=unchanged)
    view = model_view(data)
    assert view["mixed"] == ("test.mgf",) * 4
    assert view["text"] == unchanged
    assert view["errors"] == ["missing 'test.mgf'", "failed test.mgf", "源文件 test.mgf 行 2"]


def test_provenance_keys_and_inline_paths_do_not_expose_the_directory_or_merge_sources():
    data = {r"E:\first\ref.mgf": 1, "/srv/other/ref.mgf": 2, "ref.mgf": 3,
            "errors": [r"read:C:\private folder\sample.mgf", "source:/var/log/data.csv"]}
    assert model_view(data) == {"ref.mgf#2": 1, "ref.mgf#3": 2, "ref.mgf": 3,
                                "errors": ["read:sample.mgf", "source:data.csv"]}
    assert r"E:\first\ref.mgf" in data


@pytest.mark.parametrize("mode", ["legacy", "legacy_table", "short", "full"])
def test_cross_directory_restore_and_exact_wire_budget(mode):
    sent = []
    def respond(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"candidates":[]}'}}]})

    settings = replace(SETTINGS, s3_context_mode=mode if mode.startswith("legacy") else "evidence_first",
                       s3_max_input_tokens=300000, s3_total_input_tokens=300000)
    saved = []
    for root in ("C:/private/" + "a"*180, "/private/elsewhere"):
        client = JsonModelClient(settings, transport=httpx.MockTransport(respond))
        try:
            client.restore(saved)
            client.attempt_id = "run:S3:1"
            lib = library(root)
            data = dict(library_retrieval=lib, rules=[], meta=dict(path=root+"/file.mgf"))
            packet = dict(short_packet(), **data)
            plan = dict(packet=packet, loss_candidate_ids=[])
            if mode == "full":
                plan.update(full_review_reasons=["test"], required_records=packet)
            client.request(Stage.SCAFFOLD, "review", data, ScaffoldChoice, scaffold_plan=plan)
            record, = client.records
            assert record["request"] == sent[0]
            assert "private" not in json.dumps(record["request"])
            assert recorded_request_payload(record)["library_retrieval"] == model_view(lib)
            assert lib == library(root)
            if mode != "legacy":
                exact = client._s3_input_counts(*(m["content"] for m in sent[0]["messages"]))
                assert exact["estimated_input_tokens"] == record["input_budget"]["estimated_input_tokens"]
            saved = deepcopy(client.records)
        finally:
            client.close()
    assert len(sent) == 1 and saved[0]["replay_count"] == 1


def test_stage_character_counts_do_not_reintroduce_the_directory_length():
    def projected(root):
        packet = dict(fact_card=dict(peaks=[]), library_retrieval=library(root))
        before = deepcopy(packet)
        view = project_stage_input(packet)
        assert packet == before
        return view

    assert projected("C:/private/" + "x" * 118) == projected("/home/user")


def test_library_path_stays_in_local_audit_only(tmp_path, monkeypatch):
    raw = spectrum()
    cfg = config(tmp_path, records=[dict(id="id", name="synthetic", precursor_mz=float(raw.precursor_mz),
        adduct=raw.declared_adduct, formula="C15H10O4", peaks=[[float(p.mz), float(p.relative_intensity_pct)]
                                                              for p in raw.peaks])])
    monkeypatch.setenv("WORKFLOW_LIBRARY_CONFIG", str(cfg))
    remote = ModelTransport()
    run = service(tmp_path/"run", remote)
    run.run(raw, run_id="path-test")
    source = str(tmp_path/"reference.json")
    assert run.latest.retrieval_result.search.matches[0].source_path == source
    for file in ("tool_calls.json", "workflow.json"):
        assert json.dumps(source, ensure_ascii=False) in (run.output_dir/file).read_text(encoding="utf-8")
    assert all(tmp_path.name not in str(call["messages"]) for call in remote.calls)
