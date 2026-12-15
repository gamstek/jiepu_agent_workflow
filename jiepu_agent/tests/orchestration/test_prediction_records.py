import csv
import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from rdkit import Chem

from macfin.orchestration.reporting.prediction_records import (
    build_prediction_record, export_prediction_csv, save_prediction_record, structure_positions,
)
from macfin.web.workflow_app import create_workflow_app
from test_real_integration import ModelTransport, SMILES, service, spectrum
from test_scaffold_definition_recovery import rewrite


@pytest.fixture(scope="module")
def prediction_run(tmp_path_factory):
    directory = tmp_path_factory.mktemp("prediction-records")
    def change(title, payload, answer):
        if title == "StructureChoice":
            answer["candidates"] = [dict(candidate_id="low", modification_candidate_id="mod1", smiles=SMILES),
                dict(candidate_id="high", modification_candidate_id="mod1", smiles="Oc1ccc(cc1)C1=COc2ccc(O)cc2C1=O")]
        if title == "ReportSynthesis":
            for item in answer["candidate_assessments"]:
                item["model_self_rating_pct"] = 80 if item["target_id"] == "high" else 40
    remote = ModelTransport()
    run = service(directory / "run", rewrite(remote, change), prediction_table_dir=directory)
    report = run.run(spectrum(), run_id="top1-test")
    return run, report, directory, remote


def test_completed_flow_records_same_top1_in_report_json_and_csv(prediction_run):
    run, report, directory, remote = prediction_run
    record = json.loads((run.output_dir / "prediction_record.json").read_text(encoding="utf-8"))
    primary = record["primary_candidate"]
    assert len(remote.calls) == 5  # One mock flow, no added model request for records.
    assert primary["candidate_id"] == "low" and record["candidate_count"] == 2
    assert record["tied_top_candidate_ids"] == ["low", "high"]
    assert [c["score_dimensions"]["model_self"]["reported_score"] for c in record["ranked_candidates"]] == [40, 80]
    assert primary["substituent_counts"]["hydroxy"] == 2
    assert record["metric_fields_complete"] and primary["mother_core"] == "isoflavone"
    assert primary["upstream_position_hypotheses"] == ["7,4'"]
    assert primary["structure_positions"]["named_positions"]["hydroxy"] == ["7", "4'"]
    assert record["ranked_candidates"][1]["structure_positions"]["named_positions"]["hydroxy"] != ["7", "4'"]
    assert primary["canonical_smiles"] in report and "2 个结构并列最高分" in report
    assert "唯一首选" not in report
    batch = json.loads(report.split("<batch_result>")[-1].split("</batch_result>")[0])
    fields=("molecular_formula","mother_core","substituent_count","substituent_position","smiles")
    assert batch == {field: primary[field] for field in fields}
    rows = list(csv.DictReader((directory / "predictions.csv").read_text(encoding="utf-8-sig").splitlines()))
    assert len(rows) == 1 and rows[0]["完整SMILES"] == primary["canonical_smiles"]
    assert rows[0]["取代基位置"] == primary["substituent_position"]
    assert run.bundle()["prediction_record"]["primary_candidate"] == primary


def test_report_distinguishes_tied_top_records_from_a_unique_leader(prediction_run):
    from macfin.orchestration.core.service import render_report

    run, _, _, _ = prediction_run
    state = run.latest
    report = state.validation_report
    assessments = tuple(a.model_copy(update={"model_self_rating_pct": 50})
                        for a in report.synthesis.candidate_assessments)
    synthesis = report.synthesis.model_copy(update={"candidate_assessments": assessments})
    state = state.validated_update(validation_report=report.model_copy(update={"synthesis": synthesis}))
    prediction = build_prediction_record(state)
    text = render_report(state)
    assert prediction["tied_top_candidate_ids"] == ["low", "high"]
    assert prediction["primary_candidate"]["candidate_id"] == "low"
    assert "2 个结构并列最高分" in text and "唯一首选" not in text
    assert text.index("并列最高分") < text.index("SMILES")


def test_positions_come_from_final_graph_and_preserve_unknown_cores():
    quercetin = "O=c1c(O)c(-c2ccc(O)c(O)c2)oc2cc(O)cc(O)c12"
    morin = "O=c1c(O)c(-c2ccc(O)cc2O)oc2cc(O)cc(O)c12"
    q = structure_positions(Chem.MolFromSmiles(quercetin), "flavonol")
    m = structure_positions(Chem.MolFromSmiles(morin), "flavonol")
    assert q["named_positions"]["hydroxy"] == ["3", "5", "7", "3'", "4'"]
    assert m["named_positions"]["hydroxy"] == ["3", "5", "7", "2'", "4'"]
    reverse = Chem.MolToSmiles(Chem.RenumberAtoms(Chem.MolFromSmiles(morin), list(reversed(range(22)))) , canonical=False)
    assert structure_positions(Chem.MolFromSmiles(reverse), "flavonol")["named_positions"] == m["named_positions"]
    pmf = structure_positions(Chem.MolFromSmiles("COc1ccc(cc1OC)-c1cc(=O)c2c(OC)c(OC)c(OC)c(OC)c2o1"), "flavone")
    assert pmf["counts"]["methoxy"] == 6 and pmf["named_positions"]["methoxy"] == ["5", "6", "7", "8", "3'", "4'"]
    unknown = structure_positions(Chem.MolFromSmiles("COc1ccccc1"), "unknown")
    assert unknown["status"] == "unsupported_core" and unknown["groups"][0]["attachment_atom_indices"]
    assert unknown["evidence_status"] == "unverified"


def test_ledger_accumulates_concurrently_without_duplicate_resumes_or_fabricated_top1(tmp_path, prediction_run, monkeypatch):
    run, _, _, _ = prediction_run
    record = build_prediction_record(run.latest)
    report = run.latest.validation_report.model_copy(update=dict(decision="abstain", selected_structure_ids=(), synthesis=None,synthesis_status="unavailable"))
    failed = build_prediction_record(run.latest.validated_update(validation_report=report))
    assert failed["primary_candidate"] is None and failed["candidate_count"] == 0
    assert not failed["metric_fields_complete"]
    jobs = [(record, tmp_path / "first", tmp_path), (failed, tmp_path / "second", tmp_path)]
    with ThreadPoolExecutor(max_workers=2) as executor:
        list(executor.map(lambda args: save_prediction_record(*args), jobs))
    save_prediction_record(*jobs[0])  # A finalization replay updates its row.
    rows = list(csv.DictReader((tmp_path / "predictions.csv").read_text(encoding="utf-8-sig").splitlines()))
    assert len(rows) == 2
    empty = next(r for r in rows if r["预测状态"] == "no_valid_structure")
    assert empty["完整SMILES"] == empty["骨架类别"] == empty["取代基位置"] == ""
    import macfin.orchestration.reporting.prediction_records as module
    original = module._atomic_text
    def locked(path, *args):
        if str(path).endswith("predictions.csv"):
            raise PermissionError("Synthetic Excel file lock")
        return original(path, *args)
    with monkeypatch.context() as patch:
        patch.setattr(module, "_atomic_text", locked)
        status = save_prediction_record(record, tmp_path / "third", tmp_path)
    assert status["status"] == "csv_pending"
    export_prediction_csv(tmp_path)
    assert len(list(csv.DictReader((tmp_path / "predictions.csv").read_text(encoding="utf-8-sig").splitlines()))) == 3


def test_prediction_csv_download_without_socket_or_model(tmp_path, prediction_run):
    run, _, _, _ = prediction_run
    save_prediction_record(build_prediction_record(run.latest), tmp_path / "run", tmp_path)
    app = create_workflow_app(result_dir=tmp_path, history_dir=tmp_path / "history")
    # Call the registered handler directly: Windows sandbox HTTP thread dispatch
    # is unavailable here; the actual file and download headers remain checked.
    route = next(r for r in app.routes if r.path == "/api/workflow/predictions.csv")
    response = route.endpoint()
    assert response.status_code == 200 and "predictions.csv" in response.headers["content-disposition"]
    rows = list(csv.DictReader(response.path.read_text(encoding="utf-8-sig").splitlines()))
    assert len(rows) == 1 and rows[0]["主候选内部ID"] == "low"
