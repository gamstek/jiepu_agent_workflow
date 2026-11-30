"""Offline Top-K evaluation of online retrieval. Never makes network/model calls."""
import json
import hashlib
import re
from pathlib import Path

from macfin.retrieval.inputs import read_csv_rows
from macfin.retrieval.transport import write_json

KEY = re.compile(r"^[A-Z]{14}-[A-Z]{10}-[A-Z]$")


def identities(row):
    """Exact connectivity / stereo identities, without tautomer or salt normalization."""
    smiles = row.get("smiles") or row.get("SMILES")
    inchi = row.get("inchi") or row.get("InChI")
    key = str(row.get("inchikey") or row.get("inchi_key") or row.get("InChIKey") or "").strip().upper()
    if smiles or inchi:
        try:
            from rdkit import Chem, rdBase
        except ImportError as exc:
            raise ImportError("SMILES评测需要RDKit：python -m pip install -r requirements-retrieval.txt") from exc
        with rdBase.BlockLogs():
            mol = Chem.MolFromSmiles(str(smiles).strip()) if smiles else Chem.MolFromInchi(str(inchi).strip())
        if mol is None:
            return None
        for atom in mol.GetAtoms():
            atom.SetAtomMapNum(0)
        strict = Chem.MolToSmiles(mol, canonical=True, isomericSmiles=True)
        flat = Chem.Mol(mol)
        Chem.RemoveStereochemistry(flat)
        connection = Chem.MolToSmiles(flat, canonical=True, isomericSmiles=True)
        derived_key = Chem.MolToInchiKey(mol)
        # Conflicting labels/annotations cannot count as a correct structure.
        if key and (not KEY.fullmatch(key) or derived_key != key):
            return None
        return dict(connectivity=connection, strict=strict, key=derived_key)
    if KEY.fullmatch(key):
        return dict(connectivity=None, strict=None, key=key)
    return None


def same(a, b, mode):
    if not a or not b:
        return None
    if a[mode] is not None and b[mode] is not None:
        return a[mode] == b[mode]
    if a["key"] and b["key"]:
        return a["key"] == b["key"] if mode == "strict" else a["key"].split("-")[0] == b["key"].split("-")[0]
    return None


def load_labels(path):
    path = Path(path)
    if path.suffix.lower() == ".json":
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        rows = data if isinstance(data, list) else data.get("labels", [data])
    else:
        rows = read_csv_rows(path)
    labels = {}
    for index, row in enumerate(rows, 1):
        sid = row.get("spectrum_id") or row.get("ID") or row.get("id")
        if not sid:
            match = re.search(r"(?im)^\s*>compound\s+([^\s]+)", row.get("input") or row.get("prompt") or "")
            sid = match.group(1) if match else None
        if not sid:
            raise ValueError(f"Label row {index} has no spectrum_id")
        identity = identities(row)
        if identity is None:
            raise ValueError(f"Invalid or conflicting ground-truth structure for {sid}")
        if sid in labels and same(labels[sid]["identity"], identity, "strict") is not True:
            raise ValueError(f"Conflicting labels for {sid}")
        labels[str(sid)] = dict(identity=identity, reference_group=str(row.get("reference_group") or "unspecified"))
    return labels


def evaluate(run_directory, labels_path, output_dir):
    run_directory, output_dir = Path(run_directory), Path(output_dir)
    manifest = json.loads((run_directory / "manifest.json").read_text(encoding="utf-8"))
    if manifest["configuration"]["top_k"] < 10:
        raise ValueError("Top-1/5/10 evaluation requires retrieval --top-k at least 10")
    results = json.loads((run_directory / "results.json").read_text(encoding="utf-8"))["results"]
    if len({r["spectrum_id"] for r in results}) != len(results):
        raise ValueError("Duplicate spectrum IDs in retrieval results")
    labels = load_labels(labels_path)
    sources = manifest["sources"]
    rows = []
    for result in results:
        sid = result["spectrum_id"]
        label = labels.get(sid)
        if label is None:
            continue
        by_source = {s["source"]: s for s in result["source_results"]}
        for source in sources:
            searched = by_source.get(source, {})
            candidates = searched.get("candidates", [])
            identified = [identities(c) for c in candidates]
            row = dict(spectrum_id=sid, source=source, reference_group=label["reference_group"],
                       status=searched.get("status", result["status"]), incomplete=searched.get("incomplete", True),
                       elapsed_seconds=result["elapsed_seconds"], candidate_count=len(candidates),
                       unassessable_candidate_count=sum(i is None for i in identified))
            for mode in ("connectivity", "strict"):
                # Collapse equivalent structures for each evaluation target,
                # keeping first appearance and the actual retrieval order.
                unique = []
                for identity in identified:
                    if identity is None or not any(same(identity, prior, mode) is True for prior in unique if prior):
                        unique.append(identity)
                rank = next((i for i, identity in enumerate(unique, 1) if same(label["identity"], identity, mode) is True), None)
                row[mode + "_rank"] = rank
                for k in (1, 5, 10):
                    row[f"{mode}_top{k}"] = rank is not None and rank <= k
            rows.append(row)
    groups = {}
    for source in sources:
        for group in ["all", *sorted({r["reference_group"] for r in rows if r["reference_group"] != "all"})]:
            subset = [r for r in rows if r["source"] == source and (group == "all" or r["reference_group"] == group)]
            if not subset:
                continue
            total = len(subset)
            entry = dict(total=total, completed=sum(r["status"] == "completed" for r in subset),
                         incomplete=sum(r["incomplete"] for r in subset),
                         errors=sum(r["status"] in ("error", "invalid_query", "disabled") for r in subset),
                         with_candidates=sum(r["candidate_count"] > 0 for r in subset), metrics={})
            entry.update(completion_rate_pct=round(100 * entry["completed"] / total, 2),
                         mean_elapsed_seconds=round(sum(r["elapsed_seconds"] for r in subset) / total, 3))
            for mode in ("connectivity", "strict"):
                for k in (1, 5, 10):
                    correct = sum(r[f"{mode}_top{k}"] for r in subset)
                    entry["metrics"][f"{mode}_top{k}"] = dict(correct=correct, total=total, accuracy_pct=round(100 * correct / total, 2))
            groups[source + ":" + group] = entry
    matched_ids = {r["spectrum_id"] for r in results} & labels.keys()
    summary = dict(schema_version="retrieval-topk-1", evaluated_samples=len(matched_ids),
                   processed_samples=len(results), expected_samples=len(manifest["spectrum_ids"]),
                   unfinished_sample_ids=sorted(set(manifest["spectrum_ids"]) - {r["spectrum_id"] for r in results}),
                   unlabeled_sample_ids=[r["spectrum_id"] for r in results if r["spectrum_id"] not in labels],
                   unused_label_count=len(labels.keys() - matched_ids), groups=groups,
                   labels_sha256=hashlib.sha256(Path(labels_path).read_bytes()).hexdigest(),
                   limitations=["Network failures and incomplete/no-hit queries remain in processed labeled sample denominators",
                                "Unfinished samples are listed separately, not silently treated as completed",
                                "Unknown candidate identity counts as no verified hit, never silently promoted",
                                "No tautomer, salt or protonation normalization; strict means full identity, not experimental stereo confirmation",
                                "Timing is per spectrum across all selected sources, not per-source latency",
                                "Reference-group labels are supplied offline; membership is not inferred from successful retrieval",
                                "Top-K is limited by the saved retrieval top_k; request at least 10 for full Top-10 assessment"])
    output_dir.mkdir(parents=True, exist_ok=True)
    write_json(output_dir / "summary.json", summary)
    write_json(output_dir / "per_sample.json", rows)
    import csv
    if rows:
        with (output_dir / "per_sample.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    text = ["# 在线谱库检索评测", "", f"已评测 {summary['evaluated_samples']} 个有标签样品；未完成 {len(summary['unfinished_sample_ids'])} 个。", "",
            "网络失败、未命中和部分检索仍计入已处理样品分母；按来源分别统计。", "",
            "|来源/分组|样品数|完整检索|连接关系 Top-1 / 5 / 10|完整结构 Top-1 / 5 / 10|", "|---|---:|---:|---|---|"]
    for name, group in groups.items():
        rates = [" / ".join(f"{group['metrics'][f'{mode}_top{k}']['accuracy_pct']}%" for k in (1, 5, 10)) for mode in ("connectivity", "strict")]
        text.append(f"|{name}|{group['total']}|{group['completed']}|{rates[0]}|{rates[1]}|")
    text.extend(["", *summary["limitations"]])
    (output_dir / "report.md").write_text("\n".join(text), encoding="utf-8")
    return summary
