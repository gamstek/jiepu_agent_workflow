const form = document.getElementById("spectrum-form");
const input = document.getElementById("spectrum-input");
const fileInput = document.getElementById("spectrum-file");
const exampleButton = document.getElementById("load-example");
const shortExampleButton = document.getElementById("load-short-example");
const checkButton = document.getElementById("check-input");
const runButton = document.getElementById("run-button");
const abortButton = document.getElementById("abort-run");
const modelStatus = document.getElementById("model-status");
const modelHint = document.getElementById("model-hint");
const inputFeedback = document.getElementById("input-feedback");
const runStatus = document.getElementById("run-status");
const stageList = document.getElementById("stage-list");
const reportSection = document.getElementById("report-section");
const reportText = document.getElementById("report-text");
const exportRun = document.getElementById("export-run");
const graphLink = document.getElementById("graph-link");

const stageLabels = {
  not_run: "待执行", running: "执行中", completed: "已完成",
  partial: "部分结果", failed: "尝试失败", interrupted: "已中止",
};
const stageRows = new Map();
let configured = false;
let busy = false;
let running = false;
let sessionId = new URL(location.href).searchParams.get("sid");

function feedback(element, text, error = false) {
  element.textContent = text;
  element.dataset.error = String(error);
}

function updateButtons() {
  const blocked = busy || running;
  const filled = Boolean(input.value.trim());
  runButton.disabled = blocked || !configured || !filled;
  checkButton.disabled = blocked || !filled;
  abortButton.hidden = !running;
  exampleButton.disabled = blocked;
  shortExampleButton.disabled = blocked;
  fileInput.disabled = blocked;
  input.readOnly = blocked;
}

async function request(path, options = {}) {
  const {body, ...init} = options;
  const response = await fetch(path, body === undefined ? init : {
    ...init, headers: {"Content-Type": "application/json"}, body: JSON.stringify(body),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(typeof error.detail === "string" ? error.detail : `请求失败（HTTP ${response.status}）`);
  }
  return response;
}

async function json(path, options) {
  return (await request(path, options)).json();
}

function setSession(sid) {
  sessionId = sid;
  const url = new URL(location.href);
  url.searchParams.set("sid", sid);
  history.replaceState(null, "", url);
  graphLink.href = `/workflow/graph?sid=${encodeURIComponent(sid)}`;
  exportRun.href = `/api/session/${encodeURIComponent(sid)}/workflow/export`;
}

function showStages(stages = []) {
  const byId = new Map(stages.map(stage => [stage.stage_id, stage.status]));
  for (const [id, row] of stageRows) {
    const status = byId.get(id) || "not_run";
    row.dataset.status = status;
    row.lastElementChild.textContent = stageLabels[status] || status;
  }
}

async function showResult(sid) {
  const snapshot = await json(`/api/session/${encodeURIComponent(sid)}`);
  if (sid !== sessionId) return;
  const outcome = [...snapshot.events].reverse().find(event =>
    ["final_answer", "chat_error", "user_message"].includes(event.type));
  if (outcome?.type === "chat_error") {
    feedback(runStatus, outcome.payload.error, true);
  } else if (outcome?.type === "final_answer") {
    const state = snapshot.workflow?.state;
    const report = state?.validation_report;
    const endedAt = state?.termination_reason?.split(":")[0];
    const failure = state?.attempt_history?.findLast(attempt => attempt.stage_id === endedAt && attempt.errors?.length);
    const message = report?.decision === "candidate_set" ? "已生成候选结构报告" :
      failure ? `已生成部分报告 · ${endedAt} ${failure.errors[0].message}` :
        report ? "已生成报告，证据不足以提交候选结构" : "运行已结束";
    feedback(runStatus, message, Boolean(failure));
    reportText.textContent = outcome.payload.raw_content || outcome.payload.content;
    reportSection.hidden = false;
    exportRun.hidden = !state;
  }
}

async function poll(sid) {
  if (sessionId !== sid) return;
  try {
    const status = await json(`/api/session/${encodeURIComponent(sid)}/workflow/status`);
    if (sessionId !== sid) return;
    running = status.chat_running;
    showStages(status.visualization.stages);
    if (running) {
      const view = status.visualization;
      const stage = view.current_stage;
      const started = view.events.findLast(event => event.kind === "stage_started" && event.stage_id === stage);
      const seconds = Math.floor((Date.now() - Date.parse(started?.timestamp)) / 1000);
      const elapsed = seconds >= 0 ? ` · 本次尝试已用 ${seconds} 秒` : "";
      feedback(runStatus, stage ? `正在执行 ${stage}${elapsed}` : "正在创建运行");
      setTimeout(() => poll(sid), 1300);
    } else {
      await showResult(sid);
    }
  } catch (error) {
    feedback(runStatus, error.message, true);
    if (running) setTimeout(() => poll(sid), 2400);
  } finally {
    updateButtons();
  }
}

async function loadInput(readInput, label) {
  busy = true;
  updateButtons();
  try {
    input.value = await readInput();
    feedback(inputFeedback, label);
  } catch (error) {
    feedback(inputFeedback, error.message, true);
  } finally {
    busy = false;
    updateButtons();
  }
}

exampleButton.addEventListener("click", () => loadInput(
  async () => (await request("/workflow-assets/quercetin-example.mgf")).text(), "已载入槲皮素示例"));
shortExampleButton.addEventListener("click", () => loadInput(
  async () => (await request("/workflow-assets/quercetin-short.mgf")).text(), "已载入槲皮素简化示例，保留 4 个原峰"));
fileInput.addEventListener("change", () => {
  const file = fileInput.files[0];
  if (file) loadInput(async () => {
    const text = await file.text();
    if (text.length > input.maxLength) throw new Error("谱图文本超过输入上限，请选择一张单独的谱图。");
    return text;
  }, `已载入 ${file.name}`);
});
input.addEventListener("input", () => {
  feedback(inputFeedback, "");
  updateButtons();
});

checkButton.addEventListener("click", async () => {
  busy = true;
  updateButtons();
  try {
    const data = await json("/api/workflow/input/preview", {method: "POST", body: {message: input.value.trim()}});
    const precursorLabel = data.mass_convention === "ion_mz" ? "前体 m/z" : "前体质量字段";
    feedback(inputFeedback, `输入可解析，共 ${data.peak_count} 个峰，${precursorLabel} ${data.precursor_mz}，加合物 ${data.adduct}`);
  } catch (error) {
    feedback(inputFeedback, error.message, true);
  } finally {
    busy = false;
    updateButtons();
  }
});

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (runButton.disabled) return;
  busy = true;
  updateButtons();
  feedback(inputFeedback, "");
  try {
    const {session_id: sid} = await json("/api/session", {method: "POST"});
    await json(`/api/session/${encodeURIComponent(sid)}/chat`, {
      method: "POST", body: {message: input.value.trim(), execution_mode: "auto"},
    });
    setSession(sid);
    reportSection.hidden = true;
    exportRun.hidden = true;
    showStages();
    running = true;
    feedback(runStatus, "已提交谱图，等待 S1");
    await poll(sid);
  } catch (error) {
    feedback(inputFeedback, error.message, true);
  } finally {
    busy = false;
    updateButtons();
  }
});

abortButton.addEventListener("click", async () => {
  try {
    await json(`/api/session/${encodeURIComponent(sessionId)}/chat/abort`, {method: "POST"});
    feedback(runStatus, "已请求中止");
  } catch (error) {
    feedback(runStatus, error.message, true);
  }
});

async function initialize() {
  const [setup, graph] = await Promise.allSettled([
    json("/api/workflow/setup"), json("/api/workflow/graph"),
  ]);
  if (setup.status === "fulfilled") {
    configured = setup.value.configured;
    feedback(modelStatus, configured ? `模型已配置${setup.value.model ? ` · ${setup.value.model}` : ""}` : "模型未配置", !configured);
    modelHint.hidden = configured;
  } else {
    feedback(modelStatus, "无法读取模型配置，请检查服务并刷新页面", true);
  }
  if (graph.status === "fulfilled") {
    for (const node of graph.value.nodes.filter(node => !node.id.startsWith("__"))) {
      const row = document.createElement("li");
      row.className = "stage";
      for (const [className, text] of [["stage-id", node.id], ["stage-title", node.title], ["stage-status", "待执行"]]) {
        const span = document.createElement("span");
        span.className = className;
        span.textContent = text;
        row.append(span);
      }
      stageRows.set(node.id, row);
      stageList.append(row);
    }
  }
  if (sessionId) {
    setSession(sessionId);
    const snapshot = await json(`/api/session/${encodeURIComponent(sessionId)}`).catch(() => null);
    const submitted = snapshot?.events.findLast(event => event.type === "user_message");
    if (submitted) input.value = submitted.payload.raw_content || submitted.payload.content;
    await poll(sessionId);
  }
  updateButtons();
}

initialize();
