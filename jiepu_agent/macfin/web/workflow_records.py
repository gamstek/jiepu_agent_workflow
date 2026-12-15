"""Read-only import/export and stage review of saved workflow records."""
from copy import deepcopy
from datetime import datetime, timezone

from .workflow_visualization import ORDER, execution_presentation, graph_presentation
from macfin.orchestration.spectrum.peak_coverage import peak_coverage

STAGES = set(ORDER[1:-1])
RESULTS = dict(zip(ORDER[1:-1], ("facts_result", "formula_assessment", "retrieval_result",
                                "scaffold_assessment", "modification_assessment", "structure_candidates", "validation_report")))


def normalize_record(document):
    if not isinstance(document, dict):
        raise ValueError("请导入运行记录JSON对象，不是独立日志数组")
    if document.get("format") == "jiepu.workflow-record" and document.get("format_version") != 1:
        raise ValueError("不支持此导出记录版本")
    bundle = document.get("workflow") if "workflow" in document else document
    if not isinstance(bundle, dict) or not isinstance(bundle.get("state"), dict):
        raise ValueError("记录缺少workflow.state或state，请选择workflow.json、会话JSON或导出的运行记录")
    state = bundle["state"]
    if not isinstance(state.get("run_id"), str) or not state["run_id"].strip():
        raise ValueError("记录缺少run_id")
    if not isinstance(state.get("stages"), list) or not state["stages"]:
        raise ValueError("记录缺少阶段状态")
    seen = set()
    for row in state["stages"]:
        if not isinstance(row, dict) or row.get("stage_id") not in STAGES or row["stage_id"] in seen:
            raise ValueError("阶段重复或不属于当前S1–S6/R流程")
        seen.add(row["stage_id"])
        if row.get("status") not in ("not_run", "running", "completed", "partial", "failed", "interrupted"):
            raise ValueError("阶段状态格式无效")
    for name, limit in (("events", 5000), ("attempt_history", 500)):
        rows = state.get(name, [])
        if not isinstance(rows, list) or len(rows) > limit:
            raise ValueError(f"{name}格式无效或超出查看器容量")
        for row in rows:
            if not isinstance(row, dict) or row.get("stage_id") not in STAGES:
                raise ValueError(f"{name}包含无效阶段")
            if name == "events" and not isinstance(row.get("kind"), str):
                raise ValueError("事件缺少kind")
    for name in ("tool_calls", "model_calls"):
        if name in bundle and (not isinstance(bundle[name], list) or len(bundle[name]) > 10000
                               or any(not isinstance(r, dict) for r in bundle[name])):
            raise ValueError(f"{name}格式无效或超出查看器容量")
        for row in bundle.get(name, []):
            if name == "model_calls" and "request" in row:
                request = row["request"]
                if not isinstance(request, dict) or not isinstance(request.get("messages", []), list) or any(not isinstance(m, dict) for m in request.get("messages", [])):
                    raise ValueError("模型请求上下文格式无效")
            attempt = row.get("attempt_id") or (str(row.get("invocation")).rsplit(":", 1)[0] if row.get("invocation") else None)
            if attempt and not str(attempt).startswith(state["run_id"] + ":"):
                raise ValueError("调用日志属于其他运行，不能混合导入")
    # Do not require current chemistry schemas: historical versions remain inspectable.
    return bundle


def export_record(bundle, *, running=False):
    normalized = normalize_record(bundle)
    return dict(format="jiepu.workflow-record", format_version=1,
                exported_at=datetime.now(timezone.utc).isoformat(), snapshot_running=running,
                topology=graph_presentation(), topology_basis="export_server_compiled_graph",
                workflow=deepcopy(normalized))


def record_review(document):
    bundle = normalize_record(document)
    state = bundle["state"]
    graph = deepcopy(bundle.get("graph") or {})
    graph.setdefault("finished", state.get("run_status") == "finished")
    # An imported record is a snapshot, never a running or resumable session.
    shown = dict(bundle, graph=graph)
    visualization = execution_presentation(shown, running=False)
    topology = document.get("topology") if document.get("format") == "jiepu.workflow-record" else None
    if topology is not None:
        if not isinstance(topology, dict) or not isinstance(topology.get("nodes"), list) or not isinstance(topology.get("edges"), list):
            raise ValueError("导出记录的流程拓扑格式无效")
        if any(not isinstance(n, dict) or n.get("id") not in ORDER for n in topology["nodes"]):
            raise ValueError("该记录拓扑含当前布局不支持的节点")
        if any(not isinstance(e, dict) or e.get("source") not in ORDER or e.get("target") not in ORDER for e in topology["edges"]):
            raise ValueError("该记录拓扑含无效连接")
    else:
        topology = deepcopy(graph_presentation())
    # Never hide a recorded historical edge just because today's topology differs.
    edges = {(e["source"], e["target"]) for e in topology["edges"]}
    topology = deepcopy(topology)
    for edge in visualization["traversed_edges"]:
        if (edge["source"], edge["target"]) not in edges:
            source, target = edge["source"], edge["target"]
            kind = "retry" if source == target else "backtrack" if (source, target) == ("S4", "S3") else "early_exit" if target == "S6" else "main"
            topology["edges"].append(dict(edge, kind=kind, conditional=True))
            edges.add((source, target))
    reviews = {stage: dict(attempts=[], current_result=state.get(field)) for stage, field in RESULTS.items()}
    peak_limits=[dict(candidate_id=m["candidate_id"],coverage=peak_coverage(m.get("peak_audit")))
        for m in (state.get("modification_assessment") or {}).get("candidates",[]) if m.get("peak_audit")]
    for stage in ("S4","S5","S6"):
        reviews[stage]["peak_explanation_limits"]=peak_limits
    card=(state.get("facts_result") or {}).get("fact_card") or {}
    if card.get("precursor_hypotheses"):
        for review in reviews.values():
            review["precursor_interpretation"]=dict(raw_mass=(card.get("spectrum") or {}).get("precursor_mz"),
                mass_field=(card.get("spectrum") or {}).get("mass_field","precursor_mz"),
                hypotheses=card["precursor_hypotheses"],
                active_formula_ids=(state.get("formula_assessment") or {}).get("active_formula_ids",[]),
                formulas=card.get("formula_candidates",[]))
    by_attempt = {}
    for attempt in state.get("attempt_history", []):
        aid = attempt.get("attempt_id")
        if not aid or aid in by_attempt:
            raise ValueError("尝试记录缺少唯一attempt_id")
        item = dict(attempt, tools=[], models=[], events=[])
        reviews[attempt["stage_id"]]["attempts"].append(item)
        by_attempt[aid] = item
    active_attempt = None
    for event in state.get("events", []):
        if event.get("kind") == "stage_started":
            active_attempt = event.get("attempt_id")
        aid = event.get("attempt_id") or (active_attempt if event.get("kind") in ("route", "finished", "report_fallback", "interrupted") else None)
        # Include an interrupted in-flight attempt even before its finish is saved.
        if aid and aid not in by_attempt:
            item = dict(stage_id=event["stage_id"], attempt_id=aid, attempt_number=None,
                        outcome="未完成或记录不全", result=None, errors=[], tools=[], models=[], events=[])
            reviews[event["stage_id"]]["attempts"].append(item)
            by_attempt[aid] = item
        if aid in by_attempt:
            by_attempt[aid]["events"].append(event)
    unassigned = dict(tools=[], models=[])
    for name, category in (("tool_calls", "tools"), ("model_calls", "models")):
        for call in bundle.get(name, []):
            aid = call.get("attempt_id") or (str(call["invocation"]).rsplit(":", 1)[0] if call.get("invocation") else None)
            stage = call.get("stage")
            if stage not in STAGES and aid:
                parts = str(aid).rsplit(":", 2)
                stage = parts[-2] if len(parts) == 3 else None
            if aid in by_attempt:
                if stage in STAGES and by_attempt[aid]["stage_id"] != stage:
                    raise ValueError("调用的阶段与attempt_id不一致")
                by_attempt[aid][category].append(call)
            elif stage in reviews:
                entry = next((a for a in reviews[stage]["attempts"] if a["attempt_id"] == "unassigned"), None)
                if entry is None:
                    entry = dict(stage_id=stage, attempt_id="unassigned", attempt_number=None,
                                 outcome="无法归属具体尝试", result=None, tools=[], models=[], events=[], errors=[])
                    reviews[stage]["attempts"].append(entry)
                entry[category].append(call)
            else:
                unassigned[category].append(call)
    return dict(session_id=None, chat_running=False, graph=graph, visualization=visualization,
                topology=topology, reviews=reviews, unassigned=unassigned,
                record_info=dict(run_id=state["run_id"], code_version=state.get("code_version", "未记录"),
                    model_profile=state.get("model_profile", "未记录"),
                    topology_note="布局为当前六阶段参考图，实际路径来自记录。" if "topology" not in document else "布局来自导出服务器参考图，实际路径来自记录。",
                    note=("该记录导出时运行尚未结束。" if document.get("snapshot_running") else "") +
                         "只读运行快照。展示实际保存的模型分析说明，不补写未记录的推理。"))
