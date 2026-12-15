"""Offline S6 replay of frozen candidate sets. Read labels only after scoring."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

from macfin.evaluation.prediction_metrics import canonical, evaluate_ties, load_labels, molecule
from macfin.orchestration.scoring.branch_contrast import count_preferences
from macfin.orchestration.kg.kg_decisions import decision_evidence
from macfin.orchestration.reporting.prediction_records import build_prediction_record
from macfin.orchestration.core.state import WorkflowState


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def restore_bindings(workflow, state):
    """Old states lack typed bindings. Use only the matching, returned program receipts."""
    def receipt(stage, attempt_id):
        return next((r for r in reversed(workflow["model_calls"]) if r["stage"] == stage
                     and r.get("attempt_id") == attempt_id and r.get("status") == "returned"), {})

    changes = {}
    sc, mods = state.scaffold_assessment, state.modification_assessment
    if sc and sc.kg_decision_evidence is None:
        s3 = receipt("S3", sc.attempt_id)
        execution = s3.get("scaffold_kg_rule_execution")
        if execution:
            plan = dict(program_rule_execution=execution)
            if retrieval := s3.get("scaffold_kg_retrieval"):
                plan["kg_retrieval"] = (None, retrieval)
            restored = decision_evidence(sc.attempt_id, plan, sc.program_composition_evidence)
            if restored:
                changes["scaffold_assessment"] = sc.model_copy(update={"kg_decision_evidence": restored})
    if mods and sc and "count_preferences" not in workflow["state"]["modification_assessment"]:
        review = receipt("S4", mods.attempt_id).get("modification_count_review", {})
        if review.get("s3_attempt_id") == sc.attempt_id:
            changes["modification_assessment"] = mods.model_copy(update={"count_preferences": count_preferences(review)})
    return state.validated_update(**changes) if changes else state


def replay(directory, labels_path, manifest=None):
    cases = read(manifest)["entries"] if manifest else None
    folders = ([directory / "runs" / sid / "optimized" for sid in cases] if cases
               else sorted(path.parent for path in directory.glob("*/workflow.json")))
    if not folders:
        raise ValueError("No frozen runs found")
    groups = {"recorded": [], "state_only": [], "with_receipts": []}
    for folder in folders:
        workflow = read(folder / "workflow.json")
        state = WorkflowState.model_validate(workflow["state"])
        old = read(folder / "prediction_record.json")
        if (old["input_hash"] != state.input_hash or old["run_id"] != state.run_id
                or old["spectrum_id"] != state.spectrum.spectrum_id):
            raise ValueError(f"Mismatched state in {folder}")
        if cases and (old["spectrum_id"] != folder.parent.name or
                      read(folder / "timing.json")["input_sha"] != cases[folder.parent.name]["sha256"]):
            raise ValueError(f"Mismatched manifest in {folder}")
        base = build_prediction_record(state)
        after = build_prediction_record(restore_bindings(workflow, state))
        for kind, record in zip(groups, (old, base, after)):
            if {c["canonical_smiles"] for c in record["ranked_candidates"]} != {
                    c["canonical_smiles"] for c in old["ranked_candidates"]}:
                raise ValueError(f"Graph set changed in {folder}")
            groups[kind].append(record)
        print(old["spectrum_id"], len(old["tied_top_candidate_ids"]), len(base["evidence_top_candidate_ids"]),
              len(after["evidence_top_candidate_ids"]), len(after["tied_top_candidate_ids"]), after["candidate_count"])
    if cases:
        if hashlib.sha256(labels_path.read_bytes()).hexdigest() != read(manifest)["source_sha256"]:
            raise ValueError("Source hash mismatch")
        with labels_path.open(encoding="utf-8-sig", newline="") as stream:
            data = list(csv.DictReader(stream))
        labels = {sid: data[case["row"] - 1] for sid, case in cases.items()}
    else:
        labels, _ = load_labels(labels_path)
    for kind, records in groups.items():
        first = sum(bool(p["primary_candidate"]) and
                    canonical(molecule(p["primary_candidate"]["canonical_smiles"]), "ignore")
                    == canonical(molecule(labels[p["spectrum_id"]]["smiles"]), "ignore") for p in records)
        print(json.dumps(dict(group=kind, first_correct=first,
            evidence=evaluate_ties(records, labels, evidence_pool=True),
            registration=evaluate_ties(records, labels)), ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("labels", type=Path)
    parser.add_argument("--manifest", type=Path)
    args = parser.parse_args()
    replay(args.directory, args.labels, args.manifest)
