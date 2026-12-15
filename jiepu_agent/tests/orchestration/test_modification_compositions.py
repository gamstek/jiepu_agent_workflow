"""Exercise S3 annotations, scoped S4 requests, and the downstream reporting views."""
from dataclasses import replace
import json

import httpx
import pytest

from macfin.orchestration.llm import model_client
from macfin.orchestration.scaffold.legacy_scaffold_table import recorded_request_payload
from macfin.orchestration.llm.model_client import JsonModelClient, ModelSettings
from macfin.orchestration.spectrum.peak_coverage import peak_coverage
from macfin.orchestration.core.real_nodes import ModificationChoice
from macfin.orchestration.core.recovery import fingerprint
from macfin.orchestration.scaffold.scaffold_composition_evidence import modification_compositions
from macfin.orchestration.core.schemas import Stage
from test_real_integration import SETTINGS, service
from test_scaffold_evidence_first import S3Transport, flavonoid_spectrum
from test_scaffold_path_codec import tokenizer_file


def test_handoff_does_not_count_program_annotations_as_model_assignments(tmp_path):
    def initial(packet, formula_id):
        parent = next(c for c in packet["scaffold_candidates"] if c["subtype"] == "flavonol")
        return dict(candidates=[dict(candidate_id="parent", formula_candidate_id=formula_id,
            family_id=parent["family_id"], subtype="flavonol", evidence_refs=parent["evidence_refs"])])

    upstream = S3Transport("C15H10O7", initial)

    def respond(request):
        record = job.client.records[-1]
        if record["stage"] in ("S2", "S3"):
            return upstream(request)
        data = recorded_request_payload(record)
        if record["stage"] == "S4":
            parent, = data["scaffolds"]
            ids = parent["program_composition"]["by_peak"]
            assert "p0008" in ids and parent["peak_assignments"] == []
            assert "p0008" in data["unexplained_strong_peaks"]["parent"]
            loss = next(r for r in data["fragment_relationships"]["formula_loss_candidates"]
                        if r["candidate_id"] in ids.values() and r["assignment_fields"]["peak_id"] != "p0008")
            option = next(o for o in parent["composition_options"]
                          if [(m["name"], m["count"]) for m in o["modifications"]] == [("hydroxy", 4)])
            reply = dict(candidates=[dict(candidate_id="mod", scaffold_candidate_id="parent",
                composition_option_id=option["option_id"], evidence_refs=parent["evidence_refs"],
                peak_assignments=[dict(loss["assignment_fields"], channel="composition")])])
        elif record["stage"] == "S5":
            mod, = data["modifications"]
            assert "p0008" in mod["program_composition"]["peak_ids"]
            assert len(mod["peak_assignments"]) == 1
            reply = dict(candidates=[dict(candidate_id="str", modification_candidate_id="mod",
                smiles="O=c1c(O)c(-c2ccc(O)c(O)c2)oc2cc(O)cc(O)c12")])
        else:
            audit, = data["peak_analysis"]
            row = next(dict(zip(audit["columns"], r, strict=True)) for r in audit["rows"] if r[0] == "p0008")
            assert row["assignment"] is None and row["status"] == "unexplained"
            loss_id = row["program_composition_assignment"]["loss_candidate_id"]
            assert loss_id in {r[0] for r in data["derived_precursor_losses"]["rows"]}
            assert data["program_composition_scope"]
            ref = data["input_evidence_id"]
            statement = dict(text="fixture", evidence_refs=[ref])
            reply = dict(headline="fixture", headline_evidence_refs=[ref],
                sections=[dict(topic=t, statements=[statement]) for t in
                          ("分子式", "母核", "取代基与位置", "碎片与路径", "结构与风险")],
                candidate_assessments=[dict(**t, confidence_level="weak", supports=[statement],
                    uncertainty="fixture") for t in data["report_targets"]])
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(reply)}}]})

    job = service(tmp_path, respond, settings=replace(SETTINGS, s3_context_mode="evidence_first",
        s3_kg_rule_execution=False, s3_max_input_tokens=250000, s3_total_input_tokens=250000))
    report = job.run(flavonoid_spectrum(), run_id="composition-handoff")
    assert job.latest.validation_report.selected_structure_ids == ("str",)
    assert job.latest.validation_report.synthesis_status == "completed"
    assert "程序补录组成" in report
    audit = job.latest.modification_assessment.candidates[0].peak_audit
    assert peak_coverage(audit)["explained_strong_peak_count"] == 1
    assert "p0008" in audit.unexplained_strong_peak_ids
    counts = [len([r for r in audit.rows if r.is_strong and r.status != "precursor"]), 1,
              sum(r.is_strong and r.assignment is None and r.program_composition_assignment is not None
                  for r in audit.rows)]
    assert f"|{counts[0]}|1|{counts[2]}|{counts[0] - 1 - counts[2]}|" in report
    assessment = job.latest.scaffold_assessment
    card = job.latest.facts_result.fact_card
    parent = dict(candidate_id="parent", formula_candidate_id=upstream.formula_id)
    # A relation outside the bounded view stays pending, with no dangling ID in the request.
    hidden = dict(scaffolds=[parent])
    inherited = modification_compositions(assessment, card, hidden)
    assert "p0008" in inherited["parent"]
    assert "p0008" in parent["program_composition"]["pending_peak_ids"]
    assert parent["program_composition"]["by_peak"] == {}
    wrong = dict(scaffolds=[dict(candidate_id="parent", formula_candidate_id="other")])
    assert modification_compositions(assessment, card, wrong) == {}
    assert modification_compositions(assessment, card, dict(scaffolds=[])) == {}


@pytest.mark.parametrize("mode", ["enabled", "disabled", "no_tokenizer", "costlier", "mismatch"])
def test_modification_table_delivery_and_safe_fallback(tokenizer_file, monkeypatch, mode):
    settings = replace(SETTINGS, s4_table=mode != "disabled",
                       s3_tokenizer_file="" if mode == "no_tokenizer" else tokenizer_file)
    def respond(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"candidates":[]}'}}]})
    client = JsonModelClient(settings, transport=httpx.MockTransport(respond))
    payload = dict(peaks=[dict(peak_id=f"p{i}", mz=str(i), relative_intensity_pct="11") for i in range(70)],
        fragment_relationships=dict(formula_loss_candidates=[dict(candidate_id="a"), dict(candidate_id="b")]),
        scaffolds=[dict(candidate_id=i, composition_options=[{"id": "same"}]) for i in ["s1", "s2"]],
        missing_branch_tasks=[dict(scaffold_candidate_id=i) for i in ["s1", "s2"]])
    if mode == "costlier":
        monkeypatch.setattr(client, "_s3_token_lengths", lambda *texts: [10, 100, 50, 80])
    if mode == "mismatch":
        monkeypatch.setattr(model_client, "pack_modification_context", lambda data: {"peaks": []})
    try:
        client.request(Stage.MODIFICATION, "fixture", payload, ModificationChoice)
    finally:
        client.close()
    record, = client.records
    assert recorded_request_payload(record) == payload
    system, user = record["request"]["messages"]
    assert json.loads(system["content"].split("JSON Schema:\n")[1])["title"] == "ModificationChoice"
    assert "scaffold_context_encoding" not in record
    wire = json.loads(user["content"])
    if mode == "disabled":
        assert wire == payload and "modification_context_encoding" not in record
        return
    audit = record["modification_context_encoding"]
    if mode == "enabled":
        assert audit["round_trip_verified"] and audit["saved"] > 0
        assert "$table" in wire["peaks"]
        for key in ("scaffolds", "missing_branch_tasks", "fragment_relationships"):
            assert wire[key] == payload[key]
    else:
        assert wire == payload and audit["fallback"] == dict(costlier="no_token_reduction",
            mismatch="round_trip_mismatch", no_tokenizer="tokenizer_not_configured")[mode]


def test_s4_switches_are_independent_and_fingerprinted(tmp_path, monkeypatch):
    path = tmp_path / "config.py"
    path.write_text("base_url='https://test.invalid'\napi_key='test'\nmodel='test-model'\n")
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **kw: None)
    for key in ("WORKFLOW_S4_TABLE", "WORKFLOW_S4_PROGRAM_COMPOSITION", "WORKFLOW_S3_TOKENIZER_FILE",
                "WORKFLOW_S3_CONTEXT_MODE"):
        monkeypatch.delenv(key, raising=False)
    default = ModelSettings.from_config(path)
    assert default.s4_program_composition and not default.s4_table
    monkeypatch.setenv("WORKFLOW_S4_TABLE", "true")
    table = ModelSettings.from_config(path)
    assert table.s4_program_composition and table.s4_table
    monkeypatch.setenv("WORKFLOW_S4_PROGRAM_COMPOSITION", "false")
    table_only = ModelSettings.from_config(path)
    assert not table_only.s4_program_composition and table_only.s4_table
    assert len({fingerprint(s, "fixture")[0] for s in (default, table, table_only)}) == 3
