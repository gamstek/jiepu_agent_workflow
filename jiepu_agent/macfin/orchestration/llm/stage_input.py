"""Remove duplicated S3/S4 model data without altering the shared fact card."""
import json

from . import is_stage_protocol
from .model_paths import model_view


def _size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str))


def project_stage_input(payload):
    """Keep all original peaks; computed and active-fragment scopes stay explicit."""
    # Both counts are sent to the model. Count only the directory-independent view.
    payload = model_view(payload)
    before = _size(payload)
    card = dict(payload["fact_card"])
    card["view_kind"] = "stage_input_projection"
    card["view_version"] = "stage-input-1"
    view = dict(payload)
    protocols = [r for r in view.get("rules", ()) if is_stage_protocol(r["source"])]
    view["rules"] = [r for r in view.get("rules", ()) if r not in protocols]
    view["stage_protocols_in_system"] = [dict(evidence_id=r["evidence_id"], source=r["source"])
                                         for r in protocols]
    computed = [row["peak_id"] for row in payload.get("peaks", ())]
    view["peaks"] = card["peaks"]
    view["computed_peak_ids"] = computed
    card.pop("peaks")
    card["peaks_ref"] = "peaks"
    fragments = card.pop("fragment_candidates", {})
    card["fragment_candidates_ref"] = "fragment_formula_candidates"
    card["fragment_candidates_scope"] = dict(
        all_candidate_count=len(fragments.get("rows", ())),
        sent_active_candidate_count=len(view.get("fragment_formula_candidates", ())),
        note="顶层碎片表仅限S2活动分子式；其他分子式的数量/计算状态见fragment_summary，未发送不表示无匹配")
    if "precursor_losses" in view:
        # The compact card already has hypothesis bindings absent in older
        # top-level views. Preserve those bindings before removing its duplicate.
        source = card.get("precursor_losses", {})
        columns = source.get("columns", ())
        records = [dict(zip(columns, row)) for row in source.get("rows", ())]
        hypotheses = {r["observation_id"]: r.get("precursor_hypothesis_id") for r in records}
        view["precursor_losses"] = [dict(row, precursor_hypothesis_id=hypotheses.get(row["observation_id"]))
                                    for row in view["precursor_losses"]]
        card.pop("precursor_losses", None)
        card["precursor_losses_ref"] = "precursor_losses"
    for name in ("formula_search", "formula_searches"):
        source = card.get(name)
        if not source:
            continue
        def search_view(row):
            return dict({key: value for key, value in row.items() if key != "omitted"},
                        omitted_count=len(row.get("omitted", ())),
                        omitted_details_ref="fact_card_evidence.json#/"+name)
        card[name] = [search_view(row) for row in source] if isinstance(source, list) else search_view(source)
    for name, target in (("observed_isotopes", "observed_isotopes"),
                         ("predicted_isotopes", "predicted_isotopes")):
        if target in view:
            card.pop(name, None)
            card[name+"_ref"] = target
    evidence = card.get("evidence", ())
    if evidence:
        columns = list(evidence[0])
        card["evidence"] = dict(columns=columns, rows=[[r.get(k) for k in columns] for r in evidence])
    view["fact_card"] = card
    feedback = view.get("previous_attempt")
    if feedback and feedback.get("previous_candidates"):
        shared = {r["candidate_id"]: (name, index, r) for name in ("modifications", "scaffolds")
                  for index, r in enumerate(view.get(name, ()))}
        rows = []
        for previous in feedback["previous_candidates"]:
            current = shared.get(previous["candidate_id"])
            if current:
                name, index, row = current
                common = set(previous) & set(row)
                # Only exact shared data can be replaced by a reference. A newer
                # failed variant with the same ID must retain its own feedback.
                if all(previous[key] == row[key] for key in common):
                    rows.append(dict({key: value for key, value in previous.items() if key not in common},
                        candidate_id=previous["candidate_id"], shared_fields_ref=name+"["+str(index)+"]"))
                    continue
            rows.append(previous)
        view["previous_attempt"] = dict(feedback, previous_candidates=rows,
            shared_candidate_policy="重复字段读取shared_fields_ref，残留字段仅属本次反馈；同ID但内容不同的失败变体不合并。修复目标仍见repair_task")
    view["stage_input_view"] = dict(version="stage-input-1", before_characters=before,
        after_characters=_size(view), full_evidence_ref="fact_card_evidence.json",
        scope="全部原始峰保留；computed_peak_ids才表示本阶段已计算峰。事实卡重复表使用顶层引用，完整State不变，模型不能自行读取省略文件")
    return view
