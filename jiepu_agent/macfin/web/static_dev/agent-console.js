/* 解谱会话专页:仅本会话的流式推理(8000 同款 Action/Observation 样式)+ 子Agent 任务。
   与 /console 的数据完全同源(/api/session/{id}),但不列出所有历史会话。 */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[m]));
  const s = new URLSearchParams(location.search);
  const sid = s.get("sid") || "";
  if (!sid) { $("sc-title").textContent = "缺少 sid 参数"; return; }
  $("sc-title").textContent = "解谱会话 · " + sid.slice(0, 8);

  let lastSeq = 0;
  const feed = $("feed");

  function append(kind, head, body) {
    const el = document.createElement("div");
    el.className = "msg " + kind;
    el.innerHTML = `<div class="hd"><span>${head}</span><span>${new Date().toLocaleTimeString()}</span></div><pre>${body}</pre>`;
    feed.appendChild(el);
    feed.scrollTop = feed.scrollHeight;
  }

  function renderTasks(tasks, readState) {
    const list = $("subagent-list");
    if (!tasks || !tasks.length) { list.innerHTML = '<div class="subagent-item"><span class="pill idle">无</span><span class="desc">本会话暂无子 Agent 任务</span></div>'; return; }
    list.innerHTML = tasks.slice(-10).map((t) => {
      const st = String(t.status || "running");
      const cls = st === "running" ? "run" : st === "error" || st === "failed" ? "err" : st === "done" || st === "completed" || st === "success" ? "ok" : "idle";
      const title = t.agent_name || t.title || t.invoke_id || "task";
      const desc = (t.output || t.note || t.status || "").slice(0, 90) || st;
      return `<div class="subagent-item"><span class="pill ${cls}">${esc(st)}</span><div><b>${esc(title)}</b><div class="desc">${esc(desc)}</div></div></div>`;
    }).join("");
  }

  async function load() {
    try {
      const d = await (await fetch(`/api/session/${sid}`)).json();
      const evs = d.events || [];
      for (const e of evs) {
        const seq = Number(e.seq || 0);
        if (seq <= lastSeq) continue;
        lastSeq = Math.max(lastSeq, seq);
        const t = e.type, p = e.payload || {};
        const content = String(p.content || "");
        if (t === "user_message") append("user", "User · user", esc(content.slice(0, 1200)));
        else if (t === "step") append("action", "Action · 调用工具 " + (p.name || p.title || "推理"), esc(JSON.stringify(p, null, 2).slice(0, 400)));
        else if (t === "tool_result") append("obs", "Observation", esc((p.output || p.content || JSON.stringify(p)).slice(0, 900)));
        else if (t === "assistant_message" && content.trim()) append("msg", "assistant · main_agent", esc(content));
      }
      const usage = (d.main_agent_last_usage) || {};
      $("sc-status").textContent =
        `Token: ${usage.total_tokens ?? "—"} / ${usage.max_model_len ?? "—"} · Step: ${d.step_count ?? "—"} / 40` +
        (d.chat_running ? " · 运行中…" : " · 空闲");
      const tasks = await (await fetch(`/api/session/${sid}/tasks`)).json();
      renderTasks(tasks.tasks, tasks.task_read_state);
    } catch (e) {
      $("sc-status").textContent = "会话读取失败:" + e.message;
    }
  }

  load();
  setInterval(load, 2000);
})();
