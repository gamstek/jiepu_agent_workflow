/* LangGraph controls for the 8006 workflow app; original static/ stays read-only. */
(() => {
  const form = document.getElementById("chat-form");
  const input = document.getElementById("chat-input");
  if (!form || !input) return;
  // Render generated Markdown tables in the workflow overlay. The original
  // static app remains unchanged; each cell uses its HTML-escaping renderer.
  if (typeof renderSimpleMarkdown === "function") {
    const originalMarkdown = renderSimpleMarkdown;
    renderSimpleMarkdown = function workflowMarkdown(mdText) {
      const rows = String(mdText || "").split("\n");
      const parts = [];
      let paragraph = [];
      let fenced = false;
      const cells = line => line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map(v => v.trim());
      const flush = () => {
        if (paragraph.length) parts.push(originalMarkdown(paragraph.join("\n")));
        paragraph = [];
      };
      for (let i = 0; i < rows.length; i += 1) {
        if (/^\s*```/.test(rows[i])) fenced = !fenced;
        const header = cells(rows[i]);
        const separator = i + 1 < rows.length ? cells(rows[i + 1]) : [];
        const table = !fenced && rows[i].trim().startsWith("|") && header.length > 1
          && separator.length === header.length && separator.every(v => /^:?-{3,}:?$/.test(v));
        if (!table) { paragraph.push(rows[i]); continue; }
        flush();
        const renderRow = (values, tag) => `<tr>${values.map(v => `<${tag}>${originalMarkdown(v)}</${tag}>`).join("")}</tr>`;
        const body = [];
        i += 1;
        while (i + 1 < rows.length && rows[i + 1].trim().startsWith("|") && cells(rows[i + 1]).length === header.length) {
          body.push(renderRow(cells(rows[++i]), "td"));
        }
        parts.push(`<div class="workflow-report-table"><table><thead>${renderRow(header, "th")}</thead><tbody>${body.join("")}</tbody></table></div>`);
      }
      flush();
      return parts.join("");
    };
  }
  const css = document.createElement("link");
  css.rel = "stylesheet";
  css.href = "/workflow-assets/workflow-controls.css";
  document.head.append(css);
  const panel = document.createElement("section");
  panel.className = "workflow-controls";
  panel.setAttribute("aria-label", "LangGraph运行控制");
  const label = document.createElement("strong");
  label.textContent = "LangGraph · 六阶段＋谱库检索";
  const status = document.createElement("span");
  status.setAttribute("role", "status");
  panel.append(label, status);
  let busy = false;
  let latest = null;
  let observedSession = null;

  const sessionId = () => typeof state !== "undefined" ? state.sessionId : null;
  const tell = (title, message) => {
    if (typeof openViewer === "function") openViewer(title, message);
    else status.textContent = message;
  };
  const button = (text, action) => {
    const element = document.createElement("button");
    element.type = "button";
    element.textContent = text;
    element.addEventListener("click", action);
    panel.append(element);
    return element;
  };
  async function api(path, options) {
    const response = await fetch(path, options);
    if (!response.ok) throw new Error(await response.text());
    return response.json();
  }
  async function operate(action) {
    const sid = sessionId();
    if (!sid || busy) return;
    busy = true;
    refreshButtons();
    try {
      if (action === "start") {
        const message = input.value.trim();
        if (!message) throw new Error("请先在输入框中粘贴完整谱图。");
        if (typeof setRunning === "function") setRunning(true);
        await api(`/api/session/${encodeURIComponent(sid)}/chat`, {
          method: "POST", headers: {"Content-Type": "application/json"},
          body: JSON.stringify({message, execution_mode: "step"}),
        });
        input.value = "";
      } else {
        if (typeof setRunning === "function") setRunning(true);
        await api(`/api/session/${encodeURIComponent(sid)}/workflow/${action}`, {method: "POST"});
      }
    } catch (error) {
      if (typeof setRunning === "function") setRunning(false);
      tell("LangGraph操作未执行", String(error));
    } finally {
      busy = false;
      await refresh();
    }
  }
  const start = button("以单步模式提交", () => operate("start"));
  const step = button("执行下一步", () => operate("step"));
  const resume = button("继续全部", () => operate("resume"));
  const graph = button("可视化流程", () => {
    const sid = sessionId();
    window.open(`/workflow/graph${sid ? `?sid=${encodeURIComponent(sid)}` : ""}`, "_blank", "noopener");
  });
  const history = button("检查点记录", async () => {
    try {
      const data = await api(`/api/session/${encodeURIComponent(sessionId())}/workflow/checkpoints`);
      tell("LangGraph检查点", JSON.stringify(data, null, 2));
    } catch (error) { tell("读取检查点失败", String(error)); }
  });
  const exportRun = button("导出运行记录", async () => {
    const sid = sessionId();
    if (!sid) return;
    try {
      const response = await fetch(`/api/session/${encodeURIComponent(sid)}/workflow/export`);
      if (!response.ok) throw new Error(await response.text());
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a"); link.href = url; link.download = `workflow-${sid}.json`;
      document.body.append(link); link.click(); link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) { tell("导出运行记录失败", String(error)); }
  });
  button("下载预测汇总表", async () => {
    try {
      const response = await fetch("/api/workflow/predictions.csv");
      if (!response.ok) throw new Error(await response.text());
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = "predictions.csv";
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) { tell("下载预测汇总表失败", String(error)); }
  });
  form.before(panel);

  function refreshButtons() {
    const running = busy || Boolean(latest && latest.chat_running);
    const pending = Boolean(latest && latest.graph && !latest.graph.finished);
    start.disabled = !sessionId() || running;
    step.disabled = resume.disabled = !pending || running;
    graph.disabled = false;
    history.disabled = !(latest && latest.graph) || running;
    exportRun.disabled = !sessionId() || !(latest && latest.visualization && latest.visualization.run_id);
  }
  async function refresh() {
    const sid = sessionId();
    if (!sid) {
      latest = null;
      status.textContent = "新建会话后可选择自动或单步执行";
      refreshButtons();
      return;
    }
    if (sid !== observedSession) { latest = null; observedSession = sid; }
    try {
      const data = await api(`/api/session/${encodeURIComponent(sid)}/workflow/status`);
      if (sessionId() !== sid) return;
      latest = data;
      const info = data.graph;
      status.textContent = data.chat_running ? "执行中" : info
        ? info.finished ? "流程已结束" : `已保存 · 下一节点 ${info.next_nodes.join(" / ")}`
        : "普通发送自动运行；单步提交先保存输入，尚不调用模型";
    } catch { status.textContent = "等待会话状态"; }
    refreshButtons();
  }
  refresh();
  setInterval(refresh, 2000);
})();
