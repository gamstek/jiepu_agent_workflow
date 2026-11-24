import os
import json
import time
import uuid
import re
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError, as_completed
from typing import Any, Dict, List, Optional


class TaskAbortedError(Exception):
    """Raised when a sub-agent task is aborted by user request."""


class TaskStalledError(Exception):
    """Raised when a sub-agent task shows no progress for a long time
    (no events emitted and no LLM request in flight)."""


def _validate_dispatch_mode(dispatch_mode: str) -> str:
    allowed = {"serial", "parallel", "auto"}
    mode = (dispatch_mode or "auto").strip().lower()
    if mode not in allowed:
        return "auto"
    return mode


def _coerce_positive_int(value: Any, default: int) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)) and value > 0:
        return int(value)
    return default


def _normalize_tasks(tasks_json: str, dispatch_prefix: str = "") -> List[Dict[str, Any]]:
    try:
        parsed = json.loads(tasks_json)
    except Exception as exc:
        raise ValueError(f"tasks_json is not valid JSON: {exc}")

    if not isinstance(parsed, list):
        raise ValueError("tasks_json must decode to a list of task objects.")

    normalized: List[Dict[str, Any]] = []
    for idx, raw in enumerate(parsed):
        if not isinstance(raw, dict):
            raise ValueError(f"Task at index {idx} must be an object.")

        agent_name = (raw.get("agent_name") or "").strip()
        query = (raw.get("query") or "").strip()
        if not agent_name:
            raise ValueError(f"Task at index {idx} missing required field: agent_name")
        if not query:
            raise ValueError(f"Task at index {idx} missing required field: query")

        # Use caller-supplied task_id if present; otherwise generate a unique one
        # using a per-dispatch prefix so IDs don't repeat across multiple dispatch calls.
        raw_task_id = (raw.get("task_id") or "").strip()
        if raw_task_id:
            task_id = raw_task_id
        elif dispatch_prefix:
            task_id = f"{dispatch_prefix}_task_{idx + 1}"
        else:
            task_id = f"task_{idx + 1}"

        normalized.append(
            {
                "task_id": task_id,
                "agent_name": agent_name,
                "query": query,
                "system_prompt": raw.get("system_prompt") or "",
                "max_step": raw.get("max_step", raw.get("max_steps")),
                "timeout": raw.get("timeout"),
            }
        )

    return normalized


def _token_ratio(agent: Any) -> Optional[float]:
    usage = getattr(agent, "last_usage", None)
    max_model_len = getattr(agent, "max_model_len", None)
    if not isinstance(usage, dict):
        return None
    total_tokens = usage.get("total_tokens")
    if not isinstance(total_tokens, int):
        return None
    if not isinstance(max_model_len, int) or max_model_len <= 0:
        return None
    return float(total_tokens) / float(max_model_len)


def _safe_slug(text: str, default: str = "meeting") -> str:
    cleaned = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff_-]+", "_", str(text or "").strip())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    return cleaned[:60] or default


def _trim_react_messages_for_transcript(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    trimmed: List[Dict[str, Any]] = []
    source = list(messages or [])
    if source and source[0].get("role") == "user":
        source = source[1:]
    for item in source:
        if not isinstance(item, dict):
            continue
        trimmed.append(dict(item))
    return trimmed


def _emit_owner_event(owner: Any, event_type: str, payload: Dict[str, Any]) -> None:
    if owner is None:
        return
    emit = getattr(owner, "emit_event", None)
    if not callable(emit):
        return
    try:
        emit(event_type, payload)
    except Exception:
        return


def _get_abort_set(owner: Any) -> set:
    if owner is None:
        return set()
    abort_ids = getattr(owner, "_dispatch_abort_invoke_ids", None)
    if isinstance(abort_ids, set):
        return abort_ids
    abort_ids = set()
    try:
        setattr(owner, "_dispatch_abort_invoke_ids", abort_ids)
    except Exception:
        return set()
    return abort_ids


def _is_abort_requested(owner: Any, current_invoke_id: str) -> bool:
    if not current_invoke_id:
        return False
    return current_invoke_id in _get_abort_set(owner)


def _clear_abort_requested(owner: Any, current_invoke_id: str) -> None:
    if not current_invoke_id:
        return
    _get_abort_set(owner).discard(current_invoke_id)


def _run_sub_agent_task(
    agent_registry: Dict[str, Any],
    owner: Any,
    task: Dict[str, Any],
    default_max_steps: int,
    default_timeout: int,
    stall_seconds: int = 300,
) -> Dict[str, Any]:
    start_ts = time.perf_counter()
    start_dt = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    agent_name = task["agent_name"]
    query = task["query"]
    system_prompt = task["system_prompt"]
    task_max_steps = task.get("max_step")
    max_steps = _coerce_positive_int(task_max_steps, default_max_steps)
    timeout_sec = _coerce_positive_int(task.get("timeout"), default_timeout)
    stall_sec = _coerce_positive_int(stall_seconds, 0)

    # Unique per-execution identity — survives repeated dispatches and concurrent
    # invocations of the same agent type.
    invoke_id = uuid.uuid4().hex

    result: Dict[str, Any] = {
        "task_id": task["task_id"],
        "invoke_id": invoke_id,
        "agent_name": agent_name,
        "query": query,
        "success": False,
        "aborted": False,
        "final_answer": "",
        "error": "",
        "timeout_sec": timeout_sec,
        "elapsed_sec": 0.0,
        "start_time": start_dt,
        "end_time": "",
    }

    _emit_owner_event(
        owner,
        "sub_agent_task_started",
        {
            "task_id": result["task_id"],
            "invoke_id": invoke_id,
            "agent_name": agent_name,
            "query": query,
            "start_time": start_dt,
            "timeout_sec": timeout_sec,
        },
    )

    if agent_name not in agent_registry:
        result["error"] = f"Unknown sub_agent: {agent_name}"
        result["elapsed_sec"] = round(time.perf_counter() - start_ts, 3)
        return result

    agent = agent_registry[agent_name]

    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": query})

    executor = ThreadPoolExecutor(max_workers=1)
    future = None
    try:
        # Use a per-task executor so timeout still works while allowing same-agent tasks to run in parallel.
        future = executor.submit(
            agent.react_invoke,
            messages=messages,
            max_steps=max_steps,
            invoke_id=invoke_id,
            task_id=task["task_id"],
        )
        deadline = time.perf_counter() + timeout_sec
        while True:
            if _is_abort_requested(owner, invoke_id):
                agent.request_interrupt()
                raise TaskAbortedError("User aborted task.")
            # 停滞检测：长时间无事件输出、且当前不在 LLM 请求中（生成期间不算停滞）
            if stall_sec and not getattr(agent, "_in_llm_call", False):
                last_active = getattr(agent, "last_activity_at", None)
                if last_active is not None and (time.time() - last_active) > stall_sec:
                    agent.request_interrupt()
                    raise TaskStalledError(f"任务停滞（{stall_sec}s 无任何进展）")
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                raise FuturesTimeoutError()
            try:
                final_answer = future.result(timeout=min(0.5, remaining))
                result["success"] = True
                result["final_answer"] = final_answer
                break
            except FuturesTimeoutError:
                continue
    except TaskAbortedError:
        result["aborted"] = True
        result["error"] = "用户中止任务。"
    except TaskStalledError as exc:
        result["error"] = str(exc)
    except FuturesTimeoutError:
        result["error"] = f"Sub-agent timed out after {timeout_sec}s"
    except Exception as exc:
        result["error"] = str(exc)
    finally:
        _clear_abort_requested(owner, invoke_id)
        agent.clear_interrupt()
        if future is not None and not future.done():
            future.cancel()
            executor.shutdown(wait=False, cancel_futures=True)
        else:
            executor.shutdown(wait=True)
        result["elapsed_sec"] = round(time.perf_counter() - start_ts, 3)
        result["end_time"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    _emit_owner_event(
        owner,
        "sub_agent_task_finished",
        {
            "task_id": result["task_id"],
            "invoke_id": invoke_id,
            "agent_name": agent_name,
            "query": query,
            "success": result["success"],
            "aborted": result["aborted"],
            "error": result["error"],
            "elapsed_sec": result["elapsed_sec"],
            "start_time": result["start_time"],
            "end_time": result["end_time"],
        },
    )

    return result


def create_dispatch_sub_agents_tool(agent_registry: Dict[str, Any], owner: Any = None):
    """Build a tool function that dispatches queries to named sub agents."""

    def dispatch_sub_agents(
        tasks_json: str,
        dispatch_mode: str = "auto",
        default_max_steps: int = 40,
        default_timeout: int = 1800,
        stall_seconds: int = 300,
        max_workers: int = 4,
    ) -> str:
        """Dispatch sub-agent tasks from tasks_json and return a JSON result payload.

        stall_seconds: 停滞检测阈值——子智能体连续这么久既没有输出任何事件、
        也没有进行中的 LLM 请求，即判定任务卡死并中断（0 = 关闭停滞检测）。
        """
        begin_ts = time.perf_counter()
        # A short unique prefix so auto-generated task IDs don't collide across
        # multiple dispatch calls within the same session.
        dispatch_prefix = uuid.uuid4().hex[:8]
        try:
            tasks = _normalize_tasks(tasks_json, dispatch_prefix=dispatch_prefix)
        except Exception as exc:
            payload = {
                "ok": False,
                "dispatch_mode": "n/a",
                "error": str(exc),
                "results": [],
                "total_elapsed_sec": round(time.perf_counter() - begin_ts, 3),
            }
            if owner is not None:
                owner.last_dispatch_results = payload
            return json.dumps(payload, ensure_ascii=False)

        mode = _validate_dispatch_mode(dispatch_mode)
        if mode == "auto":
            mode = "serial" if len(tasks) <= 1 else "parallel"

        results: List[Dict[str, Any]] = []

        if mode == "serial":
            for task in tasks:
                results.append(
                    _run_sub_agent_task(
                        agent_registry,
                        owner,
                        task,
                        default_max_steps=default_max_steps,
                        default_timeout=default_timeout,
                        stall_seconds=stall_seconds,
                    )
                )
        else:
            worker_count = max(1, min(_coerce_positive_int(max_workers, 4), len(tasks)))
            with ThreadPoolExecutor(max_workers=worker_count) as executor:
                future_to_idx = {
                    executor.submit(_run_sub_agent_task, agent_registry, owner, task,
                                    default_max_steps, default_timeout, stall_seconds): idx
                    for idx, task in enumerate(tasks)
                }
                ordered_results: Dict[int, Dict[str, Any]] = {}
                for future in as_completed(future_to_idx):
                    idx = future_to_idx[future]
                    try:
                        ordered_results[idx] = future.result()
                    except Exception as exc:
                        ordered_results[idx] = {
                            "task_id": tasks[idx]["task_id"],
                            "agent_name": tasks[idx]["agent_name"],
                            "query": tasks[idx]["query"],
                            "success": False,
                            "final_answer": "",
                            "error": str(exc),
                            "elapsed_sec": 0.0,
                        }

                for idx in range(len(tasks)):
                    results.append(ordered_results[idx])

        ok = all(item.get("success") for item in results)
        payload = {
            "ok": ok,
            "dispatch_mode": mode,
            "results": results,
            "total_elapsed_sec": round(time.perf_counter() - begin_ts, 3),
            "debug_summary": [
                f"{item['task_id']}|{item['agent_name']}|success={item['success']}|elapsed={item['elapsed_sec']}s"
                for item in results
            ],
        }

        if owner is not None:
            owner.last_dispatch_results = payload

        return json.dumps(payload, ensure_ascii=False)

    return dispatch_sub_agents


def create_sub_agent_meeting_tool(agent_registry: Dict[str, Any], owner: Any = None):
    """Build a meeting-mode orchestrator tool with a dedicated meeting panel."""

    def _parse_agent_names(agent_names_json: str) -> List[str]:
        try:
            parsed = json.loads(agent_names_json)
        except Exception as exc:
            raise ValueError(f"agent_names_json is not valid JSON: {exc}")

        if not isinstance(parsed, list) or not parsed:
            raise ValueError("agent_names_json must decode to a non-empty list of agent names.")

        names: List[str] = []
        for idx, item in enumerate(parsed):
            name = str(item or "").strip()
            if not name:
                raise ValueError(f"agent_names_json item at index {idx} is empty.")
            if name not in agent_registry:
                raise ValueError(f"Unknown sub_agent at index {idx}: {name}")
            names.append(name)
        return names

    def _emit_meeting_message(
        *,
        meeting_invoke_id: str,
        task_id: str,
        meeting_name: str,
        speaker_type: str,
        speaker_name: str,
        content: str,
        round_no: int,
        seat_index: int,
        rounds_total: int,
        seat_total: int,
        next_speaker: str = "",
        responsibility: str = "",
        error: str = "",
        token_budget_stopped: bool = False,
    ):
        _emit_owner_event(
            owner,
            "sub_agent_meeting_message",
            {
                "invoke_id": meeting_invoke_id,
                "task_id": task_id,
                "meeting_name": meeting_name,
                "speaker_type": speaker_type,
                "speaker_name": speaker_name,
                "content": content,
                "round": round_no,
                "seat_index": seat_index,
                "rounds_total": rounds_total,
                "seat_total": seat_total,
                "next_speaker": next_speaker,
                "responsibility": responsibility,
                "error": error,
                "token_budget_stopped": token_budget_stopped,
            },
        )

    def _run_meeting_turn(
        *,
        agent: Any,
        messages: List[Dict[str, Any]],
        max_steps: int,
        invoke_id: str,
        task_id: str,
    ) -> Dict[str, Any]:
        executor = ThreadPoolExecutor(max_workers=1)
        future = None
        result: Dict[str, Any] = {
            "aborted": False,
            "error": "",
            "final_answer": "",
            "react_messages": [],
        }
        try:
            future = executor.submit(
                agent.react_invoke,
                messages=messages,
                max_steps=max_steps,
                return_messages=True,
                invoke_id=invoke_id,
                task_id=task_id,
            )
            while True:
                if _is_abort_requested(invoke_id):
                    agent.request_interrupt()
                    raise TaskAbortedError("User Interrupt")
                try:
                    output = future.result(timeout=0.5)
                    if isinstance(output, dict):
                        result["final_answer"] = str(output.get("final_answer") or "")
                        result["react_messages"] = _trim_react_messages_for_transcript(
                            output.get("messages") or []
                        )
                    else:
                        result["final_answer"] = str(output or "")
                    break
                except FuturesTimeoutError:
                    continue
        except TaskAbortedError:
            result["aborted"] = True
            result["error"] = "User Interrupt"
        except Exception as exc:
            if "Request timeout" in str(exc):
                result["aborted"] = True
                result["error"] = "User Interrupt"
            else:
                result["error"] = str(exc)
        finally:
            if future is not None and not future.done():
                future.cancel()
                executor.shutdown(wait=False, cancel_futures=True)
            else:
                executor.shutdown(wait=True)
            agent.clear_interrupt()
        return result

    def _parse_responsibilities(responsibilities_json: str, expected_len: int) -> List[str]:
        if not (responsibilities_json or "").strip():
            return [""] * expected_len

        try:
            parsed = json.loads(responsibilities_json)
        except Exception as exc:
            raise ValueError(f"responsibilities_json is not valid JSON: {exc}")

        if not isinstance(parsed, list):
            raise ValueError("responsibilities_json must decode to a list of strings.")
        if len(parsed) != expected_len:
            raise ValueError(
                "responsibilities_json length must equal the number of meeting agents."
            )
        return [str(item or "").strip() for item in parsed]

    def _build_user_prompt(
        *,
        now_text: str,
        meeting_name: str,
        meeting_topic: str,
        rounds_total: int,
        current_round: int,
        seat_index: int,
        seat_total: int,
        speaker_name: str,
        responsibility: str,
        prior_records: List[Dict[str, Any]],
    ) -> str:
        role_block = (
            f"你的主要负责内容：{responsibility}\n"
            if responsibility else
            "你的主要负责内容：未单独指定，请从你的专业视角补充关键证据、批评、风险和下一步建议。\n"
        )
        prior_text = json.dumps(prior_records, ensure_ascii=False, indent=2) if prior_records else "[]"
        return (
            "你正在参加一个由主智能体主持的多智能体会议。\n"
            "请注意：你当前处于会议状态，可以按需**读取文件**、**调用工具**、**核对证据**、**记录观察**，但发言目标是服务于会议协商，而不是脱离主题单独执行完整项目。\n"
            "请结合会议主题、你的职责、之前所有发言记录与文件证据，输出一段高质量且真实的会议发言，切记不要凭空臆测和废话连篇。\n"
            "建议覆盖：\n"
            "1) 你确认了哪些事实或证据\n"
            "2) 你赞同或反对谁的哪些观点，理由是什么\n"
            "3) 你发现了哪些风险、遗漏、冲突或可改进点\n"
            "4) 你建议的下一步、纪要要点，以及是否应该把经验写入工作区/记忆\n\n"
            f"当前时间：{now_text}\n"
            f"会议名称：{meeting_name}\n"
            f"当前轮次：第 {current_round}/{rounds_total} 轮\n"
            f"当前发言顺序：第 {seat_index}/{seat_total} 位\n"
            f"当前发言智能体：{speaker_name}\n"
            f"{role_block}"
            "会议主题（由 main_agent 开场给出，请严格围绕它推进）：\n"
            f"{meeting_topic}\n\n"
            "之前的完整发言记录（包含 react_invoke 完整消息）如下：\n"
            f"{prior_text}"
        )

    def _build_host_summary(
        *,
        meeting_name: str,
        meeting_topic: str,
        participants: List[Dict[str, Any]],
        transcript_records: List[Dict[str, Any]],
        rounds: int,
        stop_due_to_token_budget: bool,
    ) -> str:
        participant_lines: List[str] = []
        for item in participants:
            desc = ""
            agent_obj = agent_registry.get(item["agent_name"])
            if agent_obj is not None:
                desc = (getattr(agent_obj, "description", "") or "").strip()
            line = f"- {item['agent_name']}"
            if item.get("responsibility"):
                line += f" | responsibility: {item['responsibility']}"
            if desc:
                line += f" | description: {desc}"
            participant_lines.append(line)

        records_text = json.dumps(transcript_records, ensure_ascii=False, indent=2)
        stop_note = (
            "会议因某位子智能体 token 使用超过 90% 被提前终止，请在总结中说明这一点。"
            if stop_due_to_token_budget
            else "会议按既定流程结束。"
        )

        summary_system = (
            "你是主持这场会议的 main_agent。"
            "请基于会议主题、参会者信息和完整会议记录，输出一份高质量中文总结。"
            "要求："
            "1) 给出最终结论与关键观察；"
            "2) 点出主要分歧、风险、证据强弱与后续动作；"
            "3) 若有重复 agent，也要按本次职责区分；"
            "4) 不要输出 JSON；"
            "5) 结尾必须提醒：重要信息（如摘要、观察、总结等）可以写入工作区文件保存。"
        )
        summary_user = (
            f"会议名称：{meeting_name}\n"
            f"会议主题：\n{meeting_topic}\n\n"
            f"计划轮数：{rounds}\n"
            f"会议状态说明：{stop_note}\n\n"
            "参会者信息：\n"
            + ("\n".join(participant_lines) if participant_lines else "(无)")
            + "\n\n完整会议记录：\n"
            + records_text
        )

        if owner is None:
            reminder = (
                "\n\n说明：重要信息（如摘要、观察、总结等）可以写入工作区文件保存。"
            )
            return (
                f"会议名称：{meeting_name}\n"
                f"会议主题：\n{meeting_topic}\n\n"
                "主智能体总结暂不可用。"
                + reminder
            )

        response = owner.generate(
            messages=[
                {"role": "system", "content": summary_system},
                {"role": "user", "content": summary_user},
            ],
            tools=None,
        )
        summary_text = str(getattr(response, "content", None) or "").strip()
        if not summary_text:
            summary_text = (
                f"会议名称：{meeting_name}\n"
                f"会议主题：\n{meeting_topic}\n\n"
                "主智能体未生成有效总结。\n\n"
                "说明：重要信息（如摘要、观察、总结等）可以写入工作区文件保存。"
            )
        return summary_text

    def dispatch_sub_agent_meeting(
        agent_names_json: str,
        meeting_topic: str,
        name: str = "",
        meeting_rounds: int = 3,
        default_max_steps: int = 10,
        responsibilities_json: str = "",
    ) -> str:
        begin_ts = time.perf_counter()
        start_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        try:
            ordered_agent_names = _parse_agent_names(agent_names_json)
            responsibilities = _parse_responsibilities(responsibilities_json, len(ordered_agent_names))
        except Exception as exc:
            payload = {
                "ok": False,
                "error": str(exc),
                "meeting_name": name or "sub_agent_meeting",
                "meeting_topic": meeting_topic,
                "results": [],
                "total_elapsed_sec": round(time.perf_counter() - begin_ts, 3),
            }
            if owner is not None:
                owner.last_meeting_results = payload
            return json.dumps(payload, ensure_ascii=False)

        meeting_name = (name or "").strip() or f"sub_agent_meeting_{datetime.now().strftime('%H%M%S')}"
        meeting_topic = str(meeting_topic or "").strip()
        if not meeting_topic:
            payload = {
                "ok": False,
                "error": "meeting_topic cannot be empty.",
                "meeting_name": meeting_name,
                "meeting_topic": meeting_topic,
                "results": [],
                "total_elapsed_sec": round(time.perf_counter() - begin_ts, 3),
            }
            if owner is not None:
                owner.last_meeting_results = payload
            return json.dumps(payload, ensure_ascii=False)

        rounds = _coerce_positive_int(meeting_rounds, 3)
        per_agent_max_steps = _coerce_positive_int(default_max_steps, 10)
        meeting_invoke_id = uuid.uuid4().hex
        task_id = f"meeting_{_safe_slug(meeting_name)}_{meeting_invoke_id[:8]}"

        participants: List[Dict[str, Any]] = []
        for idx, agent_name in enumerate(ordered_agent_names):
            participants.append(
                {
                    "seat_index": idx + 1,
                    "agent_name": agent_name,
                    "responsibility": responsibilities[idx] if idx < len(responsibilities) else "",
                }
            )

        _emit_owner_event(
            owner,
            "sub_agent_meeting_started",
            {
                "task_id": task_id,
                "invoke_id": meeting_invoke_id,
                "agent_name": "meeting",
                "meeting_name": meeting_name,
                "meeting_topic": meeting_topic,
                "meeting_rounds": rounds,
                "default_max_steps": per_agent_max_steps,
                "participants": participants,
                "query": meeting_topic,
                "start_time": start_time,
                "kind": "meeting",
                "display_name": meeting_name,
            },
        )

        transcript_records: List[Dict[str, Any]] = []
        round_results: List[Dict[str, Any]] = []
        stop_due_to_token_budget = False
        aborted = False
        finish_error = ""

        _emit_meeting_message(
            meeting_invoke_id=meeting_invoke_id,
            task_id=task_id,
            meeting_name=meeting_name,
            speaker_type="host_opening",
            speaker_name="main_agent",
            content=meeting_topic,
            round_no=0,
            seat_index=0,
            rounds_total=rounds,
            seat_total=len(participants),
            next_speaker=participants[0]["agent_name"] if participants else "",
        )
        transcript_records.append(
            {
                "round": 0,
                "seat_index": 0,
                "speaker_type": "host_opening",
                "speaker_name": "main_agent",
                "description": (getattr(owner, "description", "") or "").strip() if owner is not None else "",
                "responsibility": "主持会议，给出会议主题。",
                "react_messages": [],
            }
        )

        for current_round in range(1, rounds + 1):
            if stop_due_to_token_budget or aborted:
                break

            for participant in participants:
                if _is_abort_requested(owner, meeting_invoke_id):
                    aborted = True
                    finish_error = "User Interrupt"
                    break
                agent_name = participant["agent_name"]
                responsibility = participant["responsibility"]
                agent = agent_registry[agent_name]
                user_prompt = _build_user_prompt(
                    now_text=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    meeting_name=meeting_name,
                    meeting_topic=meeting_topic,
                    rounds_total=rounds,
                    current_round=current_round,
                    seat_index=participant["seat_index"],
                    seat_total=len(participants),
                    speaker_name=agent_name,
                    responsibility=responsibility,
                    prior_records=transcript_records,
                )
                messages = [{"role": "user", "content": user_prompt}]

                turn = _run_meeting_turn(
                    agent=agent,
                    messages=messages,
                    max_steps=per_agent_max_steps,
                    invoke_id=meeting_invoke_id,
                    task_id=task_id,
                )
                if turn["aborted"]:
                    aborted = True
                    finish_error = "User Interrupt"
                    break

                content = turn["final_answer"] or turn["error"] or "(empty)"
                next_speaker = ""
                if participant["seat_index"] < len(participants):
                    next_speaker = participants[participant["seat_index"]]["agent_name"]
                elif current_round < rounds:
                    next_speaker = participants[0]["agent_name"]
                else:
                    next_speaker = "main_agent"
                speech_record = {
                    "round": current_round,
                    "seat_index": participant["seat_index"],
                    "speaker_type": "sub_agent",
                    "speaker_name": agent_name,
                    "description": (getattr(agent, "description", "") or "").strip(),
                    "responsibility": responsibility,
                    "error": turn["error"],
                    "react_messages": turn["react_messages"],
                }
                transcript_records.append(speech_record)
                round_results.append(speech_record)

                _emit_meeting_message(
                    meeting_invoke_id=meeting_invoke_id,
                    task_id=task_id,
                    meeting_name=meeting_name,
                    speaker_type="sub_agent",
                    speaker_name=agent_name,
                    responsibility=responsibility,
                    content=content,
                    round_no=current_round,
                    seat_index=participant["seat_index"],
                    rounds_total=rounds,
                    seat_total=len(participants),
                    next_speaker=next_speaker,
                    error=turn["error"],
                )

                ratio = _token_ratio(agent)
                if ratio is not None and ratio >= 0.9:
                    stop_due_to_token_budget = True
                    _emit_owner_event(
                        owner,
                        "sub_agent_meeting_budget_stop",
                        {
                            "invoke_id": meeting_invoke_id,
                            "task_id": task_id,
                            "meeting_name": meeting_name,
                            "speaker_name": agent_name,
                            "round": current_round,
                            "seat_index": participant["seat_index"],
                            "token_ratio": ratio,
                        },
                    )
                    break

            if aborted:
                break

        if aborted:
            end_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            _emit_owner_event(
                owner,
                "sub_agent_meeting_finished",
                {
                    "task_id": task_id,
                    "invoke_id": meeting_invoke_id,
                    "agent_name": "meeting",
                    "meeting_name": meeting_name,
                    "meeting_topic": meeting_topic,
                    "success": False,
                    "aborted": True,
                    "error": finish_error or "User Interrupt",
                    "elapsed_sec": round(time.perf_counter() - begin_ts, 3),
                    "start_time": start_time,
                    "end_time": end_time,
                    "kind": "meeting",
                    "display_name": meeting_name,
                    "token_budget_stopped": False,
                },
            )
            _clear_abort_requested(owner, meeting_invoke_id)
            payload = {
                "ok": False,
                "meeting_name": meeting_name,
                "meeting_topic": meeting_topic,
                "task_id": task_id,
                "invoke_id": meeting_invoke_id,
                "participants": participants,
                "meeting_rounds": rounds,
                "default_max_steps": per_agent_max_steps,
                "token_budget_stopped": False,
                "aborted": True,
                "results": round_results,
                "summary": "User Interrupt",
                "total_elapsed_sec": round(time.perf_counter() - begin_ts, 3),
            }
            if owner is not None:
                owner.last_meeting_results = payload
            return "User Interrupt"

        final_summary = _build_host_summary(
            meeting_name=meeting_name,
            meeting_topic=meeting_topic,
            participants=participants,
            transcript_records=transcript_records,
            rounds=rounds,
            stop_due_to_token_budget=stop_due_to_token_budget,
        )
        end_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if owner is not None:
            owner.aprint(
                "\n".join(
                    [
                        f"[meeting_summary][meeting={meeting_name}]",
                        final_summary,
                    ]
                )
            )

        _emit_meeting_message(
            meeting_invoke_id=meeting_invoke_id,
            task_id=task_id,
            meeting_name=meeting_name,
            speaker_type="host_summary",
            speaker_name="main_agent",
            content=final_summary,
            round_no=rounds,
            seat_index=len(participants) + 1,
            rounds_total=rounds,
            seat_total=len(participants),
            token_budget_stopped=stop_due_to_token_budget,
        )
        _emit_owner_event(
            owner,
            "sub_agent_meeting_summary",
            {
                "invoke_id": meeting_invoke_id,
                "task_id": task_id,
                "meeting_name": meeting_name,
                "speaker_name": "main_agent",
                "content": final_summary,
                "start_time": start_time,
                "end_time": end_time,
                "token_budget_stopped": stop_due_to_token_budget,
            },
        )

        payload = {
            "ok": True,
            "meeting_name": meeting_name,
            "meeting_topic": meeting_topic,
            "task_id": task_id,
            "invoke_id": meeting_invoke_id,
            "participants": participants,
            "meeting_rounds": rounds,
            "default_max_steps": per_agent_max_steps,
            "token_budget_stopped": stop_due_to_token_budget,
            "results": round_results,
            "summary": final_summary,
            "total_elapsed_sec": round(time.perf_counter() - begin_ts, 3),
        }

        _emit_owner_event(
            owner,
            "sub_agent_meeting_finished",
            {
                "task_id": task_id,
                "invoke_id": meeting_invoke_id,
                "agent_name": "meeting",
                "meeting_name": meeting_name,
                "meeting_topic": meeting_topic,
                "success": True,
                "aborted": False,
                "error": "",
                "elapsed_sec": payload["total_elapsed_sec"],
                "start_time": start_time,
                "end_time": end_time,
                "kind": "meeting",
                "display_name": meeting_name,
                "token_budget_stopped": stop_due_to_token_budget,
            },
        )

        if owner is not None:
            owner.last_meeting_results = payload

        _clear_abort_requested(owner, meeting_invoke_id)
        return final_summary

    return dispatch_sub_agent_meeting


def _build_pipeline_stage_prompt(query: str, history: List[Dict[str, Any]]) -> str:
    """把前序各阶段的输出注入本阶段 prompt，实现流水线接力（中间产物留在执行器内部，
    不占用主控上下文）。"""
    if not history:
        return query
    lines = [query, "", "[Pipeline Context: 前序阶段输出（供本阶段接力加工）]"]
    for item in history:
        status = "成功" if item["success"] else "失败"
        lines.append(f"--- 阶段 {item['stage_index']}（{item['agent_name']}，{status}）---")
        lines.append(item["output"] or "(无输出)")
    return "\n".join(lines)


def create_sub_agent_pipeline_tool(agent_registry: Dict[str, Any], owner: Any = None):
    """Build a pipeline-mode orchestrator tool: run stages strictly in order,
    each stage automatically receives all prior stages' final answers as
    context. Suitable for sequential refinement workflows such as
    spectrum -> fragment mechanism -> library validation -> structure proposal,
    and for produce -> critique -> revise loops."""

    def dispatch_sub_agent_pipeline(
        stages_json: str,
        default_max_steps: int = 40,
        default_timeout: int = 1800,
        stall_seconds: int = 300,
    ) -> str:
        begin_ts = time.perf_counter()
        dispatch_prefix = uuid.uuid4().hex[:8]
        try:
            stages = _normalize_tasks(stages_json, dispatch_prefix=dispatch_prefix)
        except Exception as exc:
            payload = {
                "ok": False,
                "error": str(exc),
                "stages_results": [],
                "total_elapsed_sec": round(time.perf_counter() - begin_ts, 3),
            }
            if owner is not None:
                owner.last_pipeline_results = payload
            return json.dumps(payload, ensure_ascii=False)

        _emit_owner_event(
            owner,
            "sub_agent_pipeline_started",
            {
                "invoke_id": dispatch_prefix,
                "agent_name": "pipeline",
                "stage_count": len(stages),
                "stages": [
                    {
                        "task_id": s["task_id"],
                        "agent_name": s["agent_name"],
                        "query": s["query"],
                    }
                    for s in stages
                ],
                "query": json.dumps([s["query"] for s in stages], ensure_ascii=False),
                "start_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "kind": "pipeline",
                "display_name": "sub_agent_pipeline",
            },
        )

        stage_results: List[Dict[str, Any]] = []
        history: List[Dict[str, Any]] = []
        for idx, stage in enumerate(stages):
            if history:
                stage["query"] = _build_pipeline_stage_prompt(stage["query"], history)
            result = _run_sub_agent_task(
                agent_registry,
                owner,
                stage,
                default_max_steps=default_max_steps,
                default_timeout=default_timeout,
                stall_seconds=stall_seconds,
            )
            result["stage_index"] = idx + 1
            stage_results.append(result)
            history.append(
                {
                    "stage_index": idx + 1,
                    "agent_name": result["agent_name"],
                    "success": result["success"],
                    "output": result["final_answer"] or result["error"] or "",
                }
            )

        ok = all(item.get("success") for item in stage_results)
        payload = {
            "ok": ok,
            "stages_results": stage_results,
            "total_elapsed_sec": round(time.perf_counter() - begin_ts, 3),
            "debug_summary": [
                f"stage={item['stage_index']}|{item['agent_name']}|success={item['success']}|elapsed={item['elapsed_sec']}s"
                for item in stage_results
            ],
        }
        if owner is not None:
            owner.last_pipeline_results = payload

        _emit_owner_event(
            owner,
            "sub_agent_pipeline_finished",
            {
                "invoke_id": dispatch_prefix,
                "agent_name": "pipeline",
                "success": ok,
                "error": "",
                "elapsed_sec": payload["total_elapsed_sec"],
                "stage_count": len(stage_results),
                "kind": "pipeline",
                "display_name": "sub_agent_pipeline",
            },
        )
        return json.dumps(payload, ensure_ascii=False)

    return dispatch_sub_agent_pipeline
