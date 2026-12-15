"""One reproducible Top-1 prediction per completed run; never reads test labels."""
import csv
import hashlib
import io
import json
import os
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from .candidate_display import CandidateLabels, CORE_NAMES, MOD_NAMES
from ..scoring.candidate_ranking import rank_structures, top_pools, tie_diagnostics
from ..core.routing import usable_structure
from ..spectrum.precursors import hypothesis_context,formula_precursor
from ..core.routing import assembly_admission
from ..scoring.scoring import score_candidates
from ..assembly.structure_features import group_counts


VERSION = "top1-prediction-1"
# Atom maps encode standard flavonoid numbering, not RDKit atom indices.
_B = "[c:101]2[c:102][c:103][c:104][c:105][c:106]2"
_A = "[c:9]2[c:8][c:7][c:6][c:5][c:10]12"
_FLAVONE = f"O=[c:4]1[c:3][c:2](-{_B})[o:1]{_A}"
_FLAVANONE = f"O=[C:4]1[C:3][C:2]({_B})[O:1]" + _A.replace("12", "21")
_FLAVANOL = f"[C:3]1[C:4][c:10]2[c:5][c:6][c:7][c:8][c:9]2[O:1][C:2]1{_B}"
_CHALCONE = "O=[C:10]([C:11]=[C:12][c:201]1[c:202][c:203][c:204][c:205][c:206]1)[c:101]1[c:102][c:103][c:104][c:105][c:106]1"
POSITION_CORES = dict(flavone=_FLAVONE, flavonol=_FLAVONE,
    isoflavone=f"O=[c:4]1[c:3](-{_B})[c:2][o:1]{_A}",
    flavanone=_FLAVANONE, flavanonol=_FLAVANONE,
    **{"flavan-3-ol": _FLAVANOL}, chalcone=_CHALCONE,
    dihydrochalcone=_CHALCONE.replace("[C:11]=[C:12]", "[C:11][C:12]"))


def ranked_predictions(state, configuration=None, *, scores=None):
    """Report, batch JSON and CSV share this ranking and exact-structure dedup."""
    if not state or not state.validation_report or not state.structure_candidates:
        return []
    from rdkit import Chem
    if scores is None:
        scores = score_candidates(state, configuration=configuration)
    report = state.validation_report
    rows = rank_structures(state.structure_candidates.candidates, report.selected_structure_ids,
        report.synthesis.candidate_assessments if report.synthesis else (),
        program_scores={r["candidate_id"]: r["overall_score"] for r in scores},
        tiers={r["candidate_id"]: r["ranking_tier"] for r in scores})
    seen, out = set(), []
    for row in rows:
        candidate = row["candidate"]
        if not usable_structure(candidate):
            continue
        mol = Chem.MolFromSmiles(candidate.smiles)
        if mol is None:
            continue
        key = Chem.MolToSmiles(mol, isomericSmiles=True)
        if key not in seen:
            seen.add(key)
            out.append(dict(row, canonical_smiles=key))
    return out


def structure_positions(molecule, subtype):
    """Describe the proposed graph, separately from experimental position proof.

    Equivalent ring numbering is resolved to a deterministic lowest-position
    representation. Unsupported cores retain canonical atom attachment indices.
    """
    from rdkit import Chem
    counts, atoms = group_counts(molecule)
    groups = []
    for name, indices in atoms.items():
        for index in indices:
            atom = molecule.GetAtomWithIdx(index)
            anchors = [n.GetIdx() for n in atom.GetNeighbors() if n.GetAtomicNum() == 6]
            if name == "methoxy":
                anchors = [c.GetIdx() for o in atom.GetNeighbors() if o.GetAtomicNum() == 8
                    for c in o.GetNeighbors() if c.GetAtomicNum() == 6 and c.GetIdx() != index]
            groups.append(dict(group=name, group_atom_index=index, attachment_atom_indices=sorted(anchors)))
    pattern = POSITION_CORES.get(subtype)
    query = Chem.MolFromSmarts(pattern) if pattern else None
    matches = molecule.GetSubstructMatches(query, uniquify=False, maxMatches=128) if query else ()
    alternatives = []
    for match in matches:
        labels = {}
        for atom, target in zip(query.GetAtoms(), match):
            number = atom.GetAtomMapNum()
            if number >= 200:
                labels[target] = str(number - 200)
            elif number >= 100:
                labels[target] = str(number - 100) + "'"
            elif 2 <= number <= 8:
                labels[target] = str(number)
        positioned = []
        for group in groups:
            names = sorted({labels[i] for i in group["attachment_atom_indices"] if i in labels})
            positioned.append(dict(group, positions=names))
        # Ring reflection (e.g. 3',4' vs 4',5') is the same graph.
        key = tuple(sorted((int(p.rstrip("'")), "'" in p, g["group"])
            for g in positioned for p in g["positions"]))
        alternatives.append((key, positioned))
    positioned = min(alternatives, key=lambda item: item[0])[1] if alternatives else [dict(g, positions=[]) for g in groups]
    named = {}
    for group in positioned:
        if group["positions"]:
            named.setdefault(group["group"], []).extend(group["positions"])
    order = lambda p: ("'" in p, int(p.rstrip("'")))
    named = {name: sorted(set(values), key=order) for name, values in named.items()}
    unlocated = [g for g in positioned if not g["positions"]]
    status = "mapped_from_smiles" if matches and not unlocated else "partial" if matches else "unsupported_core"
    text = "; ".join(MOD_NAMES.get(name, name) + "：" + ",".join(values) for name, values in named.items())
    if unlocated:
        text += ("；" if text else "") + "其他基团连接点（规范SMILES原子编号）：" + "; ".join(
            MOD_NAMES.get(g["group"], g["group"]) + "@" + ",".join(map(str, g["attachment_atom_indices"])) for g in unlocated)
    if not groups:
        text = "无所列基团"
    return dict(status=status, text=text, named_positions=named, groups=positioned,
        counts=counts, core_mapping_status="matched" if matches else "unsupported" if not pattern else "not_matched",
        evidence_status="unverified", scope="描述首选SMILES的连接位置，不表示MS/MS已确证该位置；原子编号从0开始")


def candidate_record(state, row, *, rank, labels, score):
    from rdkit import Chem
    from rdkit.Chem import rdMolDescriptors
    c = row["candidate"]
    mod = labels.mods.get(c.modification_candidate_id)
    sc = labels.scaffolds.get(mod.scaffold_candidate_id) if mod else None
    hypothesis=formula_precursor(state.facts_result.fact_card,sc.formula_candidate_id) if sc else None
    formula=next((f for f in state.facts_result.fact_card.formula_candidates if sc and f.candidate_id==sc.formula_candidate_id),None)
    subtype = sc.subtype or sc.family_id if sc else "unknown"
    mol = Chem.MolFromSmiles(row["canonical_smiles"])
    positions = structure_positions(mol, subtype)
    try:
        key = Chem.MolToInchiKey(mol)
    except (ImportError, RuntimeError):
        key = None
    counts = positions["counts"]
    count_text = "; ".join(f"{value}×{MOD_NAMES.get(name, name)}" for name, value in counts.items() if value) or "无所列基团"
    return dict(rank=rank, candidate_id=c.candidate_id, **labels.metadata(c.candidate_id),
        assembly_role=score["assembly_role"], ranking_tier=row["ranking_tier"], generation_source=c.generation_source,
        smiles=c.smiles, canonical_smiles=row["canonical_smiles"], inchikey=key,
        molecular_formula=rdMolDescriptors.CalcMolFormula(mol), mother_core=subtype,
        precursor_hypothesis=hypothesis.model_dump(mode="json") if hypothesis else None,
        mass_validation_status="conflict_hypothesis_only" if formula and formula.mass_conflict else "within_tolerance" if formula and formula.ppm_abs<=5 else "not_confirmed",
        precursor_ppm_abs=str(formula.ppm_abs) if formula else None,
        formula_origin=formula.origin if formula else None,
        assembly_admission=assembly_admission(mod) if mod else None,
        spectrum_explanation_status="partial" if mod and mod.peak_audit and mod.peak_audit.unexplained_strong_peak_ids else "not_confirmed",
        mother_core_name=CORE_NAMES.get(subtype, subtype), core_mapping_status=positions["core_mapping_status"],
        substituent_count=count_text, substituent_counts=counts,
        count_scope="完整首选结构中的游离羟基/甲氧基/C-甲基/羧酸羟基；复杂修饰内部基团也计入，复杂修饰另列",
        added_modifications=[dict(name=m.name, count=m.count) for m in mod.modifications] if mod else [],
        substituent_position=positions["text"], structure_positions=positions,
        position_evidence_status="unverified",
        upstream_position_hypotheses=[p for m in mod.modifications for p in m.position_candidates] if mod else [],
        overall_score=score["overall_score"], scoring_version=score["scoring_version"],
        score_dimensions=score["dimensions"], evidence_coverage_pct=score["evidence_coverage_pct"],
        stereo_ambiguity=list(c.stereo_ambiguity), evidence_refs=list(c.evidence_refs))


def build_prediction_record(state, configuration=None, *, score_rows=None):
    """Complete column contract, including explicit nulls for abstentions."""
    if score_rows is None:
        score_rows = score_candidates(state, configuration=configuration)
    ranking = ranked_predictions(state, configuration, scores=score_rows)
    scores = {r["candidate_id"]: r for r in score_rows}
    labels = CandidateLabels(state)
    candidates = [candidate_record(state, row, rank=i, labels=labels, score=scores[row["candidate"].candidate_id])
        for i, row in enumerate(ranking, 1)]
    primary = candidates[0] if candidates else None
    main, tied, _ = top_pools(candidates)
    report = state.validation_report
    return dict(schema_version=VERSION, run_id=state.run_id, spectrum_id=state.spectrum.spectrum_id,
        input_hash=state.input_hash, code_version=state.code_version, model_profile=state.model_profile,
        precursor_mz=str(state.spectrum.precursor_mz), adduct=state.spectrum.declared_adduct,
        mass_convention=state.spectrum.mass_convention,
        formula_review_count=state.formula_review_count,
        formula_review_records=[r.model_dump(mode="json") for r in state.formula_assessment.review_records] if state.formula_assessment else [],
        formula_review_trigger=state.formula_review_trigger.model_dump(mode="json") if state.formula_review_trigger else None,
        precursor_interpretation=hypothesis_context(
            state.facts_result.fact_card,state.formula_assessment.active_formula_ids if state.formula_assessment else ()) if state.facts_result else None,
        run_status=state.run_status, decision=report.decision if report else "abstain",
        prediction_status="candidate" if primary else "no_valid_structure",
        exit_reason=report.exit_reason if report else state.termination_reason or "未生成验证报告",
        memory_read=state.policy.memory_read, candidate_count=len(candidates),
        primary_candidate=primary, ranked_candidates=candidates,
        tied_top_candidate_ids=[c["candidate_id"] for c in main],
        evidence_top_candidate_ids=[c["candidate_id"] for c in tied],
        tie_diagnostics=tie_diagnostics(main), evidence_tie_diagnostics=tie_diagnostics(tied),
        ranking_policy="证据分降序，规范异构SMILES去重。探索图须严格超过本分支代表才优先登记，层内按生成顺序。"
                       "全部同分图见evidence_top_candidate_ids，分层不代表证据独占。",
        metric_fields_complete=bool(primary and primary["core_mapping_status"] == "matched"
            and primary["structure_positions"]["status"] == "mapped_from_smiles"),
        metric_scope="仅记录Top-1预测，不计算准确率；结构中的位置与数量不等于实验确证；无有效结构时不补造主候选")


COLUMNS = [
    ("run_id", "运行ID"), ("spectrum_id", "样品ID"), ("recorded_at", "记录时间UTC"),
    ("prediction_status", "预测状态"), ("decision", "程序裁决"), ("candidate_count", "有效候选数"),
    ("display_label", "主候选名称"), ("candidate_id", "主候选内部ID"), ("overall_score", "六维证据分"),
    ("molecular_formula", "分子式"), ("mother_core", "骨架类别"), ("mother_core_name", "骨架中文名"),
    ("substituent_count", "取代基数量"), ("substituent_counts", "取代基数量JSON"),
    ("added_modifications", "附加修饰JSON"), ("substituent_position", "取代基位置"),
    ("structure_positions", "结构位点JSON"), ("position_evidence_status", "位置证据状态"),
    ("canonical_smiles", "完整SMILES"), ("inchikey", "InChIKey"),
    ("metric_fields_complete", "四项字段可直接比较"), ("tied_top_candidate_ids", "最高分并列候选ID"),
    ("precursor_mz", "前体mz"), ("adduct", "加合物"), ("memory_read", "历史记忆读取"),
    ("exit_reason", "结束原因"), ("code_version", "流程版本"), ("scoring_version", "评分版本"),
    ("model_profile", "模型"), ("input_hash", "输入哈希"), ("output_dir", "运行目录"),
    ("assembly_role", "组装角色"), ("evidence_top_candidate_ids", "全部最高证据分候选ID"),
    ("top_graphs", "首位图集合JSON")]


def csv_values(record):
    primary = record.get("primary_candidate") or {}
    values = dict(record, **primary)
    if "ranked_candidates" in record:
        ids = record.get("evidence_top_candidate_ids", record.get("tied_top_candidate_ids", ()))
        values["top_graphs"] = [{k: c[k] for k in ("candidate_id", "canonical_smiles", "mother_core")}
                                for c in record["ranked_candidates"] if c["candidate_id"] in ids]
    return {header: json.dumps(values.get(key), ensure_ascii=False, sort_keys=True) if isinstance(values.get(key), (dict, list))
        else "" if values.get(key) is None else values[key] for key, header in COLUMNS}


def _csv_text(records):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=[header for _, header in COLUMNS])
    writer.writeheader()
    writer.writerows(csv_values(record) for record in records)
    return buffer.getvalue()


def _atomic_text(path, text, encoding="utf-8"):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def export_prediction_csv(directory):
    """Serialize exports with ledger writes, including concurrent web runs."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(directory / "predictions.sqlite"), timeout=30) as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("CREATE TABLE IF NOT EXISTS predictions (record_key TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        records = [json.loads(row[0]) for row in connection.execute("SELECT payload FROM predictions ORDER BY rowid")]
        path = directory / "predictions.csv"
        _atomic_text(path, _csv_text(records), "utf-8-sig")
    return path


def save_prediction_record(record, output_dir, table_dir):
    """Idempotent per run, crash-recoverable ledger; Excel locks cannot lose rows."""
    output_dir, table_dir = Path(output_dir).resolve(), Path(table_dir).resolve()
    table_dir.mkdir(parents=True, exist_ok=True)
    record = dict(record, output_dir=str(output_dir), recorded_at=datetime.now(timezone.utc).isoformat())
    _atomic_text(output_dir / "prediction_record.json", json.dumps(record, ensure_ascii=False, indent=2))
    _atomic_text(output_dir / "prediction_record.csv", _csv_text([record]), "utf-8-sig")
    identity = hashlib.sha256((str(output_dir) + "\n" + record["run_id"]).encode()).hexdigest()
    # Commit the authoritative row before attempting a CSV replacement.
    with sqlite3.connect(str(table_dir / "predictions.sqlite"), timeout=30) as connection:
        connection.execute("CREATE TABLE IF NOT EXISTS predictions (record_key TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        connection.execute("INSERT INTO predictions VALUES (?, ?) ON CONFLICT(record_key) DO UPDATE SET payload=excluded.payload",
            (identity, json.dumps(record, ensure_ascii=False)))
    try:
        path = export_prediction_csv(table_dir)
        status = dict(status="saved", csv_path=str(path), ledger_path=str(table_dir / "predictions.sqlite"))
    except OSError as exc:
        status = dict(status="csv_pending", csv_path=str(table_dir / "predictions.csv"),
            ledger_path=str(table_dir / "predictions.sqlite"), reason=str(exc))
    _atomic_text(output_dir / "prediction_export.json", json.dumps(status, ensure_ascii=False, indent=2))
    return status
