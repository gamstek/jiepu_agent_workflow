/* Dependency-free SVG viewer. Topology and live state come from the workflow API. */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const svg = $("graph");
  const NS = "http://www.w3.org/2000/svg";
  const sid = new URLSearchParams(location.search).get("sid");
  const positions = {
    __start__: [80, 75, 130, 38], S1: [40, 170, 210, 156], S2: [320, 170, 210, 156],
    R: [600, 170, 210, 156], S3: [880, 170, 210, 156],
    S4: [880, 450, 210, 156], S5: [600, 450, 210, 156], S6: [320, 450, 210, 156],
    __end__: [70, 509, 150, 38],
  };
  const labels = { not_run: "待执行", running: "执行中", ended: "执行已结束", interrupted: "已中断", next: "下一步", retry_pending: "等待重试", skipped: "未执行", overview: "节点说明" };
  const eventNames = { stage_started: "开始执行", stage_finished: "本次尝试结束", retry: "准备重试", route: "阶段流转", backtrack: "家族反证回溯", report_fallback: "报告降级收束", finished: "流程结束", interrupted: "运行中断" };
  const theme = `
    text { font-family: 'Segoe UI','Microsoft YaHei',sans-serif; }
    .edge { fill: none; stroke: #a7b9cc; stroke-width: 1.7; }
    .edge.backtrack { stroke: #b59262; }
    .edge.retry,.edge.early_exit { stroke: #b9c5d4; stroke-dasharray: 5 5; stroke-width: 1.4; }
    .edge.visited { stroke: #4387d0; stroke-width: 2.5; }
    .edge.backtrack.visited { stroke: #ad7d36; }
    .edge-label { font-size: 10px; fill: #97a7ba; }
    .node { cursor: pointer; outline: none; }
    .node-box { fill: #fff; stroke: #d4dfeb; stroke-width: 1.4; }
    .node.selected .node-box,.node:focus .node-box { stroke: #5c92d1; stroke-width: 2; fill: #f7faff; }
    .node.running .node-box { stroke: #397fcf; fill: #eef5ff; stroke-width: 2.2; }
    .node.admitted .node-box { stroke: #91bda9; }
    .node.interrupted .node-box { stroke: #d3a18a; }
    .node.limited .node-box { stroke: #c8b478; }
    .node.skipped .node-box { fill: #f8fafc; stroke-dasharray: 4 3; }
    .node.next .node-box,.node.retry_pending .node-box { stroke: #729fda; stroke-dasharray: 5 3; }
    .node-id { font-size: 13px; font-weight: 650; fill: #4683c8; }
    .node-title { font-size: 18px; font-weight: 600; fill: #2b435d; }
    .node-role { font-size: 10px; fill: #9aabbd; }
    .node-state { font-size: 10px; fill: #7b91a7; }
    .node-disposition { font-size: 9px; fill: #8093a8; }
    .node-conclusion { font-size: 11px; fill: #486b91; }
    .status-dot { fill: #b8c5d4; }.admitted .status-dot { fill: #60a287; }.running .status-dot,.next .status-dot,.ended .status-dot { fill: #4186d6; }.interrupted .status-dot { fill: #c0866a; }.limited .status-dot { fill: #c1a04b; }
    .terminal .node-box { fill: #f0f5fb; stroke: #d5e1ee; }.terminal text { font-size: 12px; fill: #6c87a4; }
    .annotation-title { fill: #8297ae; font-size: 13px; font-weight: 600; }.annotation { fill: #a0aebe; font-size: 11px; }
  `;
  let topology = null;
  let live = null;
  let selected = "S1";
  let polling = false;
  let referenceTopology = null;
  let activeRecord = null;
  let importing = false;
  let viewVersion = 0;
  const records = [];
  let reviewData = null;
  let reviewTab = "result";
  const count = (value) => Number.isFinite(value) ? String(value) : "—";
  function conclusionLines(conclusion) {
    // CJK and Latin glyphs have different widths; keep two lines inside each node.
    const lines = [];
    for (const part of conclusion) {
      let line = "", width = 0;
      for (const character of part) {
        const next = /[\x00-\x7f]/.test(character) ? 0.6 : 1;
        if (width + next > 15) { lines.push(line); line = ""; width = 0; }
        line += character; width += next;
      }
      if (line) lines.push(line);
    }
    return lines.length > 2 ? [lines[0], lines[1].replace(/.$/, "…")] : lines;
  }

  function element(name, attrs = {}, text) {
    const node = document.createElementNS(NS, name);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function textAt(parent, x, y, text, cls, attrs = {}) {
    parent.append(element("text", { x, y, class: cls, ...attrs }, text));
  }
  function nodeStatus(id) {
    if (!live?.visualization?.run_id) return "overview";
    const data = live.visualization;
    const stage = data.stages.find((s) => s.stage_id === id);
    if (data.running && data.current_stage === id && stage?.status === "running") return "running";
    if (!data.running && !live.graph?.finished && live.graph?.next_nodes?.includes(id)) return stage?.disposition === "retry" ? "retry_pending" : "next";
    if (stage?.status === "running" && !data.running) return "interrupted";
    if (stage?.status === "not_run" && live.graph?.finished) return "skipped";
    // Older APIs retain raw result status; never translate partial as unfinished work.
    return stage?.execution_status || (["completed", "partial", "failed"].includes(stage?.status) ? "ended" : stage?.status) || "overview";
  }
  function pathFor(edge) {
    const [x, y, w, h] = positions[edge.source];
    const [tx, ty, tw, th] = positions[edge.target];
    const cx = x + w / 2, tcx = tx + tw / 2;
    if (edge.kind === "retry") {
      const offset = y < 300 ? -1 : 1;
      const baseline = offset < 0 ? y : y + h;
      return `M ${cx - 40} ${baseline} C ${cx - 80} ${baseline + 60 * offset}, ${cx + 80} ${baseline + 60 * offset}, ${cx + 40} ${baseline}`;
    }
    if (edge.kind === "backtrack") return `M ${x + w} ${y + h / 2} C 1130 ${y + h / 2}, 1130 ${ty + th / 2}, ${tx + tw} ${ty + th / 2}`;
    if (edge.kind === "early_exit") {
      // Every line here corresponds to an individual compiled conditional edge.
      if (y > 300) return `M ${cx} ${y + h} V 678 Q ${cx} 690, ${cx - 12} 690 H ${tcx + 12} Q ${tcx} 690, ${tcx} 678 V ${ty + th}`;
      if (cx === tcx) return `M ${cx} ${y + h} V ${ty}`;
      const bus = 348 + ["S1", "S2", "R", "S3"].indexOf(edge.source) * 14;
      return `M ${cx} ${y + h} V ${bus - 12} Q ${cx} ${bus}, ${cx + (tcx > cx ? 12 : -12)} ${bus} H ${tcx + (tcx > cx ? -12 : 12)} Q ${tcx} ${bus}, ${tcx} ${bus + 12} V ${ty}`;
    }
    if (y === ty || Math.abs(y - ty) < 40) {
      return tx > x ? `M ${x + w} ${y + h / 2} H ${tx}` : `M ${x} ${y + h / 2} H ${tx + tw}`;
    }
    return `M ${cx} ${y + h} V ${ty}`;
  }
  function render() {
    if (!topology) return;
    const focused = document.activeElement?.getAttribute("data-node");
    svg.replaceChildren(element("title", { id: "graph-title" }, "六阶段分析与谱库检索的实际 LangGraph 流程"), element("style", {}, theme));
    const defs = element("defs");
    for (const [name, color] of [["normal", "#a7b9cc"], ["visited", "#4387d0"], ["backtrack", "#b59262"]]) {
      const marker = element("marker", { id: `arrow-${name}`, viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 6, markerHeight: 6, orient: "auto-start-reverse" });
      marker.append(element("path", { d: "M 0 1 L 9 5 L 0 9 z", fill: color })); defs.append(marker);
    }
    svg.append(defs);
    const traversed = new Set((live?.visualization?.traversed_edges || []).map((e) => `${e.source}:${e.target}`));
    const expanded = $("branches").checked;
    for (const edge of topology.edges) {
      if (!positions[edge.source] || !positions[edge.target]) continue;
      const visited = traversed.has(`${edge.source}:${edge.target}`);
      if (["retry", "early_exit"].includes(edge.kind) && !expanded && !visited) continue;
      const marker = visited ? "visited" : edge.kind === "backtrack" ? "backtrack" : "normal";
      const line = element("path", { d: pathFor(edge), class: `edge ${edge.kind}${visited ? " visited" : ""}`, "marker-end": `url(#arrow-${marker})` });
      line.append(element("title", {}, `${edge.source} → ${edge.target} · ${edge.kind}`));
      svg.append(line);
      if (edge.kind === "retry") {
        const [x, y, w, h] = positions[edge.source];
        textAt(svg, x + w / 2, y < 300 ? y - 50 : y + h + 58, "预算内重试", "edge-label", { "text-anchor": "middle" });
      }
    }
    textAt(svg, 1118, 388, "有据回溯", "edge-label", { transform: "rotate(-90 1118 388)", "text-anchor": "middle" });
    if (expanded || topology.edges.some((e) => e.kind === "early_exit" && traversed.has(`${e.source}:${e.target}`))) {
      textAt(svg, 65, 428, "虚线分支：重试或证据不足时进入 S6，保留已有发现。", "annotation");
    } else {
      textAt(svg, 65, 365, "证据驱动的条件流转", "annotation-title");
      textAt(svg, 65, 390, "程序固定流程与校验，模型负责阶段分析与综合判断。", "annotation");
      textAt(svg, 65, 415, "证据不足进入报告收束；有效家族反证才触发母核回溯。", "annotation");
    }
    for (const node of topology.nodes) {
      if (!positions[node.id]) continue;
      const [x, y, w, h] = positions[node.id];
      const terminal = node.id.startsWith("__");
      const state = nodeStatus(node.id);
      const stage = live?.visualization?.stages.find((s) => s.stage_id === node.id);
      const disposition = state === "ended" ? stage?.disposition : null;
      const color = disposition === "continue" ? "admitted" : disposition && disposition !== "unknown" ? "limited" : "";
      const group = element("g", { class: `node ${terminal ? "terminal" : ""} ${state} ${color}${selected === node.id ? " selected" : ""}`, tabindex: 0, role: "button", "aria-label": `${node.id} ${node.title} ${labels[state]} ${state === "ended" ? stage?.disposition_label || "" : ""}`, "aria-pressed": selected === node.id, "data-node": node.id });
      group.append(element("rect", { x, y, width: w, height: h, rx: terminal ? 19 : 10, class: "node-box" }));
      if (terminal) textAt(group, x + w / 2, y + 24, node.title, "", { "text-anchor": "middle" });
      else {
        textAt(group, x + 18, y + 26, node.id, "node-id");
        textAt(group, x + w - 17, y + 25, node.role, "node-role", { "text-anchor": "end" });
        textAt(group, x + 18, y + 56, node.title, "node-title");
        group.append(element("circle", { cx: x + 21, cy: y + 76, r: 3, class: "status-dot" }));
        const subtitle = state === "overview" ? "等待关联运行" : `${labels[state]}${stage?.attempts ? ` · 第 ${stage.attempts} 次尝试` : ""}`;
        textAt(group, x + 31, y + 80, subtitle, "node-state");
        if (state === "ended") textAt(group, x + 18, y + 97, stage?.disposition_label || "调度情况未记录", "node-disposition");
        const conclusion = stage?.conclusion || ["关联运行后展示阶段结论"];
        const summary = element("g", { class: "node-summary" });
        summary.append(element("title", {}, conclusion.join("；")));
        conclusionLines(conclusion).forEach((line, index) => textAt(summary, x + 18, y + 119 + index * 18, line, "node-conclusion"));
        group.append(summary);
      }
      const select = () => { selected = node.id; render(); svg.querySelector(`[data-node="${node.id}"]`)?.focus({ preventScroll: true }); };
      group.addEventListener("click", select);
      group.addEventListener("keydown", (event) => { if (["Enter", " "].includes(event.key)) { event.preventDefault(); select(); } });
      svg.append(group);
    }
    if (focused) svg.querySelector(`[data-node="${focused}"]`)?.focus({ preventScroll: true });
    renderDetails();
  }
  function renderDetails() {
    const node = topology.nodes.find((n) => n.id === selected);
    if (!node) return;
    $("stage-code").textContent = node.id.startsWith("__") ? "●" : node.id;
    $("stage-title").textContent = node.title;
    $("stage-role").textContent = node.role;
    $("stage-description").textContent = node.description;
    $("stage-status").textContent = labels[nodeStatus(node.id)];
    const stage = live?.visualization?.stages.find((s) => s.stage_id === selected);
    $("stage-conclusion").textContent = (stage?.conclusion || ["关联运行后展示阶段结论"]).join("；");
    $("inspect-stage").disabled = !stage || !live?.visualization?.run_id;
    const calls = stage?.calls;
    for (const key of ["program_tools", "llm_skill_requests", "model_requests", "auto_skill_injections", "rule_file_injections", "cache_hits", "tool_errors", "tool_replays", "model_replays"]) {
      $("calls-" + key).textContent = count(calls?.[key]);
    }
    const info = live?.visualization?.call_statistics_info;
    $("calls-note").textContent = info ? [info.scope, info.skill_note,
      (!info.tool_log_available || !info.model_log_available) ? "缺少历史调用日志的项目显示为—，不按0处理。" : "",
      info.unassigned_tools || info.unassigned_models ? `另有 ${info.unassigned_tools} 条工具、${info.unassigned_models} 条模型记录无法归属阶段，未计入各阶段。` : ""].filter(Boolean).join(" ") : "关联运行后显示统计。—表示未关联运行或缺少记录。";
    $("call-breakdown").replaceChildren();
    for (const [key, label] of [["tool_names", "工具"], ["skill_names", "自动注入Skill"], ["requested_topics", "请求主题"]]) {
      for (const [name, amount] of Object.entries(calls?.[key] || {})) {
        const row = document.createElement("li"); row.textContent = `${label} ${name}：${amount}`;
        $("call-breakdown").append(row);
      }
    }
    $("result-status").textContent = stage?.result_label || "尚无阶段结果";
    $("gate-status").textContent = stage?.execution_status === "ended" ? stage?.disposition_label || "调度情况未记录" : "以实际调度记录为准";
    $("result-explanation").textContent = stage?.result_status === "partial" || stage?.status === "partial"
      ? "本阶段执行已结束，后端将结果标记为有限结果。此标记不单独决定能否继续，也不能据此判断具体缺失项；证据缺口与歧义见阶段报告。"
      : "执行结束、结果范围和继续条件分别记录。结果返回不表示结构确证，能否继续以条件边的实际判定为准。";
    $("gate-reason").textContent = stage?.route_reason || "尚无可展示的调度原因。";
    $("attempts").textContent = stage ? stage.attempts : "—";
    const attempts = (live?.visualization?.attempts || []).filter((a) => a.stage_id === selected);
    const ms = attempts.reduce((sum, a) => sum + Math.max(0, Date.parse(a.finished_at) - Date.parse(a.started_at)), 0);
    $("duration").textContent = attempts.length ? ms < 1000 ? "<1s" : `${(ms / 1000).toFixed(1)}s` : "—";
    const policy = live?.visualization?.policy;
    if (policy?.max_retries_per_stage !== undefined) $("policy").textContent = `本次运行各阶段最多 ${1 + policy.max_retries_per_stage} 次尝试；有效家族反证最多触发 ${policy.max_backtracks} 次 S4 → S3 回溯。证据不足进入 S6 收束。`;
    const events = (live?.visualization?.events || []).filter((e) => e.stage_id === selected).reverse();
    $("event-count").textContent = events.length ? `最近 ${events.length} 条` : "";
    $("events").replaceChildren();
    if (!events.length) {
      const empty = document.createElement("li"); empty.className = "empty";
      empty.textContent = live?.visualization?.run_id ? "该节点尚无执行记录。" : "关联运行后，这里展示实际执行记录。"; $("events").append(empty);
    }
    for (const event of events) {
      const item = document.createElement("li");
      item.textContent = eventNames[event.kind] || event.kind;
      item.title = event.reason || "";
      const time = document.createElement("time"); time.textContent = new Date(event.timestamp).toLocaleString("zh-CN", { hour12: false });
      item.append(time); $("events").append(item);
    }
  }
  async function json(url, options = {}) {
    const response = await fetch(url, { cache: "no-store", ...options });
    if (!response.ok) {
      let detail; try { detail = (await response.json()).detail; } catch {}
      throw new Error(detail || (response.status === 404 ? "会话不存在，请从主页面重新打开。" : `读取失败（HTTP ${response.status}）`));
    }
    return response.json();
  }
  async function refresh() {
    if (!sid || polling || document.hidden || activeRecord || importing) return;
    polling = true;
    const version = viewVersion;
    try {
      const updated = await json(`/api/session/${encodeURIComponent(sid)}/workflow/status`);
      if (version !== viewVersion || activeRecord || importing) return;
      live = updated;
      const data = live.visualization;
      $("mode").textContent = live.chat_running ? "正在执行" : live.graph?.finished ? "运行已结束" : data.run_id ? "已暂停 / 可继续" : "会话已关联";
      $("connection").textContent = `实时状态 · ${new Date().toLocaleTimeString("zh-CN", { hour12: false })} 更新`;
      $("mode").closest(".mode-card").classList.remove("error");
      $("run-id").textContent = data.run_id ? `运行 ${data.run_id}` : `会话 ${sid} · 尚未提交谱图`;
      $("export-record").disabled = !data.run_id;
      $("provenance").textContent = data.decision ? `流程已结束 · ${data.decision === "candidate_set" ? "已保留候选集" : "保留阶段发现 / 弃权"} · 可回主页面查看报告` : "拓扑读取自实际编译图 · 状态每 2 秒刷新";
      render();
    } catch (error) {
      if (version !== viewVersion || activeRecord) return;
      $("connection").textContent = `${error.message} · 状态未更新`;
      $("mode").closest(".mode-card").classList.add("error");
    } finally { polling = false; }
  }
  function download(content, filename, type) {
    const url = URL.createObjectURL(new Blob([content], { type }));
    const link = document.createElement("a"); link.href = url; link.download = filename; document.body.append(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  function showImported(record) {
    viewVersion += 1;
    activeRecord = record;
    live = record.review;
    topology = record.review.topology;
    $("mode").textContent = "导入记录 · 只读";
    $("connection").textContent = `${record.name} · 已保存的运行快照`;
    $("mode").closest(".mode-card").classList.remove("error");
    $("run-id").textContent = `运行 ${live.record_info.run_id}`;
    $("provenance").textContent = live.record_info.topology_note;
    const unknown = live.unassigned.tools.length + live.unassigned.models.length;
    $("record-message").textContent = `${live.record_info.note}${unknown ? ` 另有${unknown}条调用记录无法归属阶段。` : ""}`;
    $("node-count").textContent = `${topology.nodes.filter((n) => !n.id.startsWith("__")).length} 个节点`;
    $("export").disabled = $("export-record").disabled = false;
    $("source").disabled = !topology.mermaid;
    if ($("review-dialog").open) $("review-dialog").close();
    render();
  }
  $("import-record").addEventListener("click", () => $("record-files").click());
  $("record-files").addEventListener("change", async (event) => {
    const files = Array.from(event.target.files || []);
    if (!files.length) return;
    importing = true; viewVersion += 1;
    $("import-record").disabled = true;
    $("record-message").textContent = "正在读取与检查运行记录…";
    try {
      if (files.length > 12 || files.some((f) => f.size > 30 * 1024 * 1024)) throw new Error("每批最多12个文件，每文件最多30MB。");
      const parsed = [];
      for (const file of files) parsed.push({name:file.name, document:JSON.parse((await file.text()).replace(/^\uFEFF/, ""))});
      const imported = [];
      for (const record of WorkflowRecordFiles.combine(parsed)) {
        const review = await json("/api/workflow/records/inspect", {
          method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(record.document),
        });
        imported.push({...record, review});
      }
      for (const record of imported) {
        record.key = `record-${records.length + 1}`; records.push(record);
        const option = document.createElement("option"); option.value = record.key;
        option.textContent = `${record.review.record_info.run_id} · ${record.name}`; $("record-select").append(option);
      }
      const record = imported[imported.length - 1];
      $("record-select").value = record.key;
      showImported(record);
    } catch (error) { $("record-message").textContent = `导入失败：${error.message}。当前已加载记录保持不变。`; }
    finally { importing = false; $("import-record").disabled = false; event.target.value = ""; }
  });
  $("record-select").addEventListener("change", async (event) => {
    const record = records.find((r) => r.key === event.target.value);
    if (record) { showImported(record); return; }
    viewVersion += 1; activeRecord = null; live = null; topology = referenceTopology;
    $("mode").textContent = "流程总览"; $("connection").textContent = "实际编译图 · 可独立展示";
    $("record-message").textContent = "已返回当前会话 / 流程总览。";
    $("provenance").textContent = "拓扑读取自实际编译图 · 不调用模型";
    $("run-id").textContent = "未关联运行 · 可从主页面打开会话流程";
    $("export-record").disabled = true; $("source").disabled = !topology?.mermaid;
    $("node-count").textContent = `${topology?.nodes.filter((n) => !n.id.startsWith("__")).length || 0} 个实际节点`;
    if ($("review-dialog").open) $("review-dialog").close();
    render(); await refresh();
  });
  $("export-record").addEventListener("click", async () => {
    try {
      if (activeRecord) download(JSON.stringify(activeRecord.document, null, 2), "workflow-record.json", "application/json;charset=utf-8");
      else {
        const response = await fetch(`/api/session/${encodeURIComponent(sid)}/workflow/export`);
        if (!response.ok) throw new Error(await response.text());
        download(await response.blob(), "workflow-record.json", "application/json");
      }
    } catch (error) { $("record-message").textContent = `导出失败：${error.message}`; }
  });

  function appendText(parent, tag, value) {
    const node = document.createElement(tag); node.textContent = value; parent.append(node); return node;
  }
  function rawDetail(parent, title, value, open = false) {
    const detail = document.createElement("details"); detail.open = open;
    appendText(detail, "summary", title);
    let filled = false;
    const fill = () => {
      if (filled || !detail.open) return;
      appendText(detail, "pre", typeof value === "string" ? value : JSON.stringify(value, null, 2) ?? "未记录"); filled = true;
    };
    detail.addEventListener("toggle", fill); parent.append(detail); fill(); return detail;
  }
  function renderAttempt() {
    const parent = $("review-content"); parent.replaceChildren();
    if (!reviewData) return;
    const attempt = reviewData.attempts[Number($("attempt-select").value)];
    $("attempt-meta").textContent = attempt ? `${attempt.outcome || "结果未记录"} · ${attempt.started_at || "开始时间未记录"} · ${attempt.attempt_id}` : "本阶段尚无尝试记录。";
    if (!attempt) {
      appendText(parent, "p", "没有记录可供检查。阶段可能尚未执行，或导入文件缺少尝试历史。");
      if (reviewData.current_result) rawDetail(parent, "当前保留的阶段结果", reviewData.current_result, true);
      return;
    }
    if (reviewTab === "result") {
      appendText(parent, "h3", "本次尝试的结果与程序检查");
      const partialPeaks = (reviewData.peak_explanation_limits || []).filter(item => item.coverage.status === "partial");
      if (partialPeaks.length) {
        appendText(parent, "h4", "峰解释覆盖与候选风险（当前保留结果）");
        appendText(parent, "p", "允许生成候选或结构校验通过，不代表全部谱峰已解释；未解释峰继续保留。");
        for (const item of partialPeaks) {
          const c = item.coverage;
          appendText(parent, "p", `${item.candidate_id}：强峰解释 ${c.explained_strong_peak_count}/${c.strong_peak_count}，强峰强度覆盖率 ${c.intensity_coverage_pct ?? "未计算"}%；未解释峰 ${(c.unexplained_strong_peak_ids || []).join("、")}。`);
        }
      }
      const mass = reviewData.precursor_interpretation;
      if (mass?.hypotheses?.length && (mass.hypotheses.length > 1 || mass.hypotheses[0].mass_convention === "neutral_mass")) {
        appendText(parent, "h4", "前体质量解释");
        appendText(parent, "p", `原始 ${mass.mass_field}=${mass.raw_mass}；原值保留，以下为条件假设，尚未实测确证。`);
        for (const h of mass.hypotheses) {
          const formulas = (mass.formulas || []).filter(f => f.precursor_hypothesis_id === h.hypothesis_id && (mass.active_formula_ids || []).includes(f.candidate_id)).map(f => f.formula);
          appendText(parent, "p", `${h.hypothesis_id} · ${h.mass_convention === "neutral_mass" ? "按中性质量解释" : "按离子 m/z 解释"}：条件前体 m/z ${h.mz}，中性质量 ${h.neutral_mass}；S2 保留 ${formulas.join("、") || "无／尚未选择"}。`);
        }
      }
      rawDetail(parent, "本次阶段结果", attempt.result || "未保存有效阶段结果", true);
      if (attempt.errors?.length) rawDetail(parent, "检查错误与修复反馈", attempt.errors, true);
      rawDetail(parent, "本次调度事件与原因", attempt.events || []);
      rawDetail(parent, "本次使用的上游尝试", attempt.input_attempt_ids || []);
      if (attempt.raw_output_json) rawDetail(parent, "未通过检查的原始输出", attempt.raw_output_json);
      if (reviewData.current_result) rawDetail(parent, "当前保留的阶段结果（可能与本次尝试不同）", reviewData.current_result);
    } else if (reviewTab === "tools") {
      appendText(parent, "h3", `工具调用 ${attempt.tools.length} 条`);
      if (!attempt.tools.length) appendText(parent, "p", "本次尝试未记录工具调用；缺失日志不代表从未调用。");
      for (const tool of attempt.tools) {
        const detail = document.createElement("details"); parent.append(detail);
        appendText(detail, "summary", `${tool.call_id || "调用"} · ${tool.tool || "未命名工具"} · ${tool.status || "状态未记录"}${tool.cache_hit ? " · 缓存命中" : ""}`);
        rawDetail(detail, "输入参数", tool.arguments); rawDetail(detail, "工具返回", tool.output ?? tool.error ?? "未记录");
        appendText(detail, "p", `耗时 ${tool.elapsed_sec ?? "未记录"} 秒 · 恢复复用 ${tool.replay_count || 0} 次 · 来源 ${tool.source_call_id || "未记录"}`);
      }
    } else {
      appendText(parent, "h3", reviewTab === "analysis" ? "模型实际返回的分析说明" : "实际提供给模型的规则与上下文");
      appendText(parent, "p", "仅展示运行时保存的内容，未记录的分析不补写。模型分析属于候选判断依据，不等于结构确证。");
      if (!attempt.models.length) appendText(parent, "p", "本次尝试没有模型调用记录，可能为程序计算阶段或日志缺失。");
      attempt.models.forEach((model, index) => {
        appendText(parent, "h4", `模型请求 ${index + 1} · ${model.status || "状态未记录"}${model.replay_count ? ` · 恢复复用 ${model.replay_count} 次` : ""}`);
        const payload = WorkflowRecordFiles.parse((model.request?.messages || []).find((m) => m.role === "user")?.content) || {};
        if (reviewTab === "analysis") {
          const parsed = WorkflowRecordFiles.parse(model.response);
          const analysis = WorkflowRecordFiles.analysis(parsed);
          if (analysis) {
            renderAnalysis(parent, parsed);
            rawDetail(parent, "分析字段完整记录", analysis);
          }
          else appendText(parent, "p", "本次返回未记录独立分析字段，可展开原始返回核对。");
          rawDetail(parent, "模型原始返回", model.response ?? "尚无返回记录");
        } else {
          rawDetail(parent, "规则选择清单与预算", payload.context_manifest ?? "未记录", true);
          rawDetail(parent, "实际注入的规则片段及来源", payload.rules ?? "未记录");
          rawDetail(parent, "上一轮反馈 / 定向修复任务", {previous_attempt:payload.previous_attempt, repair_task:payload.repair_task});
          rawDetail(parent, "完整模型输入上下文", model.request ?? "未记录");
        }
      });
    }
  }
  function renderAnalysis(parent, response) {
    const assessments = [];
    if (Array.isArray(response?.analysis)) assessments.push(...response.analysis);
    if (Array.isArray(response?.candidates)) assessments.push(...response.candidates.filter((c) => c?.analysis).map((c) => ({target_id:c.candidate_id, ...c.analysis})));
    const synthesis = response?.synthesis || response;
    if (Array.isArray(synthesis.candidate_assessments)) assessments.push(...synthesis.candidate_assessments);
    const statement = (item) => typeof item === "string" ? item : `${item?.text || ""}${item?.evidence_refs?.length ? `（证据：${item.evidence_refs.join("、")}）` : ""}`;
    if (synthesis.headline) appendText(parent, "p", synthesis.headline);
    for (const item of assessments) {
      appendText(parent, "h4", `候选 ${item.target_id || "未记录编号"}`);
      for (const [key, label] of [["supports", "支持依据"], ["cautions", "保留意见"]]) {
        if (Array.isArray(item[key])) for (const evidence of item[key]) appendText(parent, "p", `${label}：${statement(evidence)}`);
      }
      if (item.uncertainty) appendText(parent, "p", `未解决问题：${item.uncertainty}`);
      if (item.model_self_rating_pct !== undefined && item.model_self_rating_pct !== null) appendText(parent, "p", `模型自评 ${item.model_self_rating_pct}，未经正确率校准。`);
    }
    if (Array.isArray(synthesis.sections)) for (const section of synthesis.sections) {
      appendText(parent, "h4", section.topic || "综合说明");
      if (Array.isArray(section.statements)) section.statements.forEach((s) => appendText(parent, "p", statement(s)));
    }
    if (Array.isArray(response?.unresolved)) response.unresolved.forEach((item) => appendText(parent, "p", `待补充：${item?.question || String(item)}`));
    if (Array.isArray(response?.rejected)) response.rejected.forEach((item) => appendText(parent, "p", `未保留候选 ${item?.candidate_id || ""}：${item?.reason || "未记录原因"}`));
  }
  $("inspect-stage").addEventListener("click", async () => {
    const stage = selected, version = viewVersion;
    reviewData = null; $("attempt-select").replaceChildren(); $("attempt-meta").textContent = ""; $("review-context").textContent = "";
    const parent = $("review-content"); parent.replaceChildren(); appendText(parent, "p", "正在读取阶段过程…");
    $("review-title").textContent = `${stage} · ${topology.nodes.find((n) => n.id === stage)?.title || "阶段过程"}`;
    $("review-dialog").showModal();
    try {
      const response = activeRecord ? {review:activeRecord.review.reviews[stage], record_info:activeRecord.review.record_info}
        : await json(`/api/session/${encodeURIComponent(sid)}/workflow/review?stage=${encodeURIComponent(stage)}`);
      if (version !== viewVersion || !$("review-dialog").open) return;
      reviewData = response.review;
      $("review-context").textContent = `运行 ${response.record_info.run_id} · ${response.record_info.code_version} · 本阶段${reviewData.attempts.length}组尝试记录`;
      $("attempt-select").replaceChildren();
      reviewData.attempts.forEach((attempt, index) => {
        const option = document.createElement("option"); option.value = String(index);
        option.textContent = attempt.attempt_number ? `第 ${attempt.attempt_number} 次尝试 · ${attempt.outcome}` : attempt.outcome;
        $("attempt-select").append(option);
      });
      $("attempt-select").value = String(Math.max(0, reviewData.attempts.length - 1));
      renderAttempt();
    } catch (error) { parent.replaceChildren(); appendText(parent, "p", `无法读取阶段过程：${error.message}`); }
  });
  $("attempt-select").addEventListener("change", renderAttempt);
  document.querySelectorAll("[data-review-tab]").forEach((button) => button.addEventListener("click", () => {
    reviewTab = button.dataset.reviewTab;
    document.querySelectorAll("[data-review-tab]").forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
    renderAttempt();
  }));
  $("close-review").addEventListener("click", () => $("review-dialog").close());
  $("branches").addEventListener("change", render);
  $("export").addEventListener("click", () => {
    const copy = svg.cloneNode(true);
    copy.setAttribute("width", "1140"); copy.setAttribute("height", "740");
    const background = element("rect", { width: "1140", height: "740", fill: "#ffffff" });
    copy.insertBefore(background, copy.querySelector("defs"));
    textAt(copy, 40, 35, "解谱 Agent · LangGraph 分析工作流", "annotation-title");
    textAt(copy, 40, 723, live?.visualization?.run_id ? `运行 ${live.visualization.run_id} · 导出时间 ${new Date().toLocaleString("zh-CN")}` : "实际编译图 · 流程总览（未关联运行）", "annotation");
    download(new XMLSerializer().serializeToString(copy), "jiepu-langgraph.svg", "image/svg+xml;charset=utf-8");
  });
  $("fullscreen").addEventListener("click", async () => {
    try { if (document.fullscreenElement) await document.exitFullscreen(); else await document.documentElement.requestFullscreen(); }
    catch { $("connection").textContent = "当前浏览器未允许全屏，可使用浏览器全屏快捷键。"; }
  });
  document.addEventListener("fullscreenchange", () => { $("fullscreen").textContent = document.fullscreenElement ? "退出全屏" : "全屏展示"; });
  $("source").addEventListener("click", () => { $("mermaid").textContent = topology.mermaid; $("source-dialog").showModal(); });
  $("close-source").addEventListener("click", () => $("source-dialog").close());
  $("download-source").addEventListener("click", () => download(topology.mermaid, "jiepu-langgraph.mmd", "text/plain;charset=utf-8"));
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  (async () => {
    try {
      referenceTopology = await json("/api/workflow/graph");
      if (!activeRecord) topology = referenceTopology;
      $("node-count").textContent = `${topology.nodes.filter((n) => !n.id.startsWith("__")).length} 个实际节点`;
      $("export").disabled = $("source").disabled = false;
      $("connection").textContent = "实际编译图 · 可独立展示";
      render(); await refresh(); setInterval(refresh, 2000);
    } catch (error) {
      $("connection").textContent = error.message;
      $("graph-error").hidden = false; $("graph-error").textContent = `流程图加载失败：${error.message}，请刷新重试。`;
    }
  })();
})();
