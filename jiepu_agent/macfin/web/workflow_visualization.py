"""Read-only presentation of the compiled graph and its live execution snapshot."""
from functools import lru_cache
import json

from macfin.orchestration.core.workflow import Workflow
from macfin.orchestration.reporting.candidate_display import CORE_NAMES, MOD_NAMES


STAGES = {
    "__start__": ("谱图输入", "输入母离子、离子化方式和 MS/MS 峰表。", "输入"),
    "S1": ("事实卡计算", "程序计算分子式候选、碎片组成、元素差量与基础峰关系，形成共享事实卡。", "程序计算"),
    "S2": ("分子式筛选", "模型结合共享事实卡判断分子式；保留程序检查通过的候选。", "模型＋校验"),
    "R": ("谱库检索", "检索谱库并登记来源；未命中不作为化学排除依据。", "工具检索"),
    "S3": ("母核分析", "结合碎片关系、规则和谱库证据提出母核，核对适用范围与母核定义。", "模型＋校验"),
    "S4": ("取代基分析", "逐候选分析修饰与峰归属，检查组成一致性和强峰覆盖。", "模型＋校验"),
    "S5": ("结构组装", "生成结构候选，检查 SMILES、分子式、母核和基团一致性。", "模型＋校验"),
    "S6": ("综合报告", "汇总已核验候选、证据和不确定性；证据不足时保留阶段发现并弃权。", "综合输出"),
    "__end__": ("结果交付", "输出结论、预测记录和可追溯的审计文件。", "交付"),
}
ORDER = tuple(STAGES)


def stage_conclusions(state):
    """Short factual summaries from current snapshots, never from old attempts."""
    card = (state.get("facts_result") or {}).get("fact_card") or {}
    formula_map = {f["candidate_id"]: f.get("formula", "") for f in card.get("formula_candidates", [])}
    formula_result = state.get("formula_assessment") or {}
    formula_ids = formula_result.get("active_formula_ids", [])
    formulas = list(dict.fromkeys(formula_map[f] for f in formula_ids if formula_map.get(f)))
    cores = (state.get("scaffold_assessment") or {}).get("candidates", [])
    core_names = list(dict.fromkeys(CORE_NAMES.get(c.get("subtype") or c.get("family_id"),
                                                    c.get("subtype") or c.get("family_id") or "未定母核") for c in cores))
    plans = (state.get("modification_assessment") or {}).get("candidates", [])
    modifications = list(dict.fromkeys("＋".join(f'{m.get("count", 1)}个{MOD_NAMES.get(m.get("name"), m.get("name", "未定修饰"))}'
                                               for m in c.get("modifications", [])) or "修饰未定" for c in plans))
    structures = (state.get("structure_candidates") or {}).get("candidates", [])
    search = (state.get("retrieval_result") or {}).get("search") or {}
    report = state.get("validation_report") or {}
    result = {}
    if card:
        result["S1"] = ["事实卡已生成", f'包含 {len(formula_map)} 个分子式候选']
        if len(card.get("precursor_hypotheses", []))>1:
            result["S1"][1]=f'已计算 {len(card["precursor_hypotheses"])} 种质量解释'
    if formula_result:
        result["S2"] = ([f"保留 {len(formula_ids)} 个分子式候选", "、".join(formulas) or "分子式引用待核对"]
                        if formula_ids else ["未选出可用分子式"])
    if search:
        result["R"] = [{"matched": f'谱库匹配线索：{len(search.get("matches", []))} 条',
                        "no_match": "谱库检索未命中", "unavailable": "谱库数据源不可用",
                        "partial": "谱库检索范围有限", "error": "谱库检索异常"}.get(search.get("status"), "检索结果已记录")]
    if state.get("scaffold_assessment"):
        result["S3"] = ([f"母核候选：{len(cores)} 个", "、".join(core_names)] if cores else ["未选出可继续分析的母核"])
    if state.get("modification_assessment"):
        result["S4"] = ([f"修饰方案：{len(plans)} 个", "；".join(modifications)] if plans else ["未形成可用修饰方案"])
        if any((c.get("peak_audit") or {}).get("unexplained_strong_peak_ids") for c in plans):
            result["S4"].append("仍有未解释强峰，保留为候选风险")
    if state.get("structure_candidates"):
        result["S5"] = [f"已生成 {len(structures)} 个结构候选" if structures else "未生成可用结构候选"]
    if report:
        result["S6"] = ([f'报告保留 {len(report.get("selected_structure_ids", []))} 个结构候选', "候选结构仍待确证"]
                        if report.get("decision") == "candidate_set" else ["已保留阶段发现", "证据不足，暂不交付结构"])
        if report.get("decision")=="candidate_set" and any((c.get("peak_audit") or {}).get("unexplained_strong_peak_ids") for c in plans):
            result["S6"][1]="部分强峰待解释，候选仍未确证"
    # Reset stages after a backtrack must not display superseded downstream conclusions.
    for runtime in state.get("stages", []):
        key = runtime["stage_id"]
        if runtime["status"] == "not_run":
            result[key] = ["尚未执行"]
        elif key not in result:
            result[key] = ["正在分析，尚无阶段结论" if runtime["status"] == "running" else "暂无可用阶段结论"]
    return result


def call_statistics(bundle):
    """Count persisted invocations, never inferred actions from model reasoning.

    ToolRunner owns all current tool calls. Models return JSON with optional
    requested_rule_topics, not tool calls. Skill requests are counted per response;
    automatic injections are distinct skill packages per model request.
    """
    bundle = bundle or {}
    keys = ORDER[1:-1]
    tools_known = isinstance(bundle.get("tool_calls"), list)
    models_known = isinstance(bundle.get("model_calls"), list)
    counts = {key: dict(program_tools=0 if tools_known else None,
                        llm_skill_requests=0 if models_known else None,
                        model_requests=0 if models_known else None,
                        auto_skill_injections=0 if models_known else None,
                        rule_file_injections=0 if models_known else None,
                        tool_errors=0 if tools_known else None, cache_hits=0 if tools_known else None,
                        tool_replays=0 if tools_known else None, model_replays=0 if models_known else None,
                        tool_names={}, skill_names={}, requested_topics={}) for key in keys}
    unassigned_tools = unassigned_models = 0

    def stage_of(record):
        if record.get("stage") in counts:
            return record["stage"]
        # Legacy invocations embed the stage in run_id:stage:attempt:call_index.
        for field, index in (("attempt_id", -2), ("invocation", -3)):
            parts = str(record.get(field) or "").split(":")
            if len(parts) >= abs(index) and parts[index] in counts:
                return parts[index]
        return None

    def parsed(value):
        if isinstance(value, dict):
            return value
        if not isinstance(value, str):
            return {}
        if value.startswith("```"):
            value = value.split("\n", 1)[-1].rsplit("```", 1)[0]
        try:
            data = json.loads(value)
            return data if isinstance(data, dict) else {}
        except (ValueError, TypeError):
            return {}

    for record in bundle.get("tool_calls") or []:
        key = stage_of(record)
        if key is None:
            unassigned_tools += 1
            continue
        row = counts[key]
        row["program_tools"] += 1
        row["tool_errors"] += int(record.get("status") == "error")
        row["cache_hits"] += int(bool(record.get("cache_hit")))
        row["tool_replays"] += record.get("replay_count", 0)
        name = record.get("tool") or "未命名工具"
        row["tool_names"][name] = row["tool_names"].get(name, 0) + 1
    for record in bundle.get("model_calls") or []:
        if record.get("status")=="input_budget_exceeded":continue
        key = stage_of(record)
        if key is None:
            unassigned_models += 1
            continue
        row = counts[key]
        row["model_requests"] += 1
        row["model_replays"] += record.get("replay_count", 0)
        messages = (record.get("request") or {}).get("messages", [])
        payload = next((parsed(m.get("content")) for m in messages if m.get("role") == "user"), {})
        manifest = record.get("context_manifest") or payload.get("context_manifest") or {}
        rules = manifest.get("injected_rules")
        if not isinstance(rules, list):
            row["auto_skill_injections"] = row["rule_file_injections"] = None
        else:
            skills = {r.get("skill") for r in rules if isinstance(r, dict) and r.get("skill")}
            if row["auto_skill_injections"] is not None:
                row["auto_skill_injections"] += len(skills)
                row["rule_file_injections"] += len(rules)
            for name in skills:
                row["skill_names"][name] = row["skill_names"].get(name, 0) + 1
        response = parsed(record.get("response"))
        topics = response.get("requested_rule_topics", [])
        topics = set(t for t in topics if isinstance(t, str) and t.strip()) if isinstance(topics, list) else set()
        if topics:
            row["llm_skill_requests"] += 1
            for topic in topics:
                row["requested_topics"][topic] = row["requested_topics"].get(topic, 0) + 1
    return counts, dict(unassigned_tools=unassigned_tools, unassigned_models=unassigned_models,
                        tool_log_available=tools_known, model_log_available=models_known,
                        scope="累计本次运行所有尝试与回溯。工具记录含缓存命中和失败，恢复复用不重复计入。",
                        skill_note="LLM请求Skill按返回JSON中含非空requested_rule_topics的响应计次，不等于执行成功。Skill自动注入按每次模型请求中的不同Skill包累计，单个包多个规则文件只计一次。")


def event_display(event):
    """Human-facing copy only. Preserve the original structured audit event."""
    stage = event.get("stage_id", "")
    reason = event.get("reason", "")
    kind = event.get("kind")
    if kind == "stage_started":
        return f"{stage} 开始阶段尝试。"
    if kind == "stage_finished":
        result = {"partial": "有限结果", "completed": "结果已返回",
                  "failed": "本次尝试未通过", "invalid_output": "输出未通过检查"}.get(reason, "结果已记录")
        return f"{stage} 本次尝试已结束。结果范围：{result}。后续去向以调度判定为准。"
    if kind == "retry":
        return f"{stage} 调度判定：在剩余预算内重试本阶段。"
    if kind == "backtrack":
        return "S4 调度判定：满足家族反证回溯条件，返回 S3 重选母核。"
    if kind == "route":
        if "恢复此前已通过检查" in reason:
            return f"{stage} 调度判定：保留此前通过检查的候选，继续判定下游准入。"
        if reason.startswith(("S1:", "S2:", "R:", "S3:", "S4:", "S5:")):
            source = reason.split(":", 1)[0]
            return f"{source} 调度判定：当前结果无法继续下游分析，转入 S6 输出已有发现。"
        forward_reasons = ("fact card available", "formula candidates retained; check spectral libraries",
                           "library evidence recorded; absence is not chemical rejection",
                           "scaffolds retained for modification analysis; template gaps remain unverified",
                           "consistent modification candidates retained", "program-valid structures ready for verification")
        if reason in forward_reasons:
            return f"{stage} 调度判定：满足继续分析条件，保留可用结果并进入下一节点。"
        return f"{stage} 已记录调度判定，具体去向请查看流程图或原始记录。"
    if kind == "finished":
        return "流程执行已结束，候选集或弃权结论请查看最终报告。"
    if kind == "report_fallback":
        return "S6 综合分析不可用，保留程序已核验的结果并输出兜底报告。"
    if kind == "interrupted":
        return "流程已中断，已完成的节点结果保留，可从检查点继续。"
    return None


def display_payload(payload):
    event = payload.get("workflow_event")
    content = event_display(event) if isinstance(event, dict) else None
    if content:
        return dict(payload, raw_content=payload.get("raw_content", payload.get("content", "")), content=content)
    return payload


def stage_presentation(state, graph, running):
    """Separate ended execution, result scope and recorded routing decisions.

    Use saved events rather than rerunning chemical gates against historical results.
    Older logs without a route remain unknown, even when their result is completed.
    """
    events = state.get("events", [])
    routes = {}
    active = None
    for index, event in enumerate(events):
        kind = event["kind"]
        if kind == "stage_started":
            active = event["stage_id"]
            routes.pop(active, None)
        if kind not in ("route", "retry", "backtrack", "finished") or not active:
            continue
        following = next((e["stage_id"] for e in events[index + 1:]
                          if e["kind"] == "stage_started"), None)
        target = (active if kind == "retry" else "S3" if kind == "backtrack"
                  else "__end__" if kind == "finished" else following)
        if target is None and state.get("current_stage") != active:
            target = state.get("current_stage")
        if target is None:
            target = next((n for n in graph.get("next_nodes", []) if n != active), None)
        main_next = dict(zip(ORDER, ORDER[1:])).get(active)
        disposition = ("retry" if kind == "retry" else "backtrack" if kind == "backtrack"
                       else "finished" if target == "__end__" else "unknown" if not target
                       else "report_exit" if target == "S6" and main_next != "S6"
                       else "continue")
        routes[active] = dict(disposition=disposition, next_node=target,
                              route_reason=event.get("reason", ""))
    labels = dict(continue_="满足继续条件", retry="等待重试", backtrack="回溯重选母核",
                  report_exit="转入报告收束", finished="报告已结束", unknown="等待调度记录")
    result = []
    for runtime in state.get("stages", []):
        key, status = runtime["stage_id"], runtime["status"]
        execution = ("ended" if status in ("completed", "partial", "failed") else status)
        if status == "running" and not running:
            execution = "interrupted"
        route = routes.get(key, {}) if status != "not_run" else {}
        disposition = route.get("disposition", "unknown")
        label = labels["continue_" if disposition == "continue" else disposition]
        # S6 can finish with a valid candidate set or an abstention/fallback report.
        if key == "S6" and disposition == "finished":
            decision = (state.get("validation_report") or {}).get("decision")
            label = "候选集报告已输出" if decision == "candidate_set" else "部分发现 / 弃权报告已输出"
        result.append(dict(runtime, execution_status=execution, result_status=status,
                           result_label={"partial": "有限结果", "completed": "结果已返回",
                                         "failed": "本次尝试未通过"}.get(status, "尚无阶段结果"),
                           disposition=disposition, disposition_label=label, **{
                               k: v for k, v in route.items() if k != "disposition"}))
    return result


@lru_cache(maxsize=1)
def graph_presentation():
    """Topology comes from LangGraph itself; labels add presentation context only."""
    engine = Workflow({})
    topology = engine.graph.get_graph().to_json()
    nodes = []
    for node in topology["nodes"]:
        key = node["id"]
        title, description, role = STAGES.get(key, (key, "", "节点"))
        nodes.append(dict(id=key, title=title, description=description, role=role))
    main = set(zip(ORDER, ORDER[1:]))
    edges = []
    for edge in topology["edges"]:
        source, target = edge["source"], edge["target"]
        kind = ("retry" if source == target else "backtrack" if (source, target) == ("S4", "S3")
                else "main" if (source, target) in main else "early_exit")
        edges.append(dict(source=source, target=target, kind=kind,
                          conditional=edge.get("conditional", False)))
    return dict(orchestration="langgraph", nodes=nodes, edges=edges, mermaid=engine.mermaid())


def execution_presentation(bundle, *, running=False, statistics=None):
    """Keep polling small: no spectra, model messages or full candidate results."""
    state = (bundle or {}).get("state") or {}
    graph = (bundle or {}).get("graph") or {}
    events = state.get("events", [])
    starts = [e["stage_id"] for e in events if e["kind"] == "stage_started"]
    traversed = list(zip(starts, starts[1:]))
    if starts:
        traversed.insert(0, ("__start__", starts[0]))
        if graph.get("finished"):
            traversed.append((starts[-1], "__end__"))
    attempts = state.get("attempt_history", [])
    stats, statistics_info = statistics if statistics is not None else call_statistics(bundle)
    stages = stage_presentation(state, graph, running)
    conclusions = stage_conclusions(state)
    for stage in stages:
        stage["calls"] = stats[stage["stage_id"]]
        stage["conclusion"] = conclusions.get(stage["stage_id"], ["暂无阶段结论"])
    return dict(run_id=state.get("run_id"), current_stage=state.get("current_stage"),
                run_status=state.get("run_status", "not_started"),
                stages=stages, call_statistics_info=statistics_info, backtrack_count=state.get("backtrack_count", 0),
                policy=state.get("policy", {}),
                traversed_edges=[dict(source=a, target=b) for a, b in traversed],
                events=[{k: e.get(k) for k in ("sequence", "timestamp", "kind", "stage_id", "reason")}
                        for e in events[-40:]],
                attempts=[{k: a.get(k) for k in ("stage_id", "attempt_number", "outcome", "started_at", "finished_at")}
                          for a in attempts],
                decision=(state.get("validation_report") or {}).get("decision"),
                running=running)
