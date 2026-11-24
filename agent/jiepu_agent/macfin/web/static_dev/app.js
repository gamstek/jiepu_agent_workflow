// 折叠判断按"内容行数"而非字数：超过阈值行数才折叠
const COLLAPSE_LINES = 20; // 一般消息（assistant 回复/工具调用等）
const USER_MSG_COLLAPSE_LINES = 4; // 用户问题吸顶显示，阈值更小
const COLLAPSE_LINE_CHARS = 100; // 折叠预览时每行最多显示字符数
const SIDEBAR_SECTIONS = ["history", "agents", "tasks", "memory"];

const REASONING_VISIBLE_KEY = "jiepu.showReasoning";
const DRAFTS_KEY = "jiepu.drafts";

function loadDrafts() {
  try {
    return JSON.parse(localStorage.getItem(DRAFTS_KEY)) || {};
  } catch {
    return {};
  }
}

function persistDrafts() {
  try {
    localStorage.setItem(DRAFTS_KEY, JSON.stringify(state.drafts));
  } catch {
    // localStorage 不可用时忽略，草稿仅在内存中保留
  }
}

// 空会话 = 没发出去第一条消息（first_user_message 为空）。聊天框里打过字
// （有草稿）也算空对话：不显示在列表，但草稿保留，"新建对话"会跳回它。
function isEmptySession(item) {
  return item.loadable !== false && !item.first_user_message;
}

// 照搬 DeepSeek：每个会话的输入草稿互相隔离，切换会话不消失
function saveCurrentDraft() {
  if (!state.sessionId) {
    return;
  }
  state.drafts[state.sessionId] = dom.chatInput.value;
  persistDrafts();
}

function restoreDraft() {
  if (!state.sessionId) {
    return;
  }
  dom.chatInput.value = state.drafts[state.sessionId] || "";
  updateSendButtonState();
}

const state = {
  bootstrap: null,
  historySessions: [],
  // 空会话（没有任何输入的）不显示在历史列表，但可被"新建对话"复用
  // 当前问答组（.msg-group），实时事件追加到组内
  currentMainGroup: null,
  // 每个会话独立的输入草稿（sessionId -> 未发送文本）
  drafts: loadDrafts(),
  sessionId: null,
  sessionMeta: null,
  eventSource: null,
  lastSeq: 0,
  agents: [],
  tasks: [],
  running: false,
  pendingMainMessageId: null,
  pendingText: null,
  showReasoning: localStorage.getItem(REASONING_VISIBLE_KEY) !== "0",
  mainEvents: [],
  taskEvents: {},
  currentView: { mode: "main", invokeId: null },
  pendingTimer: null,
  viewerStack: [],
  layoutDragging: false,
  agentRuntimeStatus: {},
  abortingInvokeIds: new Set(),
  mainAbortPending: false,
  compressing: false,
  confirmResolver: null,
  activeSidebarSection: "history",
  customCreateOpen: false,
};

// 会话加载序号：切换会话时丢弃乱序返回的旧响应，保证面板只显示当前对话的内容
let sessionLoadSeq = 0;

const dom = {
  newSessionBtn: document.getElementById("new-session-btn"),
  toggleCreatePanelBtn: document.getElementById("toggle-create-panel-btn"),
  customCreatePanel: document.getElementById("custom-create-panel"),
  customCreateBtn: document.getElementById("custom-create-btn"),
  customCreateResetBtn: document.getElementById("custom-create-reset-btn"),
  customAgentOptions: document.getElementById("custom-agent-options"),
  customWorkspaceInput: document.getElementById("custom-workspace-input"),
  customAutoWorkspace: document.getElementById("custom-auto-workspace"),
  customWorkspaceHelp: document.getElementById("custom-workspace-help"),
  customMemoryInput: document.getElementById("custom-memory-input"),
  customMemoryHelp: document.getElementById("custom-memory-help"),
  refreshHistoryBtn: document.getElementById("refresh-history-btn"),
  abortAllTasksBtn: document.getElementById("abort-all-tasks-btn"),
  sessionIndicator: document.getElementById("session-indicator"),
  historyList: document.getElementById("history-list"),
  historyCount: document.getElementById("history-count"),
  taskList: document.getElementById("task-list"),
  agentList: document.getElementById("agent-list"),
  memoryList: document.getElementById("memory-list"),
  memoryCount: document.getElementById("memory-count"),
  refreshMemoryBtn: document.getElementById("refresh-memory-btn"),
  chatFeed: document.getElementById("chat-feed"),
  chatForm: document.getElementById("chat-form"),
  chatInput: document.getElementById("chat-input"),
  sendBtn: document.getElementById("send-btn"),
  viewerDialog: document.getElementById("viewer-dialog"),
  viewerTitle: document.getElementById("viewer-title"),
  viewerContent: document.getElementById("viewer-content"),
  viewerBackBtn: document.getElementById("viewer-back-btn"),
  confirmDialog: document.getElementById("confirm-dialog"),
  confirmTitle: document.getElementById("confirm-title"),
  confirmMessage: document.getElementById("confirm-message"),
  confirmCancelBtn: document.getElementById("confirm-cancel-btn"),
  confirmOkBtn: document.getElementById("confirm-ok-btn"),
  backMainBtn: document.getElementById("back-main-btn"),
  chatViewTitle: document.getElementById("chat-view-title"),
  compressBtn: document.getElementById("compress-btn"),
  chatRuntimeStatus: document.getElementById("chat-runtime-status"),
  dragDivider: document.getElementById("drag-divider"),
  layout: document.querySelector(".layout"),
  sidebarTabs: Array.from(document.querySelectorAll(".sidebar-tabs button")),
  sidebarPanels: {
    history: document.getElementById("sidebar-panel-history"),
    agents: document.getElementById("sidebar-panel-agents"),
    tasks: document.getElementById("sidebar-panel-tasks"),
    memory: document.getElementById("sidebar-panel-memory"),
  },
};

function setSessionIndicator(text) {
  dom.sessionIndicator.textContent = text;
}

function setCustomCreateOpen(open) {
  state.customCreateOpen = !!open;
  dom.customCreatePanel.classList.toggle("hidden", !state.customCreateOpen);
  dom.toggleCreatePanelBtn.setAttribute("aria-expanded", state.customCreateOpen ? "true" : "false");
  dom.toggleCreatePanelBtn.textContent = state.customCreateOpen ? "收起自定义" : "自定义";
}

function setSidebarSection(section) {
  const nextSection = SIDEBAR_SECTIONS.includes(section) ? section : "history";
  state.activeSidebarSection = nextSection;

  for (const btn of dom.sidebarTabs) {
    btn.classList.toggle("active", btn.dataset.section === nextSection);
  }
  for (const name of SIDEBAR_SECTIONS) {
    dom.sidebarPanels[name].classList.toggle("hidden", name !== nextSection);
  }
  updateSidebarTaskBadge();
}

function resolveConfirm(value) {
  if (typeof state.confirmResolver !== "function") {
    return;
  }
  const resolver = state.confirmResolver;
  state.confirmResolver = null;
  if (dom.confirmDialog && dom.confirmDialog.open) {
    dom.confirmDialog.close();
  }
  resolver(!!value);
}

function requestConfirm(message, title = "请确认") {
  if (!dom.confirmDialog) {
    return Promise.resolve(false);
  }
  if (typeof state.confirmResolver === "function") {
    const previous = state.confirmResolver;
    state.confirmResolver = null;
    previous(false);
  }
  dom.confirmTitle.textContent = title;
  dom.confirmMessage.textContent = String(message || "");
  dom.confirmDialog.showModal();
  return new Promise((resolve) => {
    state.confirmResolver = resolve;
  });
}

function autoScrollToBottom() {
  requestAnimationFrame(() => {
    dom.chatFeed.scrollTop = dom.chatFeed.scrollHeight;
  });
}

function openViewer(title, contentNodeOrText) {
  state.viewerStack = [];
  openViewerWithBack(title, contentNodeOrText);
}

function openViewerWithBack(title, contentNodeOrText, onBack = null) {
  if (typeof onBack === "function") {
    state.viewerStack.push(onBack);
  }

  dom.viewerTitle.textContent = title;
  dom.viewerContent.innerHTML = "";
  if (typeof contentNodeOrText === "string") {
    dom.viewerContent.textContent = contentNodeOrText;
  } else {
    dom.viewerContent.appendChild(contentNodeOrText);
  }

  dom.viewerBackBtn.classList.toggle("hidden", state.viewerStack.length === 0);

  if (!dom.viewerDialog.open) {
    dom.viewerDialog.showModal();
  }
}

async function readErrorText(res) {
  if (!res) {
    return "请求失败";
  }
  try {
    const data = await res.json();
    if (data && typeof data.detail === "string" && data.detail) {
      return data.detail;
    }
    return JSON.stringify(data, null, 2);
  } catch (_) {
    try {
      return await res.text();
    } catch (_) {
      return "请求失败";
    }
  }
}

function clearPendingTimer() {
  if (state.pendingTimer) {
    clearTimeout(state.pendingTimer);
    state.pendingTimer = null;
  }
}

function getMainTokenRatio() {
  const status = state.agentRuntimeStatus.main_agent || {};
  if (!Number.isInteger(status.total_tokens) || !Number.isInteger(status.max_model_len) || status.max_model_len <= 0) {
    return null;
  }
  return status.total_tokens / status.max_model_len;
}

function isCompressionRequired() {
  const ratio = getMainTokenRatio();
  return ratio !== null && ratio >= 0.9;
}

function canCompressNow() {
  const ratio = getMainTokenRatio();
  return ratio !== null && ratio >= 0.5;
}

function formatTokenAsK(value) {
  if (!Number.isInteger(value)) {
    return "-";
  }
  return `${(value / 1024).toFixed(2)}k`;
}

function getUsageLevel(current, max) {
  if (!Number.isInteger(current) || !Number.isInteger(max) || max <= 0) {
    return "normal";
  }
  const ratio = current / max;
  if (ratio >= 0.9) {
    return "danger";
  }
  if (ratio >= 0.75) {
    return "warn";
  }
  return "normal";
}

function updateRuntimeStatusBar() {
  const statusKey = state.currentView.mode === "task"
    ? (state.currentView.invokeId || "main_agent")
    : "main_agent";
  const status = state.agentRuntimeStatus[statusKey] || {};
  const tokenText = `${formatTokenAsK(status.total_tokens)} / ${formatTokenAsK(status.max_model_len)}`;
  const tokenLevel = getUsageLevel(status.total_tokens, status.max_model_len);
  const tokenClass = tokenLevel === "danger" ? "runtime-usage-danger" : (tokenLevel === "warn" ? "runtime-usage-warn" : "");
  const stepText = Number.isInteger(status.current_step) && Number.isInteger(status.max_steps)
    ? `${status.current_step} / ${status.max_steps}`
    : "- / -";
  const stepLevel = getUsageLevel(status.current_step, status.max_steps);
  const stepClass = stepLevel === "danger" ? "runtime-usage-danger" : (stepLevel === "warn" ? "runtime-usage-warn" : "");
  dom.chatRuntimeStatus.innerHTML = `<strong>Token: <span class="${tokenClass}">${tokenText}</span> | Step: <span class="${stepClass}">${stepText}</span></strong>`;
  updateSendButtonState();
}

function updateSidebarTaskBadge() {
  // 红点/未读数已移除（不稳定）：tab 只保留静态标签
  const taskTab = dom.sidebarTabs.find((btn) => btn.dataset.section === "tasks");
  if (!taskTab) {
    return;
  }
  taskTab.textContent = "子 Agent 任务";
}

function updateCompressButtonState() {
  const hasSession = !!state.sessionId;
  const inMain = state.currentView.mode === "main";
  const enabled = hasSession && inMain && !state.running && !state.compressing && canCompressNow();
  dom.compressBtn.disabled = !enabled;

  if (state.compressing) {
    dom.compressBtn.textContent = "压缩中...";
    dom.compressBtn.title = "正在压缩会话，请稍候。";
    return;
  }

  dom.compressBtn.textContent = "压缩上下文";
  if (!hasSession || !inMain) {
    dom.compressBtn.title = "仅主聊天视图可压缩会话。";
  } else if (state.running) {
    dom.compressBtn.title = "请先等待当前任务执行结束。";
  } else if (!canCompressNow()) {
    dom.compressBtn.title = "当前 Token 占比低于 50%，压缩按钮不可用。";
  } else {
    dom.compressBtn.title = "压缩当前会话记忆。";
  }
}

function updateSendButtonState() {
  const inMain = state.currentView.mode === "main";
  const hasSession = !!state.sessionId;

  if (!inMain || !hasSession) {
    dom.sendBtn.textContent = "发送";
    dom.sendBtn.disabled = true;
    updateCompressButtonState();
    return;
  }

  if (state.running) {
    dom.sendBtn.textContent = state.mainAbortPending ? "中止中..." : "中止";
    dom.sendBtn.disabled = state.mainAbortPending;
    updateCompressButtonState();
    return;
  }

  if (isCompressionRequired()) {
    dom.sendBtn.textContent = "需先压缩";
    dom.sendBtn.disabled = true;
    dom.sendBtn.title = "Token 占比已超过 90%，必须先压缩会话。";
    updateCompressButtonState();
    return;
  }

  dom.sendBtn.textContent = "发送";
  dom.sendBtn.disabled = dom.chatInput.value.trim().length === 0;
  dom.sendBtn.title = "";
  updateCompressButtonState();
}

function setRunning(running) {
  state.running = !!running;
  updateSendButtonState();
}

function schedulePendingBubble() {
  clearPendingTimer();
  if (!state.running || state.currentView.mode !== "main") {
    return;
  }
  state.pendingTimer = setTimeout(() => {
    state.pendingTimer = null;
    if (state.running && !state.pendingMainMessageId && state.currentView.mode === "main") {
      addPendingMainMessage();
    }
  }, 1000);
}

function setView(mode, invokeId = null) {
  state.currentView = { mode, invokeId };

  if (mode === "main") {
    dom.backMainBtn.classList.add("hidden");
    dom.chatViewTitle.textContent = "主聊天";
    dom.chatForm.classList.remove("hidden");
  } else {
    dom.backMainBtn.classList.remove("hidden");
    const task = state.tasks.find((item) => item.invoke_id === invokeId);
    const label = task
      ? `${task.display_name || task.meeting_name || task.task_id} (${task.kind === "meeting" ? "meeting" : (task.agent_name || "")})`
      : invokeId;
    dom.chatViewTitle.textContent = `任务详情: ${label}`;
    dom.chatForm.classList.add("hidden");
  }

  setRunning(state.running);
  if (state.running && mode === "main") {
    schedulePendingBubble();
  }
  updateRuntimeStatusBar();
  renderChatView();
}

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function renderSimpleMarkdown(mdText) {
  let text = escapeHtml(mdText || "");
  text = text.replace(/```([\s\S]*?)```/g, (_, code) => `<pre><code>${code}</code></pre>`);
  text = text.replace(/`([^`]+)`/g, "<code>$1</code>");
  text = text.replace(/^####\s+(.*)$/gm, "<h4>$1</h4>");
  text = text.replace(/^###\s+(.*)$/gm, "<h3>$1</h3>");
  text = text.replace(/^##\s+(.*)$/gm, "<h2>$1</h2>");
  text = text.replace(/^#\s+(.*)$/gm, "<h1>$1</h1>");
  text = text.replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>");
  text = text.replace(/\*(.*?)\*/g, "<em>$1</em>");
  text = text.replace(/\n-\s+/g, "\n• ");
  text = text.replace(/\n/g, "<br>");
  return `<div class="md">${text}</div>`;
}

function makeCollapsibleContent(
  text,
  isMarkdown = false,
  opts = {},
  shortLabel = "收起",
) {
  const { maxLines = COLLAPSE_LINES, linePreviewChars = COLLAPSE_LINE_CHARS } = opts;
  const wrapper = document.createElement("div");
  const content = document.createElement("div");
  const toggle = document.createElement("button");

  // 折叠与否看行数：内容不足 maxLines 行就不折叠（每行过长会再按字符截断预览）
  const lines = (text || "").split("\n");
  if (lines.length <= maxLines) {
    if (isMarkdown) {
      content.innerHTML = renderSimpleMarkdown(text || "");
    } else {
      const pre = document.createElement("pre");
      pre.textContent = text || "";
      content.appendChild(pre);
    }
    wrapper.appendChild(content);
    return { wrapper, toggle: null };
  }

  let expanded = false;
  const shortText =
    lines
      .slice(0, maxLines)
      .map((l) => (l.length > linePreviewChars ? `${l.slice(0, linePreviewChars)}…` : l))
      .join("\n") + "\n...（已折叠）";

  function render() {
    content.innerHTML = "";
    if (isMarkdown && expanded) {
      content.innerHTML = renderSimpleMarkdown(text);
    } else {
      const pre = document.createElement("pre");
      pre.textContent = expanded ? text : shortText;
      content.appendChild(pre);
    }
    toggle.textContent = expanded ? shortLabel : "展开";
  }

  toggle.type = "button";
  toggle.className = "msg-collapse-toggle";
  toggle.addEventListener("click", () => {
    expanded = !expanded;
    render();
  });

  render();
  wrapper.appendChild(content);
  return { wrapper, toggle };
}

// 一键复制按钮：复制本条消息的完整原文（未折叠）。左上角，每条消息都有。
function makeCopyButton(getText) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "msg-copy-btn";
  btn.title = "一键复制本条消息";
  btn.textContent = "复制";
  btn.addEventListener("click", async () => {
    const text = getText();
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
    } catch (err) {
      // 剪贴板 API 不可用（非 secure context）时降级为 execCommand
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
    }
    btn.textContent = "已复制";
    btn.classList.add("copied");
    setTimeout(() => {
      btn.textContent = "复制";
      btn.classList.remove("copied");
    }, 1500);
  });
  return btn;
}

function formatEventLabel(type) {
  const map = {
    user_message: "User",
    reasoning: "Reasoning",
    tool_call: "Action",
    tool_result: "Observation",
    final_answer: "Response",
    sub_agent_task_started: "SubTask Started",
    sub_agent_task_finished: "SubTask Finished",
    sub_agent_task_abort_requested: "SubTask Abort Requested",
    sub_agent_meeting_started: "Meeting Started",
    sub_agent_meeting_message: "Meeting Speech",
    sub_agent_meeting_summary: "Meeting Summary",
    sub_agent_meeting_budget_stop: "Meeting Budget Stop",
    sub_agent_meeting_finished: "Meeting Finished",
    chat_error: "Chat Error",
    pending: "Assistant",
  };
  return map[type] || type;
}

// 工具动作的"一句话描述"：把参数翻译成自然语言，未消费的参数逐行列出。
// 每个模板通过 consumed 标记自己展示过的参数键，避免重复。
const TOOL_ACTIONS = {
  web_search: (a, c) => {
    c.add("query");
    return `搜索「${a.query || ""}」`;
  },
  msms_calc: (a, c) => {
    c.add("smiles");
    return `计算 MS/MS 谱图（SMILES: ${a.smiles || "-"}）`;
  },
  memory: (a, c) => {
    c.add("action");
    c.add("title");
    return `记忆操作：${a.action || "?"}${a.title ? "「" + a.title + "」" : ""}`;
  },
  semantic_memory: (a, c) => {
    c.add("query");
    return `语义记忆检索${a.query ? "「" + a.query + "」" : ""}`;
  },
  file_operation: (a, c) => {
    c.add("operation");
    c.add("path");
    c.add("file_path");
    return `文件操作：${a.operation || "?"} ${a.path || a.file_path || ""}`.trim();
  },
  terminal_binding: (a, c) => {
    c.add("command");
    return `执行命令：${a.command || ""}`;
  },
  agent_dispatch: (a, c) => {
    c.add("agent_name");
    c.add("target_agent");
    return `派发子任务给 ${a.agent_name || a.target_agent || "子智能体"}`;
  },
  toolkit: (a, c) => {
    c.add("skill_name");
    c.add("name");
    return `调用技能「${a.skill_name || a.name || "?"}」`;
  },
};

function formatToolCall(payload) {
  const name = payload.tool_name || "unknown_tool";
  const args = payload.tool_args || {};
  const consumed = new Set();
  const describe = TOOL_ACTIONS[name];
  const main = describe ? describe(args, consumed) : "";
  const rest = Object.entries(args)
    .filter(([k, v]) => !consumed.has(k) && v !== undefined && v !== null && v !== "")
    .map(([k, v]) => `  ${k}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`);
  return [main || `调用工具 ${name}`, ...rest].join("\n");
}

function formatToolResult(payload) {
  const content = String(payload.content || "");
  if (!content.trim()) {
    return "(空结果)";
  }
  // JSON 字符串（工具返回的字典/列表）→ 缩进美化，比原文挤成一坨可读
  try {
    const parsed = JSON.parse(content);
    return JSON.stringify(parsed, null, 2);
  } catch {
    return content;
  }
}

function eventToText(event) {
  const payload = event.payload || {};
  if (event.type === "pending") {
    return "等待中...";
  }
  if (event.type === "tool_call") {
    return formatToolCall(payload);
  }
  if (event.type === "tool_result") {
    return formatToolResult(payload);
  }
  if (event.type === "sub_agent_task_started") {
    return `task=${payload.task_id}\ninvoke=${payload.invoke_id}\nagent=${payload.agent_name}\nstart=${payload.start_time}\nquery=${payload.query}`;
  }
  if (event.type === "sub_agent_task_finished") {
    return `task=${payload.task_id}\ninvoke=${payload.invoke_id}\nagent=${payload.agent_name}\nsuccess=${payload.success}\nstart=${payload.start_time}\nend=${payload.end_time}\nelapsed=${payload.elapsed_sec}s\nerror=${payload.error || ""}`;
  }
  if (event.type === "sub_agent_task_abort_requested") {
    return `task=${payload.task_id}\ninvoke=${payload.invoke_id}\nagent=${payload.agent_name}\nrequested_by=user`;
  }
  if (event.type === "sub_agent_meeting_started") {
    return `meeting=${payload.meeting_name}\ninvoke=${payload.invoke_id}\nrounds=${payload.meeting_rounds}\nmax_steps=${payload.default_max_steps}\nstart=${payload.start_time}\ntopic=${payload.meeting_topic}`;
  }
  if (event.type === "sub_agent_meeting_message") {
    const roundText = payload.rounds_total
      ? `第 ${payload.round}/${payload.rounds_total} 轮`
      : `第 ${payload.round} 轮`;
    const seatText = payload.seat_total
      ? `第 ${payload.seat_index}/${payload.seat_total} 位智能体`
      : `第 ${payload.seat_index} 位智能体`;
    if (payload.speaker_type === "host_opening") {
      return `会议 ${payload.meeting_name} 已开始。${roundText}，接下来是 ${payload.next_speaker || "下一位智能体"}。`;
    }
    if (payload.speaker_type === "host_summary") {
      return `感谢大家的发言，接下来由 ${payload.speaker_name || "main_agent"} 做最终总结。`;
    }
    return `${roundText}，${seatText}。感谢 ${payload.speaker_name || "该智能体"} 的发言，接下来是 ${payload.next_speaker || "下一位智能体"}。`;
  }
  if (event.type === "sub_agent_meeting_budget_stop") {
    return `meeting=${payload.meeting_name}\nround=${payload.round}\nseat=${payload.seat_index}\nspeaker=${payload.speaker_name}\ntoken_ratio=${payload.token_ratio}`;
  }
  if (event.type === "sub_agent_meeting_summary") {
    return payload.content || "";
  }
  if (event.type === "sub_agent_meeting_finished") {
    return `meeting=${payload.meeting_name}\ninvoke=${payload.invoke_id}\nsuccess=${payload.success}\nstart=${payload.start_time}\nend=${payload.end_time}\nelapsed=${payload.elapsed_sec}s\ntoken_budget_stopped=${payload.token_budget_stopped}`;
  }
  if (typeof payload.content === "string") {
    return payload.content;
  }
  if (payload.error) {
    return String(payload.error);
  }
  return JSON.stringify(payload, null, 2);
}

function buildEventCard(event) {
  const card = document.createElement("div");
  card.className = `msg msg-${event.type}`;
  card.dataset.messageId = String(event.messageId || "");

  const head = document.createElement("div");
  head.className = "msg-head";
  const label = document.createElement("strong");
  label.textContent = formatEventLabel(event.type);
  const meta = document.createElement("span");
  meta.textContent = `${event.agent_name || ""} | ${event.timestamp || ""}`;
  // 头布局：[复制] [标签] [时间右对齐] [折叠（右上角，仅超长内容）]
  head.appendChild(makeCopyButton(() => eventToText(event)));
  head.appendChild(label);
  head.appendChild(meta);

  const isMarkdown = event.type === "final_answer" || event.type === "reasoning" || event.type === "sub_agent_meeting_summary";
  const isUserMessage = event.type === "user_message";
  const { wrapper: body, toggle } = makeCollapsibleContent(
    eventToText(event), isMarkdown,
    { maxLines: isUserMessage ? USER_MSG_COLLAPSE_LINES : COLLAPSE_LINES },
    isUserMessage ? "缩短" : "收起",
  );

  card.appendChild(head);
  card.appendChild(body);
  if (toggle) head.appendChild(toggle);
  return card;
}

function shouldRenderEventCard(event) {
  // 思考过程开关：开 = 显示全部过程（思考、工具调用、子 agent 等）；
  // 关 = 只留下输入输出（用户问题、模型回答、等待气泡、错误提示、会议结论）
  if (state.showReasoning) {
    return true;
  }
  return new Set([
    "user_message",
    "final_answer",
    "pending",
    "chat_error",
    "sub_agent_meeting_summary",
  ]).has(event.type);
}

// 一轮问答 = 一个 .msg-group：问题卡片吸顶在组内，正在看哪组回复，哪组的问题显示
function buildTurnGroup(card) {
  const group = document.createElement("div");
  group.className = "msg-group";
  card.classList.add("msg-group-header");
  group.appendChild(card);
  return group;
}

function renderChatView() {
  dom.chatFeed.innerHTML = "";
  const source = state.currentView.mode === "main"
    ? state.mainEvents
    : (state.taskEvents[state.currentView.invokeId] || []);

  let currentGroup = null;
  for (const event of source) {
    if (!shouldRenderEventCard(event)) {
      continue;
    }
    const card = buildEventCard(event);
    if (event.type === "user_message") {
      currentGroup = buildTurnGroup(card);
      dom.chatFeed.appendChild(currentGroup);
    } else if (currentGroup) {
      currentGroup.appendChild(card);
    } else {
      dom.chatFeed.appendChild(card);
    }
  }
  state.currentMainGroup = currentGroup;
  autoScrollToBottom();
}

function appendToCurrentViewIfNeeded(targetMode, targetInvokeId, event) {
  if (state.currentView.mode !== targetMode) {
    return;
  }
  if (targetMode === "task" && state.currentView.invokeId !== targetInvokeId) {
    return;
  }
  if (!shouldRenderEventCard(event)) {
    return;
  }
  const card = buildEventCard(event);
  if (event.type === "user_message") {
    state.currentMainGroup = buildTurnGroup(card);
    dom.chatFeed.appendChild(state.currentMainGroup);
  } else if (targetMode === "main" && state.currentMainGroup) {
    state.currentMainGroup.appendChild(card);
  } else {
    dom.chatFeed.appendChild(card);
  }
  autoScrollToBottom();
}

function addMainEvent(event) {
  const nextEvent = { ...event, messageId: `${event.seq || Date.now()}_${Math.random()}` };
  state.mainEvents.push(nextEvent);
  appendToCurrentViewIfNeeded("main", null, nextEvent);
}

function addTaskEvent(invokeId, event) {
  if (!invokeId) {
    return;
  }
  if (!state.taskEvents[invokeId]) {
    state.taskEvents[invokeId] = [];
  }
  const nextEvent = { ...event, messageId: `${event.seq || Date.now()}_${Math.random()}` };
  state.taskEvents[invokeId].push(nextEvent);
  appendToCurrentViewIfNeeded("task", invokeId, nextEvent);
}

function removePendingMainMessage() {
  if (!state.pendingMainMessageId) {
    return;
  }
  state.mainEvents = state.mainEvents.filter((item) => item.messageId !== state.pendingMainMessageId);
  state.pendingMainMessageId = null;
  if (state.currentView.mode === "main") {
    renderChatView();
  }
}

function addPendingMainMessage() {
  removePendingMainMessage();
  const now = new Date();
  const pad = (value) => String(value).padStart(2, "0");
  const timestamp = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`;
  const pending = {
    type: "pending",
    agent_name: "main_agent",
    timestamp,
    payload: { content: state.pendingText || "等待中..." },
    messageId: `pending_${Date.now()}`,
  };
  state.pendingMainMessageId = pending.messageId;
  state.mainEvents.push(pending);
  appendToCurrentViewIfNeeded("main", null, pending);
}

function shouldSendToMainChat(event) {
  if (event.type === "assistant_message") {
    return false;
  }
  if (new Set([
    "sub_agent_meeting_started",
    "sub_agent_meeting_message",
    "sub_agent_meeting_summary",
    "sub_agent_meeting_budget_stop",
    "sub_agent_meeting_finished",
  ]).has(event.type)) {
    return false;
  }
  if (event.agent_name !== "main_agent" && event.type !== "user_message" && event.type !== "chat_error") {
    return false;
  }
  return new Set(["user_message", "tool_call", "tool_result", "final_answer", "chat_error", "pending"]).has(event.type);
}

function shouldSendToTaskChat(event) {
  return new Set([
    "reasoning",
    "tool_call",
    "tool_result",
    "final_answer",
    "chat_error",
    "sub_agent_task_started",
    "sub_agent_task_finished",
    "sub_agent_task_abort_requested",
    "sub_agent_meeting_started",
    "sub_agent_meeting_message",
    "sub_agent_meeting_summary",
    "sub_agent_meeting_budget_stop",
    "sub_agent_meeting_finished",
  ]).has(event.type);
}

function eventAffectsCurrentPending(event) {
  if (!state.running || !event || event.type === "pending") {
    return false;
  }

  const invokeId = event && event.payload ? event.payload.invoke_id : null;
  if (state.currentView.mode === "task") {
    return invokeId && invokeId === state.currentView.invokeId;
  }

  return event.agent_name === "main_agent" || event.type === "user_message" || event.type === "chat_error";
}

function updateRuntimeStatusFromEvent(event) {
  const agentName = event && event.agent_name ? event.agent_name : "";
  if (!agentName || agentName === "user" || agentName === "system") {
    return;
  }

  const payload = event.payload || {};
  const invokeId = payload.invoke_id;
  const statusKey = agentName === "main_agent" ? "main_agent" : invokeId;
  if (!statusKey) {
    return;
  }

  const status = state.agentRuntimeStatus[statusKey] || {};
  if (status.finished) {
    state.agentRuntimeStatus[statusKey] = status;
    updateRuntimeStatusBar();
    return;
  }

  if (event.type === "step_started") {
    if (Number.isInteger(payload.step)) {
      status.current_step = payload.step;
    }
    if (Number.isInteger(payload.max_steps)) {
      status.max_steps = payload.max_steps;
    }
  }

  if (event.type === "token_usage") {
    if (Number.isInteger(payload.total_tokens)) {
      status.total_tokens = payload.total_tokens;
    }
    if (Number.isInteger(payload.max_model_len)) {
      status.max_model_len = payload.max_model_len;
    }
  }

  if ((event.type === "sub_agent_task_finished" || event.type === "sub_agent_meeting_finished") && invokeId) {
    status.finished = true;
  }

  state.agentRuntimeStatus[statusKey] = status;
  updateRuntimeStatusBar();
}

function applyCompressedSession(assistantPrompt, timestamp) {
  state.mainEvents = [];
  state.taskEvents = {};
  state.pendingMainMessageId = null;
  state.mainAbortPending = false;
  state.running = false;
  state.agentRuntimeStatus = { main_agent: {} };
  state.compressing = false;
  clearPendingTimer();

  dom.chatInput.value = "";
  // 压缩会话清空输入框，对应的草稿一并清掉，避免后续恢复出旧内容
  if (state.sessionId) {
    state.drafts[state.sessionId] = "";
    persistDrafts();
  }
  setView("main");

  if (assistantPrompt) {
    addMainEvent({
      type: "final_answer",
      agent_name: "main_agent",
      timestamp: timestamp || new Date().toLocaleString(),
      payload: { content: assistantPrompt },
      seq: Date.now(),
    });
  } else {
    renderChatView();
  }

  updateRuntimeStatusBar();
  updateSendButtonState();
  updateSidebarTaskBadge();
}

function reduceEvent(event, options = {}) {
  const live = !!options.live;

  if (!event || typeof event !== "object") {
    return;
  }

  if (event.type === "session_closed") {
    if (live) {
      openViewer("会话已关闭", "当前运行态会话已经关闭，请从历史会话重新加载，或新建对话。");
      clearActiveSessionState();
      refreshHistory();
    }
    return;
  }

  if (event.type === "assistant_message" || event.type === "bootstrap_user_prompt" || event.type === "session_created") {
    return;
  }

  if (event.type === "session_compressed") {
    const payload = event.payload || {};
    applyCompressedSession(payload.assistant_prompt || "", event.timestamp);
    if (live) {
      refreshHistory();
    }
    return;
  }

  updateRuntimeStatusFromEvent(event);

  if (event.type === "chat_turn_finished") {
    if (live) {
      state.mainAbortPending = false;
      state.pendingText = null;
      removePendingMainMessage();
      clearPendingTimer();
      setRunning(false);
      refreshHistory();
    }
    return;
  }

  // 思考过程直接显示在等待气泡里，替代单独的 Reasoning 卡片
  if (live && event.type === "reasoning" && event.agent_name === "main_agent") {
    const content = String((event.payload || {}).content || "").trim();
    state.pendingText = state.showReasoning
      ? (content.length > 300 ? content.slice(0, 300) + "…" : content)
      : "思考中...";
    addPendingMainMessage();
    return;
  }

  if (live && eventAffectsCurrentPending(event)) {
    removePendingMainMessage();
    schedulePendingBubble();
  }

  if (live && event.type === "user_message") {
    refreshHistory();
  }

  const invokeId = event && event.payload ? event.payload.invoke_id : null;
  const isTaskLifecycleEvent = new Set([
    "sub_agent_task_started",
    "sub_agent_task_finished",
    "sub_agent_task_abort_requested",
  ]).has(event.type);
  const isMeetingEvent = new Set([
    "sub_agent_meeting_started",
    "sub_agent_meeting_message",
    "sub_agent_meeting_summary",
    "sub_agent_meeting_budget_stop",
    "sub_agent_meeting_finished",
  ]).has(event.type);
  const fromSubAgent = event.agent_name && event.agent_name !== "main_agent" && event.agent_name !== "user" && event.agent_name !== "system";

  if (invokeId && (fromSubAgent || isTaskLifecycleEvent || isMeetingEvent)) {
    if (event.type === "sub_agent_task_started") {
      state.pendingText = `子任务运行中: ${event.agent_name || "子智能体"}`;
      if (live && state.currentView.mode === "main") {
        removePendingMainMessage();
        schedulePendingBubble();
      }
    } else if (event.type === "sub_agent_task_finished") {
      state.pendingText = null;
      if (live && state.running && state.currentView.mode === "main") {
        removePendingMainMessage();
        schedulePendingBubble();
      }
    }
    if (shouldSendToTaskChat(event)) {
      addTaskEvent(invokeId, event);
      renderTasks();
    }
    if (live && (event.type === "sub_agent_task_started" || event.type === "sub_agent_task_finished" || event.type === "sub_agent_task_abort_requested" || event.type === "sub_agent_meeting_started" || event.type === "sub_agent_meeting_finished")) {
      refreshTasks();
    }
    return;
  }

  if (shouldSendToMainChat(event)) {
    if (live && event.type === "final_answer") {
      removePendingMainMessage();
    }
    addMainEvent(event);
  }
}

function rebuildViewsFromEvents(events) {
  state.mainEvents = [];
  state.taskEvents = {};
  state.pendingMainMessageId = null;
  clearPendingTimer();

  for (const event of events || []) {
    reduceEvent(event, { live: false });
  }
}

function clearActiveSessionState() {
  if (state.eventSource) {
    state.eventSource.close();
    state.eventSource = null;
  }
  clearPendingTimer();
  state.sessionId = null;
  state.sessionMeta = null;
  state.lastSeq = 0;
  state.agents = [];
  state.tasks = [];
  state.mainEvents = [];
  state.taskEvents = {};
  state.pendingMainMessageId = null;
  state.agentRuntimeStatus = {};
  state.abortingInvokeIds = new Set();
  state.mainAbortPending = false;
  state.compressing = false;
  state.running = false;
  dom.chatFeed.innerHTML = "";
  dom.chatInput.value = "";
  setSessionIndicator("未选择会话");
  setView("main");
  renderAgents();
  renderTasks();
  updateRuntimeStatusBar();
  updateSendButtonState();
  updateSidebarTaskBadge();
}

async function refreshHistory() {
  const res = await fetch("/api/history");
  if (!res.ok) {
    return;
  }
  const data = await res.json();
  state.historySessions = data.sessions || [];
  renderHistory();
}

const MEMORY_CATEGORY_LABELS = {
  EXPERIENCE: "成功经验",
  FAILURE_CASES: "失败案例",
};

const FIELD_LABELS = {
  molecular_formula: "分子式",
  mother_core: "母核",
  substituent_count: "取代基数量",
  substituent_position: "取代基位置",
  smiles: "SMILES",
};

function confidenceClass(value) {
  if (value === null || value === undefined) {
    return "conf-none";
  }
  if (value >= 0.9) {
    return "conf-high";
  }
  if (value >= 0.8) {
    return "conf-mid";
  }
  return "conf-low";
}

function formatConfidence(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) {
    return "?";
  }
  return n.toFixed(2);
}

function formatMemoryTime(ts) {
  if (!ts) {
    return "";
  }
  const d = new Date(ts * 1000);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

async function loadMemory() {
  const res = await fetch("/api/memory");
  if (!res.ok) {
    return;
  }
  const data = await res.json();
  state.memory = data;
  renderMemory();
}

function renderMemory() {
  if (!dom.memoryList) {
    return;
  }
  dom.memoryList.innerHTML = "";
  const categories = (state.memory && state.memory.categories) || [];
  const total = (state.memory && state.memory.total) || 0;
  dom.memoryCount.textContent = total ? `（${total}）` : "";

  if (!categories.length) {
    dom.memoryList.textContent = "无记忆数据";
    return;
  }

  for (const group of categories) {
    // 组头：可点击折叠（默认收起，展开才显示条目）
    const head = document.createElement("button");
    head.type = "button";
    head.className = "memory-group-head";
    head.setAttribute("aria-expanded", "false");
    head.innerHTML =
      `<span class="memory-group-arrow">▸</span>` +
      `${MEMORY_CATEGORY_LABELS[group.category] || group.category}（${group.count}）`;
    dom.memoryList.appendChild(head);

    const body = document.createElement("div");
    body.className = "memory-group-body hidden";
    head.addEventListener("click", () => {
      const open = body.classList.toggle("hidden") === false;
      head.setAttribute("aria-expanded", String(open));
      head.querySelector(".memory-group-arrow").textContent = open ? "▾" : "▸";
    });
    dom.memoryList.appendChild(body);

    if (!group.cards.length) {
      const empty = document.createElement("div");
      empty.className = "memory-empty";
      empty.textContent = "无卡片";
      body.appendChild(empty);
      continue;
    }

    // 组内按引用次数（used_count）降序排列
    const cards = [...group.cards].sort(
      (a, b) => (b.used_count || 0) - (a.used_count || 0)
    );

    for (const card of cards) {
      const item = document.createElement("div");
      item.className = "memory-item";

      const title = document.createElement("div");
      title.className = "memory-title";
      const badge = document.createElement("span");
      badge.className = `conf-badge ${confidenceClass(card.confidence)}`;
      badge.textContent = `置信度 ${formatConfidence(card.confidence)}`;
      title.appendChild(badge);
      if (card.confidence >= 0.9) {
        const gold = document.createElement("span");
        gold.className = "conf-badge conf-gold";
        gold.textContent = "★ 已验证";
        title.appendChild(gold);
      }
      if (card.field) {
        const tag = document.createElement("span");
        tag.className = "field-tag";
        tag.textContent = `字段: ${FIELD_LABELS[card.field] || card.field}`;
        title.appendChild(tag);
      }
      title.appendChild(document.createTextNode(card.name));
      item.appendChild(title);

      const meta = document.createElement("div");
      meta.className = "memory-meta";
      const parts = [];
      if (card.layer) {
        parts.push(`层级: ${card.layer}`);
      }
      parts.push(`复用: ${card.used_count || 0} 次`);
      if (card.last_used) {
        parts.push(`最近使用: ${formatMemoryTime(card.last_used)}`);
      }
      if (card.created_at) {
        parts.push(`创建: ${formatMemoryTime(card.created_at)}`);
      }
      meta.textContent = parts.join(" · ");
      item.appendChild(meta);

      // 详情区：点击条目展开（scope + 完整正文），再点收起
      const detail = document.createElement("div");
      detail.className = "memory-detail";
      detail.hidden = true;
      if (card.scope) {
        const scope = document.createElement("div");
        scope.className = "memory-scope";
        scope.textContent = card.scope;
        detail.appendChild(scope);
      }
      if (card.content) {
        const content = document.createElement("div");
        content.className = "memory-content";
        content.textContent = card.content;
        detail.appendChild(content);
      } else if (card.summary) {
        const summary = document.createElement("div");
        summary.className = "memory-summary";
        summary.textContent = card.summary;
        detail.appendChild(summary);
      }
      item.appendChild(detail);
      item.addEventListener("click", () => {
        const willOpen = detail.hidden;
        detail.hidden = !willOpen;
        item.classList.toggle("open", willOpen);
      });

      body.appendChild(item);
    }
  }
}

function syncSessionIndicator() {
  if (!state.sessionMeta) {
    setSessionIndicator("未选择会话");
    return;
  }
  const title = state.sessionMeta.title || state.sessionMeta.session_id;
  setSessionIndicator(`当前会话：${title}`);
}

function hydrateSession(data) {
  state.sessionId = data.session_id;
  state.sessionMeta = {
    session_id: data.session_id,
    title: data.title,
    created_at: data.created_at,
    updated_at: data.updated_at,
    workspace: data.workspace,
    memory: data.memory,
    result_dir: data.result_dir,
    selected_agent_names: data.selected_agent_names || [],
    workspace_mode: data.workspace_mode,
    memory_mode: data.memory_mode,
  };
  state.lastSeq = Number.isInteger(data.event_seq) ? data.event_seq : 0;
  state.agents = data.agents || [];
  state.tasks = data.tasks || [];
  state.agentRuntimeStatus = data.runtime_status || {};
  state.abortingInvokeIds = new Set();
  state.mainAbortPending = false;
  state.compressing = false;
  // 恢复该会话的真实运行状态：切回正在跑任务的会话时保持"运行中"，
  // 而不是无条件解锁（否则发送会被后端拒绝且无提示，体感像"锁住"）
  state.running = !!data.chat_running;

  rebuildViewsFromEvents(data.events || []);
  syncSessionIndicator();
  renderAgents();
  renderTasks();
  setView("main");
  updateRuntimeStatusBar();
  updateSendButtonState();
  updateSidebarTaskBadge();
  connectEvents();
  renderHistory();
  // 进入会话后恢复它自己的输入草稿（切换会话前已保存）
  restoreDraft();
}

async function closeRuntimeSessionIfNeeded() {
  if (!state.sessionId) {
    return true;
  }
  const currentId = state.sessionId;
  const wasRunning = state.running;
  if (state.eventSource) {
    state.eventSource.close();
    state.eventSource = null;
  }
  // 运行中的会话不销毁也不拦截切换：任务在后台线程继续跑（与 DeepSeek 网页一致），
  // 切回时从 history/内存恢复实时快照（chat_running=true 由 hydrateSession 恢复）。
  // 等任务结束、会话不再运行时切走，才走 DELETE 释放内存。
  if (wasRunning) {
    return true;
  }
  const res = await fetch(`/api/session/${encodeURIComponent(currentId)}`, { method: "DELETE" });
  if (!res.ok) {
    const detail = await readErrorText(res);
    openViewer("关闭当前会话失败", detail);
    return false;
  }
  clearActiveSessionState();
  return true;
}

async function createSession(payload = null) {
  const canProceed = await closeRuntimeSessionIfNeeded();
  if (!canProceed) {
    return;
  }

  // 切换会话前保存当前会话的输入草稿（照搬 DeepSeek，切走不丢）
  saveCurrentDraft();

  setSessionIndicator("创建中...");
  const mySeq = ++sessionLoadSeq;
  const options = { method: "POST" };
  if (payload) {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(payload);
  }

  const res = await fetch("/api/session", options);
  if (!res.ok) {
    const detail = await readErrorText(res);
    setSessionIndicator("创建失败");
    openViewer("会话创建失败", detail);
    return;
  }

  const data = await res.json();
  if (mySeq !== sessionLoadSeq) {
    return; // 已有更新的会话切换，丢弃本次结果
  }
  hydrateSession(data);
  await refreshHistory();
}

async function loadHistorySession(item) {
  if (!item || !item.session_id) {
    return;
  }
  if (item.session_id === state.sessionId) {
    setSidebarSection("history");
    return;
  }
  if (!item.loadable) {
    openViewer("无法加载历史会话", item.load_error || "该历史会话当前不可加载。");
    return;
  }

  const canProceed = await closeRuntimeSessionIfNeeded();
  if (!canProceed) {
    return;
  }

  // 切换会话前保存当前会话的输入草稿（照搬 DeepSeek，切走不丢）
  saveCurrentDraft();

  setSessionIndicator("加载中...");
  const mySeq = ++sessionLoadSeq;
  const res = await fetch(`/api/history/${encodeURIComponent(item.session_id)}/load`, { method: "POST" });
  if (!res.ok) {
    const detail = await readErrorText(res);
    setSessionIndicator("加载失败");
    openViewer("加载历史会话失败", detail);
    await refreshHistory();
    return;
  }

  const data = await res.json();
  if (mySeq !== sessionLoadSeq) {
    return; // 已有更新的会话切换，丢弃本次结果
  }
  hydrateSession(data);
  await refreshHistory();
}

async function deleteHistorySession(item) {
  if (!item || !item.session_id) {
    return;
  }
  const confirmed = await requestConfirm(`确认删除历史会话 ${item.title || item.session_id} 吗？`, "删除历史会话");
  if (!confirmed) {
    return;
  }

  const res = await fetch(`/api/history/${encodeURIComponent(item.session_id)}`, { method: "DELETE" });
  if (!res.ok) {
    const detail = await readErrorText(res);
    openViewer("删除历史会话失败", detail);
    return;
  }

  // 会话已删除，它的输入草稿一并清掉
  delete state.drafts[item.session_id];
  persistDrafts();

  if (item.session_id === state.sessionId) {
    clearActiveSessionState();
  }
  await refreshHistory();
}

function renderHistory() {
  dom.historyList.innerHTML = "";
  let visibleCount = 0;
  if (!state.historySessions.length) {
    dom.historyList.textContent = "暂无历史会话";
    if (dom.historyCount) dom.historyCount.textContent = "";
    return;
  }

  for (const item of state.historySessions) {
    // 空会话（无任何输入）不显示
    if (isEmptySession(item)) {
      continue;
    }
    visibleCount += 1;
    // 空会话（无任何输入）不显示
    if (isEmptySession(item)) {
      continue;
    }
    const card = document.createElement("div");
    card.className = "history-item";
    if (item.session_id === state.sessionId) {
      card.classList.add("active");
    }
    // 点击卡片任意位置即跳转到该会话（替代原来的"加载"按钮）
    card.addEventListener("click", () => loadHistorySession(item));

    const title = document.createElement("div");
    title.className = "history-title";
    title.innerHTML = `<strong>${item.title || item.session_id}</strong>${item.session_id === state.sessionId ? '<span class="history-badge">当前</span>' : ""}${item.chat_running ? '<span class="history-badge running-badge">运行中</span>' : ""}`;

    const meta = document.createElement("div");
    meta.className = "history-meta";
    meta.textContent = `创建: ${item.created_at || "-"}\n更新: ${item.updated_at || "-"}\n子智能体: ${(item.selected_agent_names || []).join(", ") || "-"}`;

    card.appendChild(title);
    card.appendChild(meta);

    if (item.first_answer_summary) {
      const note = document.createElement("div");
      note.className = "history-meta";
      const summary = item.first_answer_summary.replace(/\s+/g, " ").trim();
      note.textContent = `模型总结: ${summary.length > 120 ? `${summary.slice(0, 120)}…` : summary}`;
      card.appendChild(note);
    }

    if (!item.loadable) {
      const loadError = document.createElement("div");
      loadError.className = "status-note load-error-note";
      loadError.textContent = item.load_error || "当前不可加载";
      card.appendChild(loadError);
    }

    const actions = document.createElement("div");
    actions.className = "history-actions";

    // 删除逻辑不变：确认后删除；阻止冒泡，避免触发卡片的跳转点击
    const deleteBtn = document.createElement("button");
    deleteBtn.type = "button";
    deleteBtn.textContent = "删除";
    deleteBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      deleteHistorySession(item);
    });

    actions.appendChild(deleteBtn);
    card.appendChild(actions);
    dom.historyList.appendChild(card);
  }
  if (dom.historyCount) {
    dom.historyCount.textContent = visibleCount ? `（${visibleCount}）` : "";
  }
}

function renderTasks() {
  dom.taskList.innerHTML = "";
  const runningTasks = (state.tasks || []).filter((task) => {
    const isRunning = (task.success === null || task.success === undefined) && !task.aborted;
    return isRunning;
  });
  if (dom.abortAllTasksBtn) {
    dom.abortAllTasksBtn.disabled = runningTasks.length === 0;
    dom.abortAllTasksBtn.title = runningTasks.length === 0 ? "当前没有可中止的子任务。" : `将中止 ${runningTasks.length} 个运行中的子任务。`;
  }
  if (!state.sessionId) {
    dom.taskList.textContent = "请先创建或加载会话";
    return;
  }
  if (!state.tasks.length) {
    dom.taskList.textContent = "暂无子任务";
    return;
  }

  for (let idx = 0; idx < state.tasks.length; idx += 1) {
    const task = state.tasks[idx];
    const item = document.createElement("div");
    item.className = "task-item";
    // 点整张卡片即可进入任务详情（不限于"查看任务详情"按钮）
    item.addEventListener("click", () => {
      setView("task", task.invoke_id);
    });
    const isMeeting = task.kind === "meeting";
    // 标题：正在干活的 agent（会议则用会议名），不显示晦涩的 task_id
    const agentLabel = isMeeting
      ? (task.display_name || task.meeting_name || "meeting")
      : (task.agent_name || task.task_id);
    const isRunning = (task.success === null || task.success === undefined) && !task.aborted;
    const stateText = isRunning
      ? "运行中"
      : task.aborted
        ? "中止"
        : task.success
          ? "成功"
          : "失败";
    const stateClass = isRunning
      ? "task-state-running"
      : task.aborted
        ? "task-state-aborted"
        : task.success
          ? "task-state-success"
          : "task-state-error";

    const title = document.createElement("div");
    title.className = "task-title";
    title.innerHTML = `<strong>#${idx + 1} ${escapeHtml(String(agentLabel))}</strong>`;

    item.appendChild(title);

    // 简介：这个任务在干什么（任务指令 / 会议主题）
    const queryText = String(isMeeting ? (task.meeting_topic || "") : (task.query || "")).trim();
    if (queryText) {
      const intro = document.createElement("div");
      intro.className = "task-meta";
      const brief = queryText.replace(/\s+/g, " ").trim();
      intro.textContent = brief.length > 160 ? `${brief.slice(0, 160)}…` : brief;
      item.appendChild(intro);
    }

    const meta = document.createElement("div");
    meta.className = "task-meta";
    meta.innerHTML = `<span class="${stateClass}">${stateText}</span><br>创建: ${task.start_time || ""}<br>结束: ${task.end_time || "-"}<br>耗时: ${task.elapsed_sec ?? "-"}s`;

    item.appendChild(meta);

    const actions = document.createElement("div");
    actions.className = "task-actions";

    const detailBtn = document.createElement("button");
    detailBtn.type = "button";
    detailBtn.className = "task-detail-btn";
    detailBtn.textContent = "查看任务详情";
    detailBtn.addEventListener("click", () => {
      setView("task", task.invoke_id);
    });
    actions.appendChild(detailBtn);

    if (isRunning) {
      const abortBtn = document.createElement("button");
      abortBtn.type = "button";
      abortBtn.textContent = "中止";
      const isAborting = state.abortingInvokeIds.has(task.invoke_id);
      abortBtn.disabled = isAborting || !!task.abort_requested;
      if (isAborting || task.abort_requested) {
        abortBtn.textContent = "中止中...";
      }
      abortBtn.addEventListener("click", (event) => {
        event.stopPropagation();  // 点中止不触发卡片进入详情
        abortTask(task);
      });
      actions.appendChild(abortBtn);
    }

    item.appendChild(actions);
    dom.taskList.appendChild(item);
  }
  updateSidebarTaskBadge();
}

async function abortAllTasks() {
  if (!state.sessionId) {
    return;
  }
  const runningTasks = (state.tasks || []).filter((task) => {
    const isRunning = (task.success === null || task.success === undefined) && !task.aborted;
    return isRunning && task.invoke_id;
  });
  if (!runningTasks.length) {
    return;
  }

  const confirmed = await requestConfirm(`确认中止当前全部 ${runningTasks.length} 个运行中的子任务吗？`, "全部中止子任务");
  if (!confirmed) {
    return;
  }

  for (const task of runningTasks) {
    state.abortingInvokeIds.add(task.invoke_id);
  }
  renderTasks();

  const failures = [];
  try {
    for (const task of runningTasks) {
      try {
        const res = await fetch(`/api/session/${encodeURIComponent(state.sessionId)}/tasks/${encodeURIComponent(task.invoke_id)}/abort`, {
          method: "POST",
        });
        if (!res.ok) {
          failures.push(`${task.display_name || task.meeting_name || task.task_id || task.invoke_id}: ${await readErrorText(res)}`);
        }
      } catch (error) {
        failures.push(`${task.display_name || task.meeting_name || task.task_id || task.invoke_id}: ${String(error)}`);
      } finally {
        state.abortingInvokeIds.delete(task.invoke_id);
      }
    }
  } finally {
    await refreshTasks();
  }

  if (failures.length) {
    openViewer("部分中止失败", failures.join("\n\n"));
  }
}

function buildStatusNote(status) {
  if (!status) {
    return "";
  }
  if (status.exists) {
    return `${status.label}: ${status.path}`;
  }
  if (!status.configured) {
    return `${status.label}: 未配置`;
  }
  return `${status.label}: 不可用`;
}

function renderAgents() {
  dom.agentList.innerHTML = "";
  if (!state.sessionId) {
    dom.agentList.textContent = "请先创建或加载会话";
    return;
  }

  for (const agent of state.agents) {
    const item = document.createElement("div");
    item.className = "agent-item";

    const toolsText = (agent.tools || []).join("\n") || "(无)";
    const skillsText = (agent.skills || []).join("\n") || "(无)";

    const title = document.createElement("div");
    title.className = "agent-title";
    title.innerHTML = `<strong>${agent.name}</strong>`;
    item.appendChild(title);

    if (agent.description) {
      const desc = document.createElement("div");
      desc.className = "agent-meta";
      desc.textContent = agent.description;
      item.appendChild(desc);
    }

    const workspaceNote = document.createElement("div");
    workspaceNote.className = `status-note ${agent.workspace_status && !agent.workspace_status.exists ? "status-missing" : ""}`;
    workspaceNote.textContent = buildStatusNote(agent.workspace_status);
    item.appendChild(workspaceNote);

    const memoryNote = document.createElement("div");
    memoryNote.className = `status-note ${agent.memory_status && !agent.memory_status.exists ? "status-missing" : ""}`;
    memoryNote.textContent = buildStatusNote(agent.memory_status);
    item.appendChild(memoryNote);

    const actions = document.createElement("div");
    actions.className = "agent-actions";

    const toolBtn = document.createElement("button");
    toolBtn.type = "button";
    toolBtn.textContent = "TOOLS";
    toolBtn.addEventListener("click", () => openViewer(`${agent.name} TOOLS`, toolsText));

    const skillBtn = document.createElement("button");
    skillBtn.type = "button";
    skillBtn.textContent = "SKILLS";
    skillBtn.addEventListener("click", () => openViewer(`${agent.name} SKILLS`, skillsText));

    actions.appendChild(toolBtn);
    actions.appendChild(skillBtn);

    // WORKSPACE / MEMORY 不可用时不再显示禁用按钮（状态 note 已说明缺失原因）
    if (agent.workspace_status && agent.workspace_status.exists) {
      const wsBtn = document.createElement("button");
      wsBtn.type = "button";
      wsBtn.textContent = "WORKSPACE";
      wsBtn.addEventListener("click", () => showWorkspaceFiles(agent.name));
      actions.appendChild(wsBtn);
    }

    if (agent.memory_status && agent.memory_status.exists) {
      const memBtn = document.createElement("button");
      memBtn.type = "button";
      memBtn.textContent = "MEMORY";
      memBtn.addEventListener("click", () => showMemoryFiles(agent.name));
      actions.appendChild(memBtn);
    }

    item.appendChild(actions);
    dom.agentList.appendChild(item);
  }
}

async function refreshAgents() {
  if (!state.sessionId) {
    renderAgents();
    return;
  }
  const sid = state.sessionId;
  const res = await fetch(`/api/session/${encodeURIComponent(sid)}/agents`);
  if (!res.ok) {
    return;
  }
  const data = await res.json();
  // 响应返回时若已切换会话则丢弃，避免把上一个对话的 agent 渲染进当前任务面板
  if (sid !== state.sessionId) {
    return;
  }
  state.agents = data.agents || [];
  renderAgents();
}

async function refreshTasks() {
  if (!state.sessionId) {
    renderTasks();
    return;
  }
  const sid = state.sessionId;
  const res = await fetch(`/api/session/${encodeURIComponent(sid)}/tasks`);
  if (!res.ok) {
    return;
  }
  const data = await res.json();
  // 响应返回时若已切换会话则丢弃，任务列表只显示当前对话的任务
  if (sid !== state.sessionId) {
    return;
  }
  state.tasks = data.tasks || [];
  renderTasks();
  updateRuntimeStatusBar();
}

function normalizeRelativePath(path) {
  return String(path || "")
    .trim()
    .replace(/\\/g, "/")
    .replace(/^\/+/, "")
    .replace(/\/+$/, "");
}

function collectLevelEntries(paths, prefixParts) {
  const dirs = new Set();
  const files = new Set();

  for (const rawPath of paths || []) {
    const normalized = normalizeRelativePath(rawPath);
    if (!normalized) {
      continue;
    }

    const parts = normalized.split("/").filter(Boolean);
    if (parts.length <= prefixParts.length) {
      continue;
    }

    let matched = true;
    for (let i = 0; i < prefixParts.length; i += 1) {
      if (parts[i] !== prefixParts[i]) {
        matched = false;
        break;
      }
    }
    if (!matched) {
      continue;
    }

    const next = parts[prefixParts.length];
    if (parts.length === prefixParts.length + 1) {
      files.add(next);
    } else {
      dirs.add(next);
    }
  }

  return {
    dirs: Array.from(dirs).sort((a, b) => a.localeCompare(b, "zh-Hans-CN")),
    files: Array.from(files).sort((a, b) => a.localeCompare(b, "zh-Hans-CN")),
  };
}

function openHierarchicalFileBrowser({ rootTitle, paths, emptyText, onOpenFile }) {
  const normalizedPaths = (paths || []).map((path) => normalizeRelativePath(path)).filter(Boolean);
  if (!normalizedPaths.length) {
    openViewer(rootTitle, emptyText || "无文件");
    return;
  }

  function showLevel(prefixParts, onBack = null) {
    const { dirs, files } = collectLevelEntries(normalizedPaths, prefixParts);
    const wrapper = document.createElement("div");
    const ul = document.createElement("ul");

    const currentPathText = prefixParts.length ? `${prefixParts.join("/")}/` : "./";
    const tip = document.createElement("div");
    tip.textContent = `当前位置: ${currentPathText}`;
    wrapper.appendChild(tip);

    for (const dirName of dirs) {
      const li = document.createElement("li");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = `${dirName}/`;
      btn.addEventListener("click", () => {
        const nextPrefix = [...prefixParts, dirName];
        showLevel(nextPrefix, () => showLevel(prefixParts, onBack));
      });
      li.appendChild(btn);
      ul.appendChild(li);
    }

    for (const fileName of files) {
      const li = document.createElement("li");
      const btn = document.createElement("button");
      const filePath = [...prefixParts, fileName].join("/");
      btn.type = "button";
      btn.textContent = fileName;
      btn.addEventListener("click", () => {
        onOpenFile(filePath, () => showLevel(prefixParts, onBack));
      });
      li.appendChild(btn);
      ul.appendChild(li);
    }

    if (!dirs.length && !files.length) {
      const empty = document.createElement("div");
      empty.textContent = "该目录为空";
      wrapper.appendChild(empty);
    } else {
      wrapper.appendChild(ul);
    }

    const title = prefixParts.length ? `${rootTitle} ${prefixParts.join("/")}` : rootTitle;
    if (typeof onBack === "function") {
      openViewerWithBack(title, wrapper, onBack);
    } else {
      openViewer(title, wrapper);
    }
  }

  showLevel([]);
}

async function showWorkspaceFiles(agentName) {
  const res = await fetch(`/api/session/${encodeURIComponent(state.sessionId)}/agents/${encodeURIComponent(agentName)}/workspace-files`);
  if (!res.ok) {
    const detail = await readErrorText(res);
    openViewer(`${agentName} WORKSPACE`, detail || "读取失败");
    return;
  }
  const data = await res.json();
  const files = data.files || [];

  openHierarchicalFileBrowser({
    rootTitle: `${agentName} WORKSPACE`,
    paths: files,
    emptyText: "无文件",
    onOpenFile: async (path, onBack) => {
      const contentRes = await fetch(`/api/session/${encodeURIComponent(state.sessionId)}/agents/${encodeURIComponent(agentName)}/workspace-file-content?path=${encodeURIComponent(path)}`);
      if (!contentRes.ok) {
        const detail = await readErrorText(contentRes);
        openViewerWithBack(`${agentName} WORKSPACE ${path}`, detail || "读取失败", onBack);
        return;
      }
      const contentData = await contentRes.json();
      openViewerWithBack(`${agentName} WORKSPACE ${path}`, contentData.content || "", onBack);
    },
  });
}

async function showMemoryFiles(agentName) {
  const res = await fetch(`/api/session/${encodeURIComponent(state.sessionId)}/agents/${encodeURIComponent(agentName)}/memory-files`);
  if (!res.ok) {
    const detail = await readErrorText(res);
    openViewer(`${agentName} MEMORY`, detail || "不可用");
    return;
  }
  const data = await res.json();
  const grouped = data.files || {};
  const paths = [];
  for (const category of Object.keys(grouped)) {
    for (const name of grouped[category] || []) {
      paths.push(`${category}/${name}`);
    }
  }

  openHierarchicalFileBrowser({
    rootTitle: `${agentName} MEMORY`,
    paths,
    emptyText: "无记忆文件或 memory 未配置",
    onOpenFile: async (memoryPath, onBack) => {
      const [category, ...rest] = memoryPath.split("/");
      const title = rest.join("/");
      if (!category || !title) {
        openViewerWithBack(`${agentName} MEMORY ${memoryPath}`, "路径无效", onBack);
        return;
      }

      const contentRes = await fetch(`/api/session/${encodeURIComponent(state.sessionId)}/agents/${encodeURIComponent(agentName)}/memory-file-content?category=${encodeURIComponent(category)}&title=${encodeURIComponent(title)}`);
      if (!contentRes.ok) {
        const detail = await readErrorText(contentRes);
        openViewerWithBack(`${agentName} MEMORY ${memoryPath}`, detail || "读取失败", onBack);
        return;
      }
      const contentData = await contentRes.json();
      openViewerWithBack(`${agentName} MEMORY ${memoryPath}`, contentData.content || "", onBack);
    },
  });
}

async function abortTask(task) {
  if (!state.sessionId || !task || !task.invoke_id) {
    return;
  }
  const taskLabel = task.display_name || task.meeting_name || task.task_id || task.invoke_id;
  const confirmed = await requestConfirm(`确认中止任务 ${taskLabel} 吗？`, "中止任务确认");
  if (!confirmed) {
    return;
  }

  state.abortingInvokeIds.add(task.invoke_id);
  renderTasks();

  try {
    const res = await fetch(`/api/session/${encodeURIComponent(state.sessionId)}/tasks/${encodeURIComponent(task.invoke_id)}/abort`, {
      method: "POST",
    });
    if (!res.ok) {
      const detail = await readErrorText(res);
      openViewer("中止失败", detail || "请求失败");
      return;
    }
    await refreshTasks();
  } finally {
    state.abortingInvokeIds.delete(task.invoke_id);
    renderTasks();
  }
}

async function abortMainChat() {
  if (!state.sessionId || !state.running || state.mainAbortPending) {
    return;
  }
  const confirmed = await requestConfirm("确认中止当前主智能体任务吗？", "中止主任务确认");
  if (!confirmed) {
    return;
  }

  state.mainAbortPending = true;
  updateSendButtonState();

  let accepted = false;
  try {
    const res = await fetch(`/api/session/${encodeURIComponent(state.sessionId)}/chat/abort`, { method: "POST" });
    if (!res.ok) {
      const detail = await readErrorText(res);
      openViewer("中止失败", detail || "请求失败");
      return;
    }
    accepted = true;
  } finally {
    if (!accepted) {
      state.mainAbortPending = false;
      updateSendButtonState();
    }
  }
}

async function compressSession() {
  if (!state.sessionId || state.running || state.compressing || !canCompressNow()) {
    return;
  }

  state.compressing = true;
  updateSendButtonState();

  try {
    const res = await fetch(`/api/session/${encodeURIComponent(state.sessionId)}/compress`, { method: "POST" });
    if (!res.ok) {
      const detail = await readErrorText(res);
      openViewer("压缩失败", detail || "请求失败");
      return;
    }
    if (!state.eventSource) {
      const data = await res.json();
      if (data && data.assistant_prompt) {
        applyCompressedSession(data.assistant_prompt, new Date().toLocaleString());
      }
    }
  } finally {
    state.compressing = false;
    updateSendButtonState();
  }
}

function connectEvents() {
  if (!state.sessionId) {
    return;
  }
  if (state.eventSource) {
    state.eventSource.close();
  }

  state.eventSource = new EventSource(`/api/session/${encodeURIComponent(state.sessionId)}/events?after_seq=${state.lastSeq}`);
  state.eventSource.onmessage = (msg) => {
    if (!msg.data) {
      return;
    }
    const event = JSON.parse(msg.data);
    state.lastSeq = Math.max(state.lastSeq, event.seq || 0);
    reduceEvent(event, { live: true });
  };
}

async function sendMessage(event) {
  event.preventDefault();
  if (!state.sessionId || state.currentView.mode !== "main") {
    return;
  }

  if (state.running) {
    await abortMainChat();
    return;
  }

  if (isCompressionRequired()) {
    openViewer("需要先压缩", "Token 占比已超过 90%，必须先点击“压缩上下文”再发送。");
    updateSendButtonState();
    return;
  }

  const text = dom.chatInput.value.trim();
  if (!text) {
    updateSendButtonState();
    return;
  }

  setRunning(true);
  dom.chatInput.value = "";
  // 消息已发送，清掉该会话的草稿（照搬 DeepSeek：发送后输入框与草稿都为空）
  if (state.sessionId) {
    state.drafts[state.sessionId] = "";
    persistDrafts();
  }
  updateSendButtonState();
  schedulePendingBubble();

  // 斜杠指令: /skill <skill_name> [agent_name] [问题文本] —— 强制引用 skill，不走 LLM 决策
  // 第二参数只有在是已知 agent 名时才作为 agent_name，其余全部作为问题文本
  const slashMatch = text.match(/^\/skill\s+(\S+)(?:\s+(.*))?$/);
  if (slashMatch) {
    const skillName = slashMatch[1];
    let agentName = "main_agent";
    let question = "";
    const rest = (slashMatch[2] || "").trim();
    const knownAgents = new Set([
      "main_agent",
      ...((state.bootstrap && state.bootstrap.sub_agents) || []).map((a) => a.name),
    ]);
    const firstWord = rest.split(/\s+/)[0] || "";
    if (knownAgents.has(firstWord)) {
      agentName = firstWord;
      question = rest.slice(firstWord.length).trim();
    } else if (rest) {
      question = rest;
    }
    const fullText = question ? `/skill ${skillName} ${question}` : text;
    await invokeSkill(skillName, agentName, fullText, question);
    return;
  }

  const res = await fetch(`/api/session/${encodeURIComponent(state.sessionId)}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message: text }),
  });

  if (!res.ok) {
    state.mainAbortPending = false;
    removePendingMainMessage();
    clearPendingTimer();
    setRunning(false);
    const detail = await readErrorText(res);
    openViewer("发送失败", detail);
  }
}

async function invokeSkill(skillName, agentName, rawText, question) {
  try {
    const res = await fetch(`/api/session/${encodeURIComponent(state.sessionId)}/invoke-skill`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ skill_name: skillName, agent_name: agentName, user_text: rawText }),
    });
    state.mainAbortPending = false;
    removePendingMainMessage();
    clearPendingTimer();
    if (!res.ok) {
      setRunning(false);
      const detail = await readErrorText(res);
      openViewer("Skill 引用失败", detail);
      return;
    }
    const data = await res.json();
    const preview = String(data.result || "").replace(/```/g, "‵‵‵").slice(0, 800);
    openViewer(
      `Skill 已引用: ${data.skill_name}（${data.agent_name}）`,
      preview + (String(data.result || "").length > 800 ? "\n\n…(完整内容见 Action/Observation 记录)" : "")
    );
    // 有附加问题时，让 LLM 基于刚引用的 skill 自动回答
    if (question) {
      setRunning(true);
      schedulePendingBubble();
      const chatRes = await fetch(`/api/session/${encodeURIComponent(state.sessionId)}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: question }),
      });
      if (!chatRes.ok) {
        setRunning(false);
        const detail = await readErrorText(chatRes);
        openViewer("发送问题失败", detail);
      }
    } else {
      setRunning(false);
    }
  } catch (err) {
    state.mainAbortPending = false;
    removePendingMainMessage();
    clearPendingTimer();
    setRunning(false);
    openViewer("Skill 引用失败", String(err));
  }
}

function buildCustomAgentOptions() {
  dom.customAgentOptions.innerHTML = "";
  const subAgents = (state.bootstrap && state.bootstrap.sub_agents) || [];
  if (!subAgents.length) {
    dom.customAgentOptions.textContent = "未读取到子智能体配置";
    return;
  }

  for (const agent of subAgents) {
    const wrapper = document.createElement("label");
    wrapper.className = "agent-option-item inline-checkbox";

    const input = document.createElement("input");
    input.type = "checkbox";
    input.value = agent.name;
    input.checked = !!agent.default_selected;
    input.dataset.defaultSelected = agent.default_selected ? "true" : "false";

    const textWrap = document.createElement("div");
    const name = document.createElement("div");
    name.className = "agent-option-name";
    name.textContent = agent.name;
    const desc = document.createElement("div");
    desc.className = "agent-option-desc";
    desc.textContent = agent.description || "";

    textWrap.appendChild(name);
    textWrap.appendChild(desc);
    wrapper.appendChild(input);
    wrapper.appendChild(textWrap);
    dom.customAgentOptions.appendChild(wrapper);
  }
}

function updateCustomWorkspaceHelp() {
  const defaults = (state.bootstrap && state.bootstrap.defaults) || {};
  const workspaceDefault = defaults.workspace_default || "";
  const autoDisabled = !!defaults.auto_workspace_option_disabled;

  if (workspaceDefault) {
    dom.customWorkspaceHelp.textContent = `默认 WORKSPACE: ${workspaceDefault}。勾选自动模式或保持输入框为空时，会根据当前设置自动选择。`;
  } else {
    dom.customWorkspaceHelp.textContent = "启动时未传入默认 WORKSPACE。留空时会自动使用当前会话结果目录下的 workspace/。";
  }

  dom.customMemoryHelp.textContent = defaults.memory_default
    ? `默认 MEMORY: ${defaults.memory_default}`
    : "未配置默认 MEMORY。留空时会回退到当前 WORKSPACE 下的 memory/。";

  dom.customAutoWorkspace.checked = !!defaults.use_auto_workspace_by_default;
  dom.customAutoWorkspace.disabled = autoDisabled;
}

function resetCustomCreateForm() {
  const defaults = (state.bootstrap && state.bootstrap.defaults) || {};
  for (const checkbox of dom.customAgentOptions.querySelectorAll('input[type="checkbox"]')) {
    checkbox.checked = checkbox.dataset.defaultSelected === "true";
  }
  dom.customWorkspaceInput.value = defaults.workspace_default || "";
  dom.customMemoryInput.value = defaults.memory_default || "";
  updateCustomWorkspaceHelp();
}

function getSelectedAgentNamesFromForm() {
  const values = [];
  for (const checkbox of dom.customAgentOptions.querySelectorAll('input[type="checkbox"]')) {
    if (checkbox.checked) {
      values.push(checkbox.value);
    }
  }
  return values;
}

function buildCustomCreatePayload() {
  const selectedAgentNames = getSelectedAgentNamesFromForm();
  const workspace = dom.customWorkspaceInput.value.trim();
  const memory = dom.customMemoryInput.value.trim();
  const useAutoWorkspace = !!dom.customAutoWorkspace.checked && workspace.length === 0;

  return {
    selected_agent_names: selectedAgentNames,
    workspace: workspace || null,
    memory: memory || null,
    use_auto_workspace: useAutoWorkspace,
  };
}

async function createCustomSession() {
  const payload = buildCustomCreatePayload();
  if (!payload.selected_agent_names.length) {
    openViewer("无法创建会话", "请至少勾选一个子智能体。");
    return;
  }
  await createSession(payload);
}

async function loadBootstrap() {
  const res = await fetch("/api/bootstrap");
  if (!res.ok) {
    const detail = await readErrorText(res);
    openViewer("初始化失败", detail || "无法读取页面初始化信息。");
    return;
  }
  const data = await res.json();
  state.bootstrap = data;
  state.historySessions = data.history_sessions || [];
  buildCustomAgentOptions();
  resetCustomCreateForm();
  renderHistory();
  renderAgents();
  renderTasks();
  loadMemory();
}

function setupSendShortcut() {
  dom.chatInput.addEventListener("input", () => {
    updateSendButtonState();
    saveCurrentDraft();
  });
  dom.chatInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      dom.chatForm.requestSubmit();
    }
  });
}

function setupViewerBack() {
  dom.viewerBackBtn.addEventListener("click", () => {
    const backFn = state.viewerStack.pop();
    if (!backFn) {
      return;
    }
    backFn();
    dom.viewerBackBtn.classList.toggle("hidden", state.viewerStack.length === 0);
  });
}

function setupConfirmDialog() {
  dom.confirmCancelBtn.addEventListener("click", () => resolveConfirm(false));
  dom.confirmOkBtn.addEventListener("click", () => resolveConfirm(true));
  dom.confirmDialog.addEventListener("cancel", (event) => {
    event.preventDefault();
    resolveConfirm(false);
  });
  dom.confirmDialog.addEventListener("close", () => {
    if (typeof state.confirmResolver === "function") {
      const resolver = state.confirmResolver;
      state.confirmResolver = null;
      resolver(false);
    }
  });
}

function setupResizableLayout() {
  const MIN_WIDTH = 320;
  const MAX_WIDTH = 760;

  const onMove = (event) => {
    if (!state.layoutDragging) {
      return;
    }
    const rect = dom.layout.getBoundingClientRect();
    const offset = event.clientX - rect.left;
    const width = Math.max(MIN_WIDTH, Math.min(MAX_WIDTH, offset));
    document.documentElement.style.setProperty("--sidebar-width", `${width}px`);
  };

  const onUp = () => {
    if (!state.layoutDragging) {
      return;
    }
    state.layoutDragging = false;
    document.body.style.userSelect = "";
    window.removeEventListener("mousemove", onMove);
    window.removeEventListener("mouseup", onUp);
  };

  dom.dragDivider.addEventListener("mousedown", (event) => {
    if (window.innerWidth <= 960) {
      return;
    }
    event.preventDefault();
    state.layoutDragging = true;
    document.body.style.userSelect = "none";
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  });
}

function setupSidebarTabs() {
  for (const btn of dom.sidebarTabs) {
    btn.addEventListener("click", () => setSidebarSection(btn.dataset.section));
  }
}

function setupCustomCreatePanel() {
  dom.toggleCreatePanelBtn.addEventListener("click", () => setCustomCreateOpen(!state.customCreateOpen));
  dom.customCreateBtn.addEventListener("click", createCustomSession);
  dom.customCreateResetBtn.addEventListener("click", resetCustomCreateForm);
}

// 新建对话：优先跳转到已有的空会话（没发过第一条消息的，可能写过字——
// 草稿会保留），没有才新建
async function gotoEmptyOrCreate() {
  const sessions = state.historySessions || [];
  const empty = sessions.find((s) => s.session_id !== state.sessionId && isEmptySession(s));
  if (empty) {
    await loadHistorySession(empty);
  } else {
    await createSession();
  }
}

async function setup() {
  dom.newSessionBtn.addEventListener("click", gotoEmptyOrCreate);
  dom.refreshHistoryBtn.addEventListener("click", refreshHistory);
  if (dom.refreshMemoryBtn) {
    dom.refreshMemoryBtn.addEventListener("click", loadMemory);
  }
  if (dom.abortAllTasksBtn) {
    dom.abortAllTasksBtn.addEventListener("click", abortAllTasks);
  }
  dom.chatForm.addEventListener("submit", sendMessage);
  dom.compressBtn.addEventListener("click", compressSession);
  dom.backMainBtn.addEventListener("click", () => setView("main"));

  const reasoningToggle = document.getElementById("toggle-reasoning-btn");
  if (reasoningToggle) {
    reasoningToggle.checked = state.showReasoning;
    reasoningToggle.addEventListener("change", () => {
      state.showReasoning = reasoningToggle.checked;
      localStorage.setItem(REASONING_VISIBLE_KEY, state.showReasoning ? "1" : "0");
      renderChatView();
    });
  }

  setupSendShortcut();
  setupViewerBack();
  setupConfirmDialog();
  setupResizableLayout();
  setupSidebarTabs();
  setupCustomCreatePanel();

  clearActiveSessionState();
  setSidebarSection("history");
  setCustomCreateOpen(false);
  updateSendButtonState();
  await loadBootstrap();

  // 扫描所有历史会话：空会话（无任何输入）不显示在列表，但复用一个作为
  // "新建对话"的落点；一个都没有则新建会话，避免空会话越积越多
  await refreshHistory();
  const sessions = state.historySessions || [];
  const reused = sessions.find(isEmptySession) || null;
  if (reused) {
    await loadHistorySession(reused);
  } else {
    await createSession();
  }
  renderHistory();
}

setup();
