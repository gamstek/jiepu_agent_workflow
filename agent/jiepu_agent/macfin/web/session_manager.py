import json
import os
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from macfin.agents import MainAgent, SubAgent
from macfin.agents.base_agent import AgentInterruptedError
from macfin.utils import load_config

from main_multi_agent import (
    BOOTSTRAP_USER_PROMPT,
    _build_bootstrap_system_prompt,
    _load_sub_agent_specs,
    _resolve_path,
    build_multi_agent,
)


def _now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _safe_copy_dict(value: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    return dict(value or {})


@dataclass
class SessionState:
    session_id: str
    main_agent: MainAgent
    sub_agents: Dict[str, SubAgent]
    messages: List[Dict[str, str]]
    created_at: str
    updated_at: str
    title: str
    max_steps: int
    orchestrator_hint: str
    selected_agent_names: List[str]
    config_path: str
    system_prompt: str
    workspace: str
    memory: Optional[str]
    result_dir: str
    sub_agent_spec_path: str
    workspace_mode: str
    memory_mode: str
    history_session_dir: str
    sandbox: bool = False
    events: List[Dict[str, Any]] = field(default_factory=list)
    event_seq: int = 0
    invocations: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    invocation_order: List[str] = field(default_factory=list)
    task_read_state: Dict[str, bool] = field(default_factory=dict)
    runtime_status: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    lock: threading.RLock = field(default_factory=threading.RLock)
    chat_running: bool = False
    chat_abort_requested: bool = False


class SessionManager:
    SNAPSHOT_VERSION = 1
    def __init__(
        self,
        *,
        config_path: str,
        system_prompt: str,
        workspace: Optional[str],
        memory: Optional[str],
        result_dir: str,
        history_dir: str,
        max_steps: int,
        verbose: bool,
        max_print_chars: int,
        sub_agent_spec_path: str,
    ):
        project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

        self.project_root = project_root
        self.config_path = _resolve_path(project_root, config_path)
        self.system_prompt = system_prompt
        self.startup_workspace_default = _resolve_path(project_root, workspace) if workspace else None
        self.startup_memory_default = _resolve_path(project_root, memory) if memory else None
        self.result_dir = _resolve_path(project_root, result_dir)
        self.history_dir = _resolve_path(project_root, history_dir)
        self.max_steps = max_steps
        self.verbose = verbose
        self.max_print_chars = max_print_chars
        self.sub_agent_spec_path = _resolve_path(project_root, sub_agent_spec_path)

        os.makedirs(self.result_dir, exist_ok=True)
        os.makedirs(self.history_dir, exist_ok=True)

        self.sessions: Dict[str, SessionState] = {}
        self.sessions_lock = threading.RLock()

    def _normalize_specs(self, selected_names: Optional[List[str]] = None) -> List[Dict[str, object]]:
        specs = _load_sub_agent_specs(self.project_root, self.sub_agent_spec_path)
        if selected_names is None:
            return specs

        selected = [str(name or "").strip() for name in selected_names if str(name or "").strip()]
        if not selected:
            raise ValueError("At least one sub-agent must be selected.")

        spec_map = {str(spec["name"]): spec for spec in specs}
        missing = [name for name in selected if name not in spec_map]
        if missing:
            raise ValueError(f"Selected sub-agents not found in spec file: {', '.join(missing)}")

        return [spec_map[name] for name in selected]

    def _default_selected_agent_names(self, specs: List[Dict[str, object]]) -> List[str]:
        if any(spec.get("default") is not None for spec in specs):
            selected = [str(spec["name"]) for spec in specs if bool(spec.get("default"))]
            if selected:
                return selected
        return [str(spec["name"]) for spec in specs]

    def _selected_agent_names_from_request(self, requested: Optional[List[str]]) -> List[str]:
        specs = self._normalize_specs()
        if requested is None:
            return self._default_selected_agent_names(specs)
        return [str(spec["name"]) for spec in self._normalize_specs(requested)]

    def _build_sub_agent_options(self) -> List[Dict[str, Any]]:
        specs = self._normalize_specs()
        default_selected = set(self._default_selected_agent_names(specs))
        return [
            {
                "name": str(spec["name"]),
                "description": str(spec["description"]),
                "default_selected": str(spec["name"]) in default_selected,
            }
            for spec in specs
        ]

    def _build_startup_defaults(self) -> Dict[str, Any]:
        return {
            "workspace_default": self.startup_workspace_default or "",
            "memory_default": self.startup_memory_default or "",
            "use_auto_workspace_by_default": self.startup_workspace_default is None,
            "auto_workspace_option_disabled": self.startup_workspace_default is None,
        }

    def get_bootstrap_payload(self) -> Dict[str, Any]:
        return {
            "defaults": self._build_startup_defaults(),
            "sub_agents": self._build_sub_agent_options(),
            "history_sessions": self.list_history_sessions(),
        }

    def _resolve_session_paths(
        self,
        *,
        workspace_text: Optional[str],
        memory_text: Optional[str],
        use_auto_workspace: bool,
        result_dir: Optional[str] = None,
    ) -> Dict[str, str]:
        run_id = datetime.now().strftime("run_%Y%m%d_%H%M%S_%f")
        resolved_result_dir = result_dir or os.path.join(self.result_dir, f"web_{run_id}")

        workspace_mode = "default"
        explicit_workspace = str(workspace_text or "").strip()
        if explicit_workspace:
            resolved_workspace = _resolve_path(self.project_root, explicit_workspace)
            workspace_mode = "explicit"
        elif use_auto_workspace or self.startup_workspace_default is None:
            resolved_workspace = os.path.join(resolved_result_dir, "workspace")
            workspace_mode = "auto"
        else:
            resolved_workspace = self.startup_workspace_default

        memory_mode = "default"
        explicit_memory = str(memory_text or "").strip()
        if explicit_memory:
            resolved_memory = _resolve_path(self.project_root, explicit_memory)
            memory_mode = "explicit"
        elif self.startup_memory_default:
            resolved_memory = self.startup_memory_default
        else:
            resolved_memory = os.path.join(resolved_workspace, "memory")
            memory_mode = "auto"

        os.makedirs(resolved_result_dir, exist_ok=True)
        os.makedirs(resolved_workspace, exist_ok=True)
        if resolved_memory:
            os.makedirs(resolved_memory, exist_ok=True)

        return {
            "result_dir": resolved_result_dir,
            "workspace": resolved_workspace,
            "memory": resolved_memory,
            "workspace_mode": workspace_mode,
            "memory_mode": memory_mode,
        }

    def _history_session_dir(self, session_id: str) -> str:
        return os.path.join(self.history_dir, str(session_id))

    def _history_state_file(self, session_id: str) -> str:
        return os.path.join(self._history_session_dir(session_id), "session.json")

    def _history_summary_file(self, session_id: str) -> str:
        return os.path.join(self._history_session_dir(session_id), "summary.json")

    def _write_json_file(self, path: str, payload: Dict[str, Any]):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp_path = f"{path}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as fp:
            json.dump(payload, fp, ensure_ascii=False, indent=2)
        os.replace(tmp_path, path)

    def _read_json_file(self, path: str) -> Dict[str, Any]:
        with open(path, "r", encoding="utf-8") as fp:
            data = json.load(fp)
        if not isinstance(data, dict):
            raise ValueError(f"Invalid history file: {path}")
        return data

    def _first_real_user_message(self, session: SessionState) -> str:
        for event in session.events:
            if str(event.get("type") or "") != "user_message":
                continue
            payload = event.get("payload") or {}
            content = str(payload.get("content") or "").strip()
            if content:
                return content
        return ""

    def _build_session_title(self, created_at: str, first_user_message: str) -> str:
        preview = first_user_message.strip().replace("\n", " ")
        if preview:
            preview = preview[:24]
            return f"{created_at} | {preview}"
        return created_at

    def _expected_session_title(self, summary: Dict[str, Any]) -> str:
        """标题优先取模型第一次实质回答（会话总结），没有实质回答时退回用户要求。"""
        created = str(summary.get("created_at") or "")
        answer = str(summary.get("first_answer_summary") or "").strip()
        if answer:
            return self._build_session_title(created, answer)
        requirement = str(summary.get("first_user_message") or "").strip()
        if requirement:
            return self._build_session_title(created, requirement)
        return created

    def _first_real_answer_text(self, session: SessionState) -> str:
        for event in session.events:
            if str(event.get("type") or "") != "final_answer":
                continue
            payload = event.get("payload") or {}
            text = str(payload.get("content") or "").strip()
            if (text
                    and not self._looks_like_opening_greeting(text)
                    and not self._looks_like_degenerate_answer(text)):
                return text
        return ""

    def _refresh_session_title(self, session: SessionState):
        # 模型给出实质回答后标题改显示回答摘要；未回答时显示用户要求
        answer = self._first_real_answer_text(session)
        if answer:
            session.title = self._build_session_title(session.created_at, answer)
            return
        first_user_message = self._first_real_user_message(session)
        session.title = self._build_session_title(session.created_at, first_user_message)

    def _copy_runtime_status(self, runtime_status: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        return {key: dict(value) for key, value in (runtime_status or {}).items()}

    def _build_dir_status(self, path: Optional[str], label: str) -> Dict[str, Any]:
        normalized = str(path or "").strip()
        if not normalized:
            return {
                "configured": False,
                "exists": False,
                "path": "",
                "label": label,
                "error": f"{label} 未配置。",
            }

        exists = os.path.isdir(normalized)
        return {
            "configured": True,
            "exists": exists,
            "path": normalized,
            "label": label,
            "error": "" if exists else f"{label} 目录不存在：{normalized}",
        }

    def _ensure_dir_available(self, path: Optional[str], label: str) -> str:
        status = self._build_dir_status(path, label)
        if not status["configured"]:
            raise ValueError(status["error"])
        if not status["exists"]:
            raise FileNotFoundError(status["error"])
        return str(status["path"])

    def _update_runtime_status(
        self,
        session: SessionState,
        *,
        event_type: str,
        agent_name: str,
        payload: Dict[str, Any],
    ):
        if not agent_name or agent_name in {"user", "system"}:
            return

        invoke_id = str(payload.get("invoke_id") or "")
        if agent_name == "main_agent":
            status_key = "main_agent"
        elif invoke_id:
            status_key = invoke_id
        else:
            return

        status = session.runtime_status.get(status_key, {})
        if status.get("finished"):
            session.runtime_status[status_key] = status
            return

        if event_type == "step_started":
            if isinstance(payload.get("step"), int):
                status["current_step"] = int(payload["step"])
            if isinstance(payload.get("max_steps"), int):
                status["max_steps"] = int(payload["max_steps"])

        if event_type == "token_usage":
            if isinstance(payload.get("total_tokens"), int):
                status["total_tokens"] = int(payload["total_tokens"])
            if isinstance(payload.get("max_model_len"), int):
                status["max_model_len"] = int(payload["max_model_len"])

        if event_type in {"sub_agent_task_finished", "sub_agent_meeting_finished"} and invoke_id:
            status["finished"] = True

        session.runtime_status[status_key] = status

    def _push_event(self, session: SessionState, event: Dict[str, Any], persist: bool = True):
        with session.lock:
            session.event_seq += 1
            payload = dict(event)
            payload.setdefault("timestamp", _now_text())
            payload["seq"] = session.event_seq
            session.events.append(payload)
            session.updated_at = str(payload["timestamp"])
            if payload.get("type") in {"user_message", "final_answer"}:
                self._refresh_session_title(session)

        if persist:
            self._persist_session(session)

    def _attach_listeners(self, session: SessionState):
        def _listener(event: Dict[str, Any]):
            event_type = str(event.get("type") or "unknown")
            if event_type in {"log", "invoke_started"}:
                return

            payload = dict(event.get("payload") or {})
            agent_name = str(event.get("agent_name") or "unknown")
            invoke_id = str(payload.get("invoke_id") or "")

            if invoke_id:
                with session.lock:
                    existing = session.invocations.get(invoke_id)
                    if (
                        existing
                        and existing.get("kind") == "meeting"
                        and (
                            existing.get("abort_requested")
                            or existing.get("success") is not None
                            or existing.get("aborted")
                        )
                        and event_type not in {
                            "sub_agent_meeting_summary",
                            "sub_agent_meeting_finished",
                            "sub_agent_task_abort_requested",
                        }
                    ):
                        return
                    if (
                        existing
                        and existing.get("kind") != "meeting"
                        and (
                            existing.get("abort_requested")
                            or existing.get("success") is not None
                            or existing.get("aborted")
                        )
                        and event_type not in {
                            "sub_agent_task_finished",
                            "sub_agent_task_abort_requested",
                        }
                    ):
                        return

            if event_type in {"sub_agent_task_started", "sub_agent_meeting_started"}:
                task_id = str(payload.get("task_id") or "")
                if invoke_id:
                    with session.lock:
                        if invoke_id not in session.invocations:
                            session.invocations[invoke_id] = {
                                "invoke_id": invoke_id,
                                "task_id": task_id,
                                "agent_name": payload.get("agent_name") or "",
                                "query": payload.get("query") or "",
                                "start_time": payload.get("start_time") or _now_text(),
                                "end_time": "",
                                "success": None,
                                "aborted": False,
                                "abort_requested": False,
                                "error": "",
                                "elapsed_sec": None,
                                "kind": payload.get("kind") or "task",
                                "display_name": payload.get("display_name") or "",
                                "meeting_name": payload.get("meeting_name") or "",
                                "meeting_topic": payload.get("meeting_topic") or "",
                            }
                            session.invocation_order.append(invoke_id)
                        session.task_read_state[invoke_id] = False

            if event_type in {"sub_agent_task_finished", "sub_agent_meeting_finished"}:
                task_id = str(payload.get("task_id") or "")
                if invoke_id:
                    with session.lock:
                        item = session.invocations.get(invoke_id)
                        if item is None:
                            item = {
                                "invoke_id": invoke_id,
                                "task_id": task_id,
                                "agent_name": payload.get("agent_name") or "",
                                "query": payload.get("query") or "",
                                "start_time": payload.get("start_time") or "",
                                "aborted": False,
                                "abort_requested": False,
                                "kind": payload.get("kind") or "task",
                                "display_name": payload.get("display_name") or "",
                                "meeting_name": payload.get("meeting_name") or "",
                                "meeting_topic": payload.get("meeting_topic") or "",
                            }
                            session.invocations[invoke_id] = item
                            session.invocation_order.append(invoke_id)
                            session.task_read_state[invoke_id] = False
                        item["end_time"] = payload.get("end_time") or _now_text()
                        item["success"] = payload.get("success")
                        item["aborted"] = bool(payload.get("aborted"))
                        item["abort_requested"] = False
                        item["error"] = payload.get("error") or ""
                        item["elapsed_sec"] = payload.get("elapsed_sec")
                        item["kind"] = payload.get("kind") or item.get("kind") or "task"
                        item["display_name"] = payload.get("display_name") or item.get("display_name") or ""
                        item["meeting_name"] = payload.get("meeting_name") or item.get("meeting_name") or ""
                        item["meeting_topic"] = payload.get("meeting_topic") or item.get("meeting_topic") or ""

            with session.lock:
                self._update_runtime_status(
                    session,
                    event_type=event_type,
                    agent_name=agent_name,
                    payload=payload,
                )

            self._push_event(
                session,
                {
                    "type": event_type,
                    "agent_name": agent_name,
                    "payload": payload,
                    "timestamp": event.get("timestamp") or _now_text(),
                },
            )

        session.main_agent.add_event_listener(_listener)
        for agent in session.sub_agents.values():
            agent.add_event_listener(_listener)

    def _list_agents_from_session(self, session: SessionState) -> List[Dict[str, Any]]:
        agents: List[Tuple[str, Any]] = [("main_agent", session.main_agent)] + list(session.sub_agents.items())
        payload: List[Dict[str, Any]] = []

        for name, agent in agents:
            tools = []
            for item in getattr(agent, "tools", []) or []:
                if not isinstance(item, dict):
                    continue
                function_item = item.get("function")
                if not isinstance(function_item, dict):
                    continue
                tool_name = function_item.get("name")
                if isinstance(tool_name, str) and tool_name:
                    tools.append(tool_name)

            skill_infos = getattr(agent, "skill_infos", {}) or {}
            payload.append(
                {
                    "name": name,
                    "description": getattr(agent, "description", "") or "",
                    "tools": sorted(set(tools)),
                    "skills": sorted(skill_infos.keys()),
                    "workspace": getattr(agent, "workspace", None),
                    "memory": getattr(agent, "memory", None),
                    "workspace_status": self._build_dir_status(getattr(agent, "workspace", None), "WORKSPACE"),
                    "memory_status": self._build_dir_status(getattr(agent, "memory", None), "MEMORY"),
                }
            )

        return payload

    def _list_tasks_from_session(self, session: SessionState) -> List[Dict[str, Any]]:
        with session.lock:
            tasks: List[Dict[str, Any]] = []
            for invoke_id in reversed(session.invocation_order):
                item = dict(session.invocations[invoke_id])
                is_read = bool(session.task_read_state.get(invoke_id, False))
                item["is_unread"] = not is_read
                tasks.append(item)
            return tasks

    def _session_to_snapshot(self, session: SessionState) -> Dict[str, Any]:
        with session.lock:
            return {
                "version": self.SNAPSHOT_VERSION,
                "session_id": session.session_id,
                "created_at": session.created_at,
                "updated_at": session.updated_at,
                "title": session.title,
                "messages": [dict(item) for item in session.messages],
                "max_steps": session.max_steps,
                "orchestrator_hint": session.orchestrator_hint,
                "selected_agent_names": list(session.selected_agent_names),
                "config_path": session.config_path,
                "system_prompt": session.system_prompt,
                "workspace": session.workspace,
                "memory": session.memory,
                "result_dir": session.result_dir,
                "sub_agent_spec_path": session.sub_agent_spec_path,
                "workspace_mode": session.workspace_mode,
                "memory_mode": session.memory_mode,
                "sandbox": session.sandbox,
                "events": [dict(item) for item in session.events],
                "event_seq": session.event_seq,
                "invocations": {key: dict(value) for key, value in session.invocations.items()},
                "invocation_order": list(session.invocation_order),
                "task_read_state": {key: bool(value) for key, value in session.task_read_state.items()},
                "runtime_status": self._copy_runtime_status(session.runtime_status),
                "chat_running": session.chat_running,
                "chat_abort_requested": session.chat_abort_requested,
                "main_agent_last_usage": _safe_copy_dict(getattr(session.main_agent, "last_usage", None)),
            }

    def _current_spec_name_set(self) -> set:
        return {str(spec["name"]) for spec in self._normalize_specs()}

    @staticmethod
    def _looks_like_opening_greeting(text: str) -> bool:
        """开场白判定：以问候/自我介绍开头且内容短——第一条 final_answer 通常是
        "你好！我是质谱解谱总控智能体…" 的自我介绍，不是对对话的总结，需要跳过。"""
        head = text.strip()[:60].lower()
        if not head:
            return False
        markers = ("你好", "您好", "很高兴", "嗨", "哈喽", "hello", "hi", "我是")
        return any(m in head for m in markers) and len(text) < 1000

    @staticmethod
    def _looks_like_degenerate_answer(text: str) -> bool:
        """无实质内容的回答判定：空文本或中止/错误哨兵字符串。
        用户中途中止时，会议/调度工具会直接把 "User Interrupt"、
        "用户中止任务。" 等字符串作为返回值，模型照抄进 final_answer，
        它不是对话总结，历史卡片上不应显示。"""
        stripped = text.strip()
        if not stripped:
            return True
        sentinels = (
            "user interrupt",
            "user aborted task.",
            "aborted",
            "(empty)",
            "用户中止任务。",
        )
        return stripped.lower() in sentinels

    def _build_history_summary_from_snapshot(self, snapshot: Dict[str, Any]) -> Dict[str, Any]:
        events = snapshot.get("events") or []
        first_user_message = ""
        first_answer_summary = ""
        if isinstance(events, list):
            for event in events:
                if not isinstance(event, dict):
                    continue
                etype = str(event.get("type") or "")
                payload = event.get("payload") or {}
                if etype == "user_message" and not first_user_message:
                    first_user_message = str(payload.get("content") or "").strip()
                elif etype == "final_answer" and not first_answer_summary:
                    # 模型第一次完成对话的总结：跳过开场白（自我介绍）与无实质内容的
                    # 中止/错误哨兵回答，取第一条实质回答
                    text = str(payload.get("content") or "").strip()
                    if (text
                            and not self._looks_like_opening_greeting(text)
                            and not self._looks_like_degenerate_answer(text)):
                        first_answer_summary = text
                        break

        summary = {
            "session_id": str(snapshot.get("session_id") or ""),
            "created_at": str(snapshot.get("created_at") or ""),
            "updated_at": str(snapshot.get("updated_at") or snapshot.get("created_at") or ""),
            "title": str(snapshot.get("title") or ""),
            "first_user_message": first_user_message,
            "first_answer_summary": first_answer_summary[:300] or "",
            "selected_agent_names": list(snapshot.get("selected_agent_names") or []),
            "workspace": snapshot.get("workspace") or "",
            "memory": snapshot.get("memory") or "",
            "result_dir": snapshot.get("result_dir") or "",
            "workspace_mode": snapshot.get("workspace_mode") or "",
            "memory_mode": snapshot.get("memory_mode") or "",
            "sub_agent_spec_path": snapshot.get("sub_agent_spec_path") or "",
        }
        # 标题始终按 expected 规则重建：优先模型总结，退回用户要求
        summary["title"] = self._expected_session_title(summary)
        return self._enrich_history_summary(summary)

    def _enrich_history_summary(self, summary: Dict[str, Any]) -> Dict[str, Any]:
        payload = dict(summary)
        current_spec_names = self._current_spec_name_set()
        selected_agent_names = [str(name or "").strip() for name in payload.get("selected_agent_names") or [] if str(name or "").strip()]
        missing_agents = [name for name in selected_agent_names if name not in current_spec_names]
        payload["missing_agent_names"] = missing_agents
        payload["loadable"] = not missing_agents
        payload["load_error"] = (
            ""
            if not missing_agents
            else f"当前子智能体配置缺少以下智能体：{', '.join(missing_agents)}"
        )
        return payload

    def _persist_session(self, session: SessionState):
        snapshot = self._session_to_snapshot(session)
        summary = self._build_history_summary_from_snapshot(snapshot)
        self._write_json_file(self._history_state_file(session.session_id), snapshot)
        self._write_json_file(self._history_summary_file(session.session_id), summary)

    def list_history_sessions(self) -> List[Dict[str, Any]]:
        os.makedirs(self.history_dir, exist_ok=True)
        payload: List[Dict[str, Any]] = []

        for entry in sorted(os.listdir(self.history_dir)):
            summary_path = self._history_summary_file(entry)
            state_path = self._history_state_file(entry)
            try:
                if os.path.isfile(summary_path):
                    summary = self._read_json_file(summary_path)
                    # 旧 summary 文件缺 first_answer_summary，或历史迁移写入了开场白、
                    # 中止/错误哨兵（如 "User Interrupt"），或标题还是旧的需求版
                    # （有实质回答时应显示总结预览）：从快照重建一次并写回迁移；
                    # 新写入的 summary 始终带实质总结（可能为空串），不会重复重建
                    old_summary = summary.get("first_answer_summary") or ""
                    needs_migration = (
                        not old_summary
                        or self._looks_like_opening_greeting(old_summary)
                        or self._looks_like_degenerate_answer(old_summary)
                        or str(summary.get("title") or "") != self._expected_session_title(summary)
                    )
                    if needs_migration and os.path.isfile(state_path):
                        snapshot = self._read_json_file(state_path)
                        rebuilt = self._build_history_summary_from_snapshot(snapshot)
                        # 无条件写回 rebuilt：无实质回答的会话会清掉旧开场白（空串）
                        self._write_json_file(summary_path, rebuilt)
                        summary = rebuilt
                    item = self._enrich_history_summary(summary)
                elif os.path.isfile(state_path):
                    snapshot = self._read_json_file(state_path)
                    item = self._build_history_summary_from_snapshot(snapshot)
                else:
                    continue
                # 内存中仍活跃（任务在后台跑）的会话标记 chat_running，
                # 前端据此在历史卡片上显示"运行中"
                with self.sessions_lock:
                    live = self.sessions.get(entry)
                if live is not None:
                    with live.lock:
                        item["chat_running"] = bool(live.chat_running)
                payload.append(item)
            except Exception:
                continue

        payload.sort(key=lambda item: (str(item.get("updated_at") or ""), str(item.get("session_id") or "")), reverse=True)
        return payload

    def _history_snapshot(self, session_id: str) -> Dict[str, Any]:
        state_path = self._history_state_file(session_id)
        if not os.path.isfile(state_path):
            raise KeyError(f"History session not found: {session_id}")
        return self._read_json_file(state_path)

    def _build_session_response(self, session: SessionState) -> Dict[str, Any]:
        snapshot = self._session_to_snapshot(session)
        return {
            "session_id": session.session_id,
            "created_at": session.created_at,
            "updated_at": session.updated_at,
            "title": session.title,
            "selected_agent_names": list(session.selected_agent_names),
            "workspace": session.workspace,
            "memory": session.memory,
            "result_dir": session.result_dir,
            "max_steps": session.max_steps,
            "workspace_mode": session.workspace_mode,
            "memory_mode": session.memory_mode,
            "agents": self._list_agents_from_session(session),
            "tasks": self._list_tasks_from_session(session),
            "task_read_state": dict(session.task_read_state),
            "events": snapshot["events"],
            "event_seq": snapshot["event_seq"],
            "runtime_status": snapshot["runtime_status"],
            "chat_running": snapshot["chat_running"],
            "history_entry": self._build_history_summary_from_snapshot(snapshot),
        }

    def create_session(
        self,
        *,
        selected_agent_names: Optional[List[str]] = None,
        workspace: Optional[str] = None,
        memory: Optional[str] = None,
        use_auto_workspace: bool = False,
        sandbox: bool = False,
    ) -> Dict[str, Any]:
        selected_names = self._selected_agent_names_from_request(selected_agent_names)
        resolved_paths = self._resolve_session_paths(
            workspace_text=workspace,
            memory_text=memory,
            use_auto_workspace=use_auto_workspace,
        )

        config = load_config(self.config_path)
        if not getattr(config, "api_key", ""):
            raise ValueError(
                "缺少 API key：请在 config/default.py 填入 api_key，"
                "或设置环境变量 DEEPSEEK_API_KEY 后重启服务"
            )
        specs = self._normalize_specs(selected_names)
        main_agent, sub_agents = build_multi_agent(
            config=config,
            sub_agent_specs=specs,
            verbose=self.verbose,
            max_print_chars=self.max_print_chars,
            result_dir=resolved_paths["result_dir"],
            workspace_dir=resolved_paths["workspace"],
            memory_dir=resolved_paths["memory"],
            sandbox=sandbox,
        )

        startup_system_prompt = _build_bootstrap_system_prompt(self.system_prompt, resolved_paths["memory"])
        routing_context = main_agent.build_sub_agent_context()
        combined_system_prompt = startup_system_prompt + "\n\n" + routing_context

        session_id = datetime.now().strftime("%Y%m%d%H%M%S%f")
        created_at = _now_text()
        session = SessionState(
            session_id=session_id,
            main_agent=main_agent,
            sub_agents=sub_agents,
            messages=[{"role": "system", "content": combined_system_prompt}],
            created_at=created_at,
            updated_at=created_at,
            title=self._build_session_title(created_at, ""),
            max_steps=self.max_steps,
            orchestrator_hint="",
            selected_agent_names=selected_names,
            config_path=self.config_path,
            system_prompt=self.system_prompt,
            workspace=resolved_paths["workspace"],
            memory=resolved_paths["memory"],
            result_dir=resolved_paths["result_dir"],
            sub_agent_spec_path=self.sub_agent_spec_path,
            workspace_mode=resolved_paths["workspace_mode"],
            memory_mode=resolved_paths["memory_mode"],
            sandbox=sandbox,
            history_session_dir=self._history_session_dir(session_id),
        )
        self._attach_listeners(session)

        self._push_event(
            session,
            {
                "type": "session_created",
                "agent_name": "system",
                "payload": {"session_id": session_id},
            },
        )

        session.messages.append({"role": "user", "content": BOOTSTRAP_USER_PROMPT})
        self._push_event(
            session,
            {
                "type": "bootstrap_user_prompt",
                "agent_name": "user",
                "payload": {"content": BOOTSTRAP_USER_PROMPT},
            },
        )

        first_result = main_agent.react_invoke(messages=session.messages, max_steps=session.max_steps)
        first_text = str(first_result)
        session.messages.append({"role": "assistant", "content": first_text})
        self._push_event(
            session,
            {
                "type": "assistant_message",
                "agent_name": "main_agent",
                "payload": {"content": first_text},
            },
        )

        with self.sessions_lock:
            self.sessions[session_id] = session

        self._persist_session(session)
        return self._build_session_response(session)

    def load_history_session(self, session_id: str) -> Dict[str, Any]:
        with self.sessions_lock:
            existing = self.sessions.get(session_id)
        if existing is not None:
            return self._build_session_response(existing)

        snapshot = self._history_snapshot(session_id)
        summary = self._build_history_summary_from_snapshot(snapshot)
        if not summary.get("loadable"):
            raise ValueError(summary.get("load_error") or f"History session cannot be loaded: {session_id}")

        selected_names = [str(name) for name in snapshot.get("selected_agent_names") or []]
        config = load_config(str(snapshot.get("config_path") or self.config_path))
        specs = self._normalize_specs(selected_names)
        main_agent, sub_agents = build_multi_agent(
            config=config,
            sub_agent_specs=specs,
            verbose=self.verbose,
            max_print_chars=self.max_print_chars,
            result_dir=str(snapshot.get("result_dir") or ""),
            workspace_dir=str(snapshot.get("workspace") or ""),
            memory_dir=str(snapshot.get("memory") or "") or None,
            sandbox=bool(snapshot.get("sandbox") or False),
        )

        created_at = str(snapshot.get("created_at") or _now_text())
        updated_at = str(snapshot.get("updated_at") or created_at)
        session = SessionState(
            session_id=str(snapshot.get("session_id") or session_id),
            main_agent=main_agent,
            sub_agents=sub_agents,
            messages=[dict(item) for item in snapshot.get("messages") or []],
            created_at=created_at,
            updated_at=updated_at,
            title=str(snapshot.get("title") or self._expected_session_title(summary)),
            max_steps=int(snapshot.get("max_steps") or self.max_steps),
            orchestrator_hint=str(snapshot.get("orchestrator_hint") or ""),
            selected_agent_names=selected_names,
            config_path=str(snapshot.get("config_path") or self.config_path),
            system_prompt=str(snapshot.get("system_prompt") or self.system_prompt),
            workspace=str(snapshot.get("workspace") or ""),
            memory=str(snapshot.get("memory") or "") or None,
            result_dir=str(snapshot.get("result_dir") or ""),
            sub_agent_spec_path=str(snapshot.get("sub_agent_spec_path") or self.sub_agent_spec_path),
            workspace_mode=str(snapshot.get("workspace_mode") or ""),
            memory_mode=str(snapshot.get("memory_mode") or ""),
            sandbox=bool(snapshot.get("sandbox") or False),
            history_session_dir=self._history_session_dir(session_id),
            events=[dict(item) for item in snapshot.get("events") or []],
            event_seq=int(snapshot.get("event_seq") or 0),
            invocations={str(key): dict(value) for key, value in (snapshot.get("invocations") or {}).items()},
            invocation_order=[str(item) for item in snapshot.get("invocation_order") or []],
            task_read_state={
                str(key): bool(value)
                for key, value in (
                    snapshot.get("task_read_state")
                    or {
                        k: bool(v)
                        for k, v in (snapshot.get("task_read_seq") or {}).items()
                    }
                ).items()
            },
            runtime_status=self._copy_runtime_status(snapshot.get("runtime_status") or {}),
            chat_running=False,
            chat_abort_requested=False,
        )
        main_agent.last_usage = _safe_copy_dict(snapshot.get("main_agent_last_usage") or {})
        self._attach_listeners(session)

        with self.sessions_lock:
            self.sessions[session.session_id] = session

        self._persist_session(session)
        return self._build_session_response(session)

    def delete_history_session(self, session_id: str):
        with self.sessions_lock:
            active = self.sessions.get(session_id)
        if active is not None:
            with active.lock:
                if active.chat_running:
                    raise RuntimeError("Cannot delete history for a running session.")
            self.delete_session(session_id)

        history_dir = self._history_session_dir(session_id)
        if os.path.isdir(history_dir):
            shutil.rmtree(history_dir)

    def get_session(self, session_id: str) -> SessionState:
        with self.sessions_lock:
            session = self.sessions.get(session_id)
        if session is None:
            raise KeyError(f"Session not found: {session_id}")
        return session

    def get_session_snapshot(self, session_id: str) -> Dict[str, Any]:
        return self._build_session_response(self.get_session(session_id))

    def list_agents(self, session_id: str) -> List[Dict[str, Any]]:
        return self._list_agents_from_session(self.get_session(session_id))

    def _resolve_agent(self, session: SessionState, agent_name: str):
        if agent_name == "main_agent":
            return session.main_agent
        agent = session.sub_agents.get(agent_name)
        if agent is None:
            raise KeyError(f"Agent not found: {agent_name}")
        return agent

    def list_workspace_files(self, session_id: str, agent_name: str, max_items: int = 500) -> List[str]:
        session = self.get_session(session_id)
        agent = self._resolve_agent(session, agent_name)
        workspace = self._ensure_dir_available(getattr(agent, "workspace", None), "WORKSPACE")

        root = Path(workspace)
        files: List[str] = []
        for path in sorted(root.rglob("*")):
            if path.is_dir():
                continue
            files.append(path.relative_to(root).as_posix())
            if len(files) >= max_items:
                break
        return files

    def read_workspace_file(self, session_id: str, agent_name: str, relative_path: str) -> str:
        session = self.get_session(session_id)
        agent = self._resolve_agent(session, agent_name)
        workspace = self._ensure_dir_available(getattr(agent, "workspace", None), "WORKSPACE")

        root = Path(workspace).resolve()
        target = (root / relative_path).resolve()
        try:
            target.relative_to(root)
        except Exception as exc:
            raise ValueError("Invalid workspace file path.") from exc

        if not target.exists() or not target.is_file():
            raise FileNotFoundError(f"Workspace file not found: {relative_path}")

        return target.read_text(encoding="utf-8")

    def list_memory_files(self, session_id: str, agent_name: str) -> Dict[str, List[str]]:
        session = self.get_session(session_id)
        agent = self._resolve_agent(session, agent_name)
        memory_root = self._ensure_dir_available(getattr(agent, "memory", None), "MEMORY")

        root = Path(memory_root)
        result: Dict[str, List[str]] = {}
        for category in sorted(root.iterdir()):
            if not category.is_dir():
                continue
            if category.name == "_index":
                # 语义索引内部目录，不属记忆类别
                continue
            result[category.name] = [item.name for item in sorted(category.iterdir()) if item.is_file()]
        return result

    def read_memory_file(self, session_id: str, agent_name: str, category: str, title: str) -> str:
        session = self.get_session(session_id)
        agent = self._resolve_agent(session, agent_name)
        memory_root = self._ensure_dir_available(getattr(agent, "memory", None), "MEMORY")

        file_path = Path(memory_root) / category / title
        if not file_path.exists() or not file_path.is_file():
            raise FileNotFoundError(f"Memory file not found: {category}/{title}")
        return file_path.read_text(encoding="utf-8")

    def list_tasks(self, session_id: str) -> List[Dict[str, Any]]:
        return self._list_tasks_from_session(self.get_session(session_id))

    def get_task_read_state(self, session_id: str) -> Dict[str, bool]:
        session = self.get_session(session_id)
        with session.lock:
            return {str(key): bool(value) for key, value in session.task_read_state.items()}

    def mark_task_read(self, session_id: str, invoke_id: str) -> Dict[str, Any]:
        session = self.get_session(session_id)
        invoke_id = str(invoke_id or "").strip()
        if not invoke_id:
            raise ValueError("invoke_id cannot be empty.")

        with session.lock:
            if invoke_id not in session.invocations:
                raise KeyError(f"Task not found: {invoke_id}")
            session.task_read_state[invoke_id] = True

        self._persist_session(session)
        return {"ok": True, "invoke_id": invoke_id, "is_unread": False}

    def get_events_since(self, session_id: str, after_seq: int) -> List[Dict[str, Any]]:
        session = self.get_session(session_id)
        with session.lock:
            return [dict(item) for item in session.events if int(item.get("seq", 0)) > int(after_seq)]

    def abort_task(self, session_id: str, invoke_id: str) -> Dict[str, Any]:
        session = self.get_session(session_id)
        invoke_id = str(invoke_id or "").strip()
        if not invoke_id:
            raise ValueError("invoke_id cannot be empty.")

        with session.lock:
            item = session.invocations.get(invoke_id)
            if item is None:
                raise KeyError(f"Task not found: {invoke_id}")
            if item.get("success") is not None or item.get("aborted"):
                raise RuntimeError("Task already finished.")

            abort_ids = getattr(session.main_agent, "_dispatch_abort_invoke_ids", None)
            if not isinstance(abort_ids, set):
                abort_ids = set()
                setattr(session.main_agent, "_dispatch_abort_invoke_ids", abort_ids)
            abort_ids.add(invoke_id)
            item["abort_requested"] = True

        self._push_event(
            session,
            {
                "type": "sub_agent_task_abort_requested",
                "agent_name": "user",
                "payload": {
                    "invoke_id": invoke_id,
                    "task_id": item.get("task_id") or "",
                    "agent_name": item.get("agent_name") or "",
                },
            },
        )
        return {"accepted": True, "invoke_id": invoke_id}

    def abort_chat(self, session_id: str) -> Dict[str, Any]:
        session = self.get_session(session_id)
        with session.lock:
            if not session.chat_running:
                raise RuntimeError("No running chat turn to abort.")
            session.chat_abort_requested = True
            session.main_agent.request_interrupt()

        self._push_event(
            session,
            {
                "type": "chat_abort_requested",
                "agent_name": "user",
                "payload": {},
            },
        )
        return {"accepted": True}

    def _main_token_ratio(self, session: SessionState) -> Optional[float]:
        usage = getattr(session.main_agent, "last_usage", None)
        max_model_len = getattr(session.main_agent, "max_model_len", None)
        if not isinstance(usage, dict):
            return None
        total_tokens = usage.get("total_tokens")
        if not isinstance(total_tokens, int) or not isinstance(max_model_len, int) or max_model_len <= 0:
            return None
        return float(total_tokens) / float(max_model_len)

    def compress_session(self, session_id: str) -> Dict[str, Any]:
        session = self.get_session(session_id)

        with session.lock:
            if session.chat_running:
                raise RuntimeError("A chat turn is still running for this session.")
            source_messages = list(session.messages)

        compressed = session.main_agent.compress_conversation(source_messages)
        next_messages = [
            {"role": "system", "content": compressed.get("system_prompt", "")},
            {"role": "user", "content": compressed.get("user_prompt", "")},
            {"role": "assistant", "content": compressed.get("assistant_prompt", "")},
        ]

        with session.lock:
            session.messages = next_messages
            session.main_agent.last_usage = None
            session.runtime_status["main_agent"] = {}

        self._push_event(
            session,
            {
                "type": "session_compressed",
                "agent_name": "main_agent",
                "payload": {
                    "assistant_prompt": compressed.get("assistant_prompt", ""),
                    "summary": compressed.get("summary", ""),
                },
            },
        )

        return {
            "accepted": True,
            "assistant_prompt": compressed.get("assistant_prompt", ""),
            "summary": compressed.get("summary", ""),
        }

    def start_chat(self, session_id: str, user_text: str) -> Dict[str, Any]:
        session = self.get_session(session_id)
        text = str(user_text or "").strip()
        if not text:
            raise ValueError("Message cannot be empty.")

        with session.lock:
            if session.chat_running:
                raise RuntimeError("A chat turn is still running for this session.")
            token_ratio = self._main_token_ratio(session)
            if token_ratio is not None and token_ratio >= 0.9:
                raise RuntimeError("Token usage is above 90%. Please compress session before sending a new message.")
            session.chat_running = True
            session.chat_abort_requested = False
            session.main_agent.clear_interrupt()
            user_prompt = f"{text}\n\n{session.orchestrator_hint}".strip()
            session.messages.append({"role": "user", "content": user_prompt})

        self._push_event(
            session,
            {
                "type": "user_message",
                "agent_name": "user",
                "payload": {"content": text},
            },
        )

        def _run_turn():
            executor = ThreadPoolExecutor(max_workers=1)
            future = executor.submit(
                session.main_agent.react_invoke,
                messages=session.messages,
                max_steps=session.max_steps,
            )
            try:
                while True:
                    try:
                        result = future.result(timeout=0.5)
                        assistant_text = str(result)
                        with session.lock:
                            session.messages.append({"role": "assistant", "content": assistant_text})
                        self._push_event(
                            session,
                            {
                                "type": "assistant_message",
                                "agent_name": "main_agent",
                                "payload": {"content": assistant_text},
                            },
                        )
                        break
                    except FuturesTimeoutError:
                        continue
            except AgentInterruptedError:
                assistant_text = "User Interrupt"
                with session.lock:
                    session.messages.append({"role": "assistant", "content": assistant_text})
                self._push_event(
                    session,
                    {
                        "type": "final_answer",
                        "agent_name": "main_agent",
                        "payload": {"content": assistant_text, "interrupted": True},
                    },
                )
            except Exception as exc:
                self._push_event(
                    session,
                    {
                        "type": "chat_error",
                        "agent_name": "system",
                        "payload": {"error": str(exc)},
                    },
                )
            finally:
                if not future.done():
                    future.cancel()
                    executor.shutdown(wait=False, cancel_futures=True)
                else:
                    executor.shutdown(wait=True)
                with session.lock:
                    session.chat_running = False
                    session.chat_abort_requested = False
                    session.main_agent.clear_interrupt()
                self._push_event(
                    session,
                    {
                        "type": "chat_turn_finished",
                        "agent_name": "system",
                        "payload": {},
                    },
                )

        threading.Thread(target=_run_turn, daemon=True).start()
        return {"accepted": True}

    def invoke_skill(
        self,
        session_id: str,
        skill_name: str,
        agent_name: str = "main_agent",
        user_text: str = "",
    ) -> Dict[str, Any]:
        """强制在某 agent 上直接执行 skill 工具（不经过 LLM 决策）。

        用于前端 /skill 指令：立即加载 SKILL.md 指引并写入会话。
        """
        session = self.get_session(session_id)
        skill_name = str(skill_name or "").strip()
        agent_name = str(agent_name or "main_agent").strip()

        if agent_name == "main_agent":
            agent = session.main_agent
        else:
            agent = session.sub_agents.get(agent_name)
            if agent is None:
                raise KeyError(
                    f"Agent not found: {agent_name}. "
                    f"Available agents: main_agent, {', '.join(session.sub_agents.keys())}"
                )

        func = getattr(agent, "tool_functions", {}).get(skill_name)
        if func is None:
            available = [
                n for n in getattr(agent, "tool_functions", {})
                if n in getattr(agent, "skill_infos", {})
            ]
            raise ValueError(
                f"Skill tool not found: {skill_name} on {agent_name}. "
                f"Available skills: {', '.join(available) or '(none)'}"
            )

        # 用户指令作为 user_message 事件（前端 SSE 流展示）
        command_text = str(user_text or "").strip() or f"/skill {skill_name} {agent_name}".strip()
        self._push_event(session, {
            "type": "user_message",
            "agent_name": "user",
            "payload": {"content": command_text},
        })
        self._push_event(session, {
            "type": "tool_call",
            "agent_name": agent_name,
            "payload": {"step": 1, "tool_name": skill_name, "tool_args": {}},
        })

        try:
            result = func()
        except Exception as exc:
            self._push_event(session, {
                "type": "tool_result",
                "agent_name": agent_name,
                "payload": {"step": 1, "tool_name": skill_name, "content": f"Error: {exc}"},
            })
            raise ValueError(f"Skill execution failed: {exc}")

        result_text = str(result)
        self._push_event(session, {
            "type": "tool_result",
            "agent_name": agent_name,
            "payload": {"step": 1, "tool_name": skill_name, "content": result_text[:2000]},
        })
        # 写入会话上下文（agent 后续可读到本次引用）
        session.messages.append({
            "role": "assistant",
            "content": f"[Skill {skill_name} 已由用户强制引用]\n\n{result_text[:4000]}",
        })
        return {"skill_name": skill_name, "agent_name": agent_name,
                "result": result_text[:4000]}

    def delete_session(self, session_id: str):
        with self.sessions_lock:
            session = self.sessions.pop(session_id, None)
        if session is None:
            return

        session.main_agent.close_terminal()
        for agent in session.sub_agents.values():
            agent.close_terminal()
