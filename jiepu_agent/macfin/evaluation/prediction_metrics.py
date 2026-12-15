"""Evaluate the four agreed Top-1 metrics for however many runs have finished."""
import csv
import hashlib
import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from macfin.orchestration.reporting.candidate_display import CORE_NAMES
from macfin.orchestration.scoring.candidate_ranking import tie_diagnostics
from macfin.orchestration.reporting.prediction_records import structure_positions
from macfin.orchestration.assembly.structure_features import group_counts


VERSION = "top1-four-metrics-1"
METRICS = {
    "substituent_count": "取代基数量",
    "mother_core": "骨架类别",
    "smiles": "完整SMILES",
    "substituent_position": "取代基位置",
}
ALIASES = {**{name: name for name in CORE_NAMES}, **{name: key for key, name in CORE_NAMES.items()},
    "黄烷醇": "flavan-3-ol", "flavanol": "flavan-3-ol", "flavan_3_ol": "flavan-3-ol",
    "二氢黄酮": "flavanone", "黄烷酮": "flavanone", "黄烷-3-醇": "flavan-3-ol"}
COUNT_NAMES = {"hydroxy": "羟基", "methoxy": "甲氧基", "methyl": "甲基", "carboxylic_hydroxy": "羧酸羟基"}


def first(row, *names):
    for name in names:
        value = row.get(name)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def read_csv(path):
    """Accept service UTF-8 BOM and CSV files re-saved by Chinese Excel."""
    raw = Path(path).read_bytes()
    encodings = ["utf-16"] if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else ["utf-8-sig", "gb18030"]
    for encoding in encodings:
        try:
            text = raw.decode(encoding)
        except UnicodeError:
            continue
        csv.field_size_limit(16 * 1024 * 1024)
        reader = csv.DictReader(io.StringIO(text, newline=""))
        if not reader.fieldnames:
            raise ValueError(f"CSV没有列名：{path}")
        rows = [{str(k).strip(): v for k, v in row.items() if k is not None}
            for row in reader if any(v for v in row.values())]
        return rows, encoding
    raise ValueError(f"无法识别CSV编码（支持UTF-8、GB18030、UTF-16）：{path}")


def sample_id(row):
    explicit = first(row, "spectrum_id", "样品ID", "ID", "id", "compound_id", "sample_id")
    if explicit:
        return explicit
    prompt = first(row, "input", "prompt", "输入")
    match = re.search(r"^\s*>compound\s+([^\s]+)", prompt, re.M | re.I)
    return match.group(1) if match else ""


def normalize_core(value):
    value = value.strip()
    return ALIASES.get(value, ALIASES.get(value.lower(), value.lower()))


def molecule(smiles):
    from rdkit import Chem, rdBase
    if not smiles:
        return None
    with rdBase.BlockLogs():
        mol = Chem.MolFromSmiles(smiles)
    if mol is not None:
        for atom in mol.GetAtoms():
            atom.SetAtomMapNum(0)
    return mol


def canonical(mol, stereo):
    from rdkit import Chem
    result = Chem.Mol(mol)
    if stereo == "ignore":
        Chem.RemoveStereochemistry(result)
    return Chem.MolToSmiles(result, canonical=True, isomericSmiles=True)


def _file_source(path, encoding=None):
    path = Path(path).resolve()
    return dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest(), encoding=encoding)


def load_labels(path):
    rows, encoding = read_csv(path)
    labels = {}
    for number, row in enumerate(rows, 2):
        sid = sample_id(row)
        if not sid:
            raise ValueError(f"标签第{number}行缺少样品ID，也未在input中找到>compound：{path}")
        label = dict(spectrum_id=sid, row_number=number,
            smiles=first(row, "smiles", "SMILES", "canonical_smiles", "真实SMILES", "完整SMILES"),
            mother_core=normalize_core(first(row, "mother_core", "骨架类别", "母核", "mother_core_name")),
            count_annotation=first(row, "substituent_count", "取代基数量"),
            position_annotation=first(row, "substituent_position", "取代基位置"))
        if sid in labels:
            old = labels[sid]
            a, b = molecule(old["smiles"]), molecule(label["smiles"])
            same = a is not None and b is not None and canonical(a, "strict") == canonical(b, "strict")
            if not same or old["mother_core"] != label["mother_core"]:
                raise ValueError(f"标签中样品ID重复且真值冲突：{sid}（第{old['row_number']}、{number}行）")
        labels[sid] = label
    return labels, _file_source(path, encoding)


def _csv_prediction(row):
    sid = sample_id(row)
    if not sid:
        raise ValueError("预测表有一行缺少样品ID，不能按行号或前体质量猜测匹配")
    # Empty SMILES remains an abstention, even if a display name was supplied.
    status = first(row, "prediction_status", "预测状态")
    if not status:
        raise ValueError(f"{sid}缺少预测状态；请使用v0.16导出的predictions.csv")
    if status not in ("candidate", "no_valid_structure"):
        raise ValueError(f"{sid}的预测状态不受支持：{status}")
    pools = {}
    if graphs := first(row, "top_graphs", "首位图集合JSON"):
        pools["ranked_candidates"] = json.loads(graphs)
        for key, title in (("tied_top_candidate_ids", "最高分并列候选ID"),
                           ("evidence_top_candidate_ids", "全部最高证据分候选ID")):
            if value := first(row, key, title):
                pools[key] = json.loads(value)
    return dict(spectrum_id=sid, run_id=first(row, "run_id", "运行ID"), **pools,
        recorded_at=first(row, "recorded_at", "记录时间UTC"), prediction_status=status,
        primary_candidate=dict(canonical_smiles=first(row, "canonical_smiles", "完整SMILES", "smiles"),
            mother_core=normalize_core(first(row, "mother_core", "骨架类别", "骨架中文名")),
            display_label=first(row, "display_label", "主候选名称")) if status == "candidate" else None,
        exit_reason=first(row, "exit_reason", "结束原因"))


def _time_key(row):
    try:
        stamp = datetime.fromisoformat(row.get("recorded_at", "").replace("Z", "+00:00")).timestamp()
    except (ValueError, TypeError):
        stamp = float("-inf")
    return stamp, row["source_order"]


def load_predictions(path, repeats="all"):
    path = Path(path)
    sources, records, ignored = [], [], 0
    if path.is_dir():
        paths = sorted(path.rglob("prediction_record.json"))
        if not paths:
            raise ValueError(f"目录中没有prediction_record.json：{path}；也可直接指定predictions.csv")
    elif path.is_file():
        paths = [path]
    else:
        raise ValueError(f"预测文件或结果目录不存在：{path}")
    for source in paths:
        if source.suffix.lower() == ".csv":
            raw, encoding = read_csv(source)
            current = [_csv_prediction(row) for row in raw]
        else:
            raw = json.loads(source.read_text(encoding="utf-8-sig"))
            if not isinstance(raw, dict) or "primary_candidate" not in raw:
                raise ValueError(f"需要v0.16 prediction_record.json，不是原始会话日志：{source}")
            current, encoding = [raw], "utf-8-sig"
        sources.append(_file_source(source, encoding))
        for record in current:
            if record.get("run_status", "finished") != "finished":
                ignored += 1
                continue
            if not record.get("spectrum_id"):
                raise ValueError(f"预测记录缺少spectrum_id：{source}")
            records.append(dict(record, source=str(source.resolve()), source_order=len(records)))
    # Re-export/replay of the same run never contributes a second observation.
    unique = {}
    for row in records:
        key = row.get("run_id") or (row["source"], row["source_order"])
        if key not in unique or _time_key(row) >= _time_key(unique[key]):
            unique[key] = row
    selected = list(unique.values())
    if repeats == "latest":
        latest = {}
        for row in selected:
            sid = row["spectrum_id"]
            if sid not in latest or _time_key(row) >= _time_key(latest[sid]):
                latest[sid] = row
        selected = list(latest.values())
    return sorted(selected, key=lambda r: r["source_order"]), sources, dict(
        completed_records_found=len(records), skipped_unfinished=ignored,
        duplicate_run_records_removed=len(records) - len(unique),
        repeated_sample_records_removed=len(unique) - len(selected), repeats=repeats)


def _count_text(counts):
    return "; ".join(f"{n}×{COUNT_NAMES.get(k, k)}" for k, n in counts.items() if n) or "无所列基团"


def evaluate_one(prediction, label, stereo, *, mces=False, mces_timeout=15):
    truth = molecule(label["smiles"])
    if truth is None:
        raise ValueError(f"{label['spectrum_id']}的真实SMILES缺失或非法，不能计算四项指标（标签第{label['row_number']}行）")
    if not label["mother_core"]:
        raise ValueError(f"{label['spectrum_id']}的真实骨架类别缺失（mother_core列）")
    true_counts = group_counts(truth)[0]
    true_positions = structure_positions(truth, label["mother_core"])
    primary = prediction.get("primary_candidate") or {}
    smiles = primary.get("canonical_smiles") or primary.get("smiles") or ""
    pred = molecule(smiles) if prediction.get("prediction_status") == "candidate" else None
    pred_core = normalize_core(primary.get("mother_core", ""))
    flags = {name: False for name in METRICS}
    reasons = []
    pred_counts, pred_positions = None, None
    if pred is None:
        reasons.append("无有效首选结构" if not smiles else "首选SMILES非法或运行没有有效候选")
    else:
        pred_counts = group_counts(pred)[0]
        pred_positions = structure_positions(pred, pred_core)
        flags["smiles"] = canonical(pred, stereo) == canonical(truth, stereo)
        flags["mother_core"] = pred_core == label["mother_core"] if pred_core else None
        flags["substituent_count"] = pred_counts == true_counts
        if not flags["mother_core"]:
            flags["substituent_position"] = False if pred_core else None
        elif true_positions["status"] != "mapped_from_smiles" or pred_positions["status"] != "mapped_from_smiles":
            # Canonical atom indices across two different molecules are not positions.
            flags["substituent_position"] = None
        else:
            flags["substituent_position"] = pred_positions["named_positions"] == true_positions["named_positions"]
    for name, value in flags.items():
        if value is False:
            reasons.append(METRICS[name] + "未命中")
        elif value is None:
            reasons.append(METRICS[name] + "缺少可自动比较的类别或位点映射")
    row = dict(spectrum_id=prediction["spectrum_id"], run_id=prediction.get("run_id", ""),
        prediction_status=prediction.get("prediction_status"), recorded_at=prediction.get("recorded_at", ""),
        primary_name=primary.get("display_label", ""), true_smiles=canonical(truth, stereo),
        predicted_smiles=canonical(pred, stereo) if pred is not None else "",
        true_core=label["mother_core"], predicted_core=pred_core,
        true_counts=true_counts, predicted_counts=pred_counts,
        true_count_text=_count_text(true_counts), predicted_count_text=_count_text(pred_counts) if pred_counts is not None else "",
        true_positions=true_positions, predicted_positions=pred_positions,
        true_count_annotation=label["count_annotation"], true_position_annotation=label["position_annotation"],
        correct=flags, reasons=reasons, exit_reason=prediction.get("exit_reason", ""),
        prediction_source=prediction["source"], label_row=label["row_number"])
    if mces:
        from .mces import calculate_mces
        row["mces"] = calculate_mces(pred, truth, timeout=mces_timeout)
    return row


def evaluate_ties(predictions, labels, stereo="ignore", *, evidence_pool=False):
    """Observed top-set sizes and uniform-choice expectation, including abstentions.

    Use the exported IDs, not a prefix of the ranked list. Never change the Top-1
    decision. Old single-graph CSVs cannot establish uniqueness or a tie hit rate.
    """
    total = len(predictions)
    missing = outputs = ties = size = cross = intra = unique_correct = unique_wrong = 0
    expected = 0.
    for prediction in predictions:
        if prediction["prediction_status"] == "no_valid_structure":
            continue
        outputs += 1
        ids = prediction.get("tied_top_candidate_ids")
        if evidence_pool:
            ids = prediction.get("evidence_top_candidate_ids", ids)
        candidates = prediction.get("ranked_candidates") or ()
        if not ids or not candidates:
            missing += 1
            continue
        by_id = {c["candidate_id"]: c for c in candidates}
        if (len(by_id) != len(candidates) or len(set(ids)) != len(ids) or not set(ids) <= by_id.keys()):
            raise ValueError("首位集合编号重复或无法回查候选图")
        sid = prediction["spectrum_id"]
        truth = canonical(molecule(labels[sid]["smiles"]), stereo)
        hits, graphs = 0, []
        for cid in ids:
            item = by_id[cid]
            graph = molecule(item.get("canonical_smiles") or item.get("smiles"))
            if not graph or not item.get("mother_core"):
                raise ValueError(f"{sid}首位集合缺少有效结构或母核")
            hits += canonical(graph, stereo) == truth
            core = normalize_core(item["mother_core"])
            graphs.append(dict(mother_core=core, substituent_counts=group_counts(graph)[0],
                               structure_positions=structure_positions(graph, core)))
        n = len(ids)
        size += n
        expected += hits / n
        if n == 1:
            unique_correct += hits
            unique_wrong += 1 - hits
        else:
            ties += 1
            kinds = tie_diagnostics(graphs)["pair_counts"]
            cross += "cross_scaffold" in kinds
            intra += not any(k in kinds for k in ("cross_scaffold", "cross_count", "unmapped"))
    def rate(value, denominator=total):
        return value / denominator if denominator and not missing else None
    return dict(status="incomplete" if missing else "complete", total=total, outputs=outputs,
                missing_top_sets=missing, tie_cases=ties, tie_case_rate=rate(ties),
                tie_case_rate_given_output=rate(ties, outputs), mean_top_tie_size=rate(size),
                cross_scaffold_tie_rate=rate(cross), intra_scaffold_isomer_tie_rate=rate(intra),
                unique_top1_correct_rate=rate(unique_correct), unique_top1_wrong_rate=rate(unique_wrong),
                expected_random_tie_hit_rate=rate(expected))


def evaluate(predictions_path, labels_path, *, repeats="all", stereo="ignore", mces=False, mces_timeout=15):
    predictions, sources, selection = load_predictions(predictions_path, repeats)
    if not predictions:
        raise ValueError("没有已完成的预测记录，未计算准确率")
    labels, label_source = load_labels(labels_path)
    unmatched = sorted({r["spectrum_id"] for r in predictions} - labels.keys())
    if unmatched:
        raise ValueError("以下样品ID未找到真实标签，未生成准确率；请补全标签或修正>compound：" + ", ".join(unmatched))
    rows = [evaluate_one(p, labels[p["spectrum_id"]], stereo, mces=mces, mces_timeout=mces_timeout) for p in predictions]
    metrics = {}
    for key, title in METRICS.items():
        correct = sum(r["correct"][key] is True for r in rows)
        incorrect = sum(r["correct"][key] is False for r in rows)
        unknown = len(rows) - correct - incorrect
        metrics[key] = dict(title=title, correct=correct, incorrect=incorrect, unassessable=unknown,
            total=len(rows), accuracy_pct=round(correct / len(rows) * 100, 4) if not unknown else None,
            status="complete" if not unknown else "partial")
    summary = dict(evaluation_version=VERSION, generated_at=datetime.now(timezone.utc).isoformat(),
        total=len(rows), unique_samples=len({r["spectrum_id"] for r in rows}),
        abstentions=sum(r["prediction_status"] == "no_valid_structure" for r in rows),
        discrimination=evaluate_ties(predictions, labels, stereo),
        evidence_discrimination=evaluate_ties(predictions, labels, stereo, evidence_pool=True),
        metrics=metrics, selection=selection, prediction_sources=sources, labels_source=label_source,
        protocol=dict(candidate="Top-1，绝不从其余候选挑正确答案", stereo=stereo,
            smiles="RDKit规范结构相等；去除原子映射编号；不去盐、不做互变异构体或电荷归一化",
            mother_core="首选谱系类别与标签mother_core比较，使用固定中英文别名映射",
            substituent_count="双方SMILES同口径计数游离OH、OMe、C-Me、羧酸OH；不使用附加修饰数量",
            substituent_position="相同骨架类别下比较双方SMILES中按基团区分的标准位置；未知映射不记成正确或错误",
            denominator="所有选中已完成运行；弃权/无有效结构四项均记错；标签缺失直接报错，不静默删除",
            discrimination="登记集合和全部最高证据分集合分别统计。均匀随机为各谱集合命中数/集合大小的均值，"
                "弃答大小和命中均为0；只有given_output按有效输出数作分母。缺失集合时不推断独占。",
            unsupported="存在不可自动比较项时该项准确率为空，保留全部分母及待判条数",
            historical_comparison="本次明确的Top-1口径；未复现PPT原始评测脚本，不宣称与其完全同条件"))
    if mces:
        from .mces import summarize_mces
        summary["mces"] = summarize_mces(rows)
        summary["protocol"]["mces"] = "RDKit RASCAL不按键级加权的重原子MCES边距离；独立于完整结构立体开关"
    return summary, rows


DETAIL_COLUMNS = {
    "样品ID": "spectrum_id", "运行ID": "run_id", "预测状态": "prediction_status", "主候选": "primary_name",
    "真实骨架": "true_core", "预测骨架": "predicted_core", "真实取代基数量": "true_count_text",
    "预测取代基数量": "predicted_count_text", "真实取代基数量JSON": "true_counts", "预测取代基数量JSON": "predicted_counts",
    "真实SMILES": "true_smiles", "预测SMILES": "predicted_smiles", "真实位置JSON": "true_positions",
    "预测位置JSON": "predicted_positions", "原标签数量描述": "true_count_annotation", "原标签位置描述": "true_position_annotation",
    "原因": "reasons", "结束原因": "exit_reason", "预测来源": "prediction_source", "标签行号": "label_row",
}


def write_outputs(output_dir, summary, rows):
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "metrics_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    with (directory / "sample_metrics.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        mces_columns = ["MCES距离", "MCES状态", "MCES距离上界", "最大公共边数", "预测边数", "真实边数", "MCES详情JSON"] if "mces" in summary else []
        writer = csv.DictWriter(handle, fieldnames=list(DETAIL_COLUMNS) + [name + "正确" for name in METRICS.values()] + mces_columns)
        writer.writeheader()
        for row in rows:
            item = {}
            for title, key in DETAIL_COLUMNS.items():
                value = row[key]
                item[title] = json.dumps(value, ensure_ascii=False, sort_keys=True) if isinstance(value, (dict, list)) else value
            item.update({name + "正确": "未计算" if row["correct"][key] is None else "是" if row["correct"][key] else "否"
                for key, name in METRICS.items()})
            if "mces" in row:
                result = row["mces"]
                item.update({"MCES距离": result["distance"], "MCES状态": result["status"],
                    "MCES距离上界": result["distance_upper_bound"], "最大公共边数": result["common_edges"],
                    "预测边数": result["predicted_edges"], "真实边数": result["reference_edges"],
                    "MCES详情JSON": json.dumps(result, ensure_ascii=False, sort_keys=True)})
            writer.writerow(item)
    lines = ["# 首选预测四项指标", "", f"统计 {summary['total']} 次已完成运行，涉及 {summary['unique_samples']} 个样品。",
        "生成时间（UTC）：" + summary["generated_at"],
        "", "|指标|正确/总数|准确率|待判条数|", "|---|---|---|---|"]
    for metric in summary["metrics"].values():
        rate = f"{metric['accuracy_pct']:g}%" if metric["accuracy_pct"] is not None else "未完整计算"
        lines.append(f"|{metric['title']}|{metric['correct']}/{metric['total']}|{rate}|{metric['unassessable']}|")
    lines += ["", "完整SMILES的立体化学口径：" + ("忽略立体，仅比较连接结构。" if summary["protocol"]["stereo"] == "ignore" else "严格比较立体信息。"),
        "取代基数量、位置由双方SMILES按同一规则提取，原标签文本另存以便复核。",
        "失败/弃权保留在分母；没有运行的标签样品不计入。相同运行ID去重；重复样品策略：" + summary["selection"]["repeats"] + "。",
        "标准位置映射未覆盖的记录标为未计算，不冒充错误或套用原子编号比较。",
        "本次为明确约定的Top-1口径，尚未核对PPT原始脚本的全部细节。", "", "## 逐样品结果", "",
        "|样品|数量|骨架|完整结构|位置|", "|---|---|---|---|---|"]
    for row in rows:
        cells = ["未计算" if row["correct"][key] is None else "对" if row["correct"][key] else "错" for key in METRICS]
        lines.append("|" + "|".join([row["spectrum_id"], *cells]) + "|")
    if "discrimination" in summary:
        lines += ["", "## 首位集合区分度", "", summary["protocol"]["discrimination"], "",
                  "|集合|并列率|平均大小|跨母核并列率|同母核同计数异构并列率|均匀随机命中|独占正确|独占错误|",
                  "|---|---|---|---|---|---|---|---|"]
        for name, key in (("登记", "discrimination"), ("全部同分", "evidence_discrimination")):
            values = summary[key]
            cells = [name]
            for field in ("tie_case_rate", "mean_top_tie_size", "cross_scaffold_tie_rate",
                          "intra_scaffold_isomer_tie_rate", "expected_random_tie_hit_rate",
                          "unique_top1_correct_rate", "unique_top1_wrong_rate"):
                value = values[field]
                cells.append("未计算" if value is None else f"{value:.2%}" if field.endswith("_rate") else f"{value:.2f}")
            lines.append("|" + "|".join(cells) + "|")
    if "mces" in summary:
        m = summary["mces"]
        lines += ["", "## Top-1 MCES边距离", "", m["definition"], "", m["scope"],
            "", "|分档|条数/全部运行|占比|", "|---|---|---|"]
        for key, title in [("le_4", "≤4"), ("gt_4_le_8", "4<距离≤8"), ("gt_8", ">8")]:
            value = m["bins"][key]
            pct = f"{value['pct']:g}%" if value["pct"] is not None else "有待判，未完整计算"
            lines.append(f"|{title}|{value['count']}/{m['total']}|{pct}|")
        lines += ["", f"精确计算{m['exact_count']}条；无有效预测{m['no_valid_prediction']}条；待判{m['unresolved']}条。",
            "无有效预测不命中但不伪造距离，故三个距离档位占比可能不合计100%。超时匹配只保存距离上界。",
            "", "|样品|MCES距离|状态|预测边数|真实边数|公共边数|", "|---|---|---|---|---|---|"]
        for row in rows:
            result = row["mces"]
            values = [row["spectrum_id"], result["distance"], result["status"], result["predicted_edges"],
                result["reference_edges"], result["common_edges"]]
            lines.append("|" + "|".join("未计算" if v is None else str(v) for v in values) + "|")
    (directory / "metrics_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return directory
