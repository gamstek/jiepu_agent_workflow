import csv
import json

import pytest

from macfin.evaluation.prediction_metrics import evaluate, load_predictions, write_outputs


QUERCETIN = "O=c1c(O)c(-c2ccc(O)c(O)c2)oc2cc(O)cc(O)c12"
MORIN = "O=c1c(O)c(-c2ccc(O)cc2O)oc2cc(O)cc(O)c12"
CHALCONE = "O=C(/C=C/c1ccc(O)cc1)c1c(O)cc(O)cc1"


def csv_file(path, rows, encoding="utf-8-sig"):
    with path.open("w", encoding=encoding, newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return path


def label(sid, smiles=QUERCETIN, core="黄酮醇"):
    return dict(input=f"Test spectrum\n>compound {sid}\n>parentmass 303.0497", smiles=smiles,
        mother_core=core, substituent_count="5OH", substituent_position="3,5,7,3',4'")


def prediction(sid, smiles=QUERCETIN, core="flavonol", run_id=None, time="2026-11-17T00:00:00+00:00"):
    return {"运行ID": run_id or sid, "样品ID": sid, "记录时间UTC": time,
        "预测状态": "candidate" if smiles else "no_valid_structure", "完整SMILES": smiles,
        "骨架类别": core, "取代基数量": "999OH", "取代基位置": "0,1"}


def test_any_number_top1_metrics_include_abstention_and_do_not_trust_free_text(tmp_path):
    labels = csv_file(tmp_path / "labels.csv", [label(sid) for sid in ("A", "B", "C", "not_run")])
    predictions = csv_file(tmp_path / "predictions.csv", [prediction("A"), prediction("B", MORIN), prediction("C", "")], "gb18030")
    summary, rows = evaluate(predictions, labels)
    assert summary["total"] == 3 and summary["abstentions"] == 1
    assert summary["metrics"]["mother_core"]["correct"] == 2
    assert summary["metrics"]["substituent_count"]["correct"] == 2
    assert summary["metrics"]["smiles"]["correct"] == summary["metrics"]["substituent_position"]["correct"] == 1
    assert summary["metrics"]["smiles"]["accuracy_pct"] == pytest.approx(33.3333)
    assert rows[0]["predicted_counts"]["hydroxy"] == 5
    directory = write_outputs(tmp_path / "output", summary, rows)
    assert json.loads((directory / "metrics_summary.json").read_text(encoding="utf-8"))["total"] == 3
    assert len(list(csv.DictReader((directory / "sample_metrics.csv").open(encoding="utf-8-sig", newline="")))) == 3
    # Re-running after another result was appended uses the new total, not 25.
    csv_file(predictions, [prediction(sid) for sid in ("A", "B", "C", "not_run")])
    assert evaluate(predictions, labels)[0]["total"] == 4


def test_duplicate_runs_latest_samples_and_unmatched_ids_are_explicit(tmp_path):
    labels = csv_file(tmp_path / "labels.csv", [label("A")])
    old = prediction("A", MORIN, run_id="old")
    new = prediction("A", run_id="new", time="2026-11-17T01:00:00+00:00")
    path = csv_file(tmp_path / "predictions.csv", [old, new, new])
    assert evaluate(path, labels)[0]["total"] == 2
    summary, rows = evaluate(path, labels, repeats="latest")
    assert summary["total"] == 1 and rows[0]["run_id"] == "new"
    assert summary["selection"]["duplicate_run_records_removed"] == 1
    csv_file(path, [prediction("UNKNOWN")])
    with pytest.raises(ValueError, match="UNKNOWN"):
        evaluate(path, labels)
    # A directory contains only final single-run records; unfinished runs skip.
    for folder, status in [("finished", "finished"), ("paused", "running")]:
        directory = tmp_path / folder
        directory.mkdir()
        (directory / "prediction_record.json").write_text(json.dumps(dict(spectrum_id="A", run_id=folder,
            run_status=status, prediction_status="no_valid_structure", primary_candidate=None)), encoding="utf-8")
    records, _, selection = load_predictions(tmp_path)
    assert len(records) == 1 and selection["skipped_unfinished"] == 1


def test_stereo_policy_and_unknown_position_mapping_are_not_silent(tmp_path):
    labels = csv_file(tmp_path / "labels.csv", [label("A", CHALCONE, "查尔酮"), label("B", "COc1ccccc1", "custom")])
    path = csv_file(tmp_path / "predictions.csv", [prediction("A", CHALCONE.replace("/", ""), "chalcone"),
        prediction("B", "COc1ccccc1", "custom")])
    assert evaluate(path, labels)[0]["metrics"]["smiles"]["correct"] == 2
    strict, _ = evaluate(path, labels, stereo="strict")
    assert strict["metrics"]["smiles"]["correct"] == 1
    positions = strict["metrics"]["substituent_position"]
    assert positions["unassessable"] == 1 and positions["accuracy_pct"] is None and positions["total"] == 2
