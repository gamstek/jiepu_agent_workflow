"""
Legacy sub-agent orchestration tools: chain-mode and debate-mode.

These were removed from agent_dispatch.py when the dispatch/meeting tools took
over, but main_agent.py still wires them as "soon to be deprecated" optional
tools. Rebuilt on top of the shared helpers in agent_dispatch so behavior and
event emission stay consistent with the current architecture.

Both tools follow the same shape:
    - parse tasks_json via _normalize_tasks
    - run each sub-agent's react_invoke (with timeout/abort handling)
    - iterate rounds, appending speech records to a persistent transcript
    - return a digest of the shared message panel
"""

import json
import time
import uuid
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from typing import Any, Dict, List, Optional

from .agent_dispatch import (
    TaskAbortedError,
    _coerce_positive_int,
    _normalize_tasks,
    _safe_slug,
    _trim_react_messages_for_transcript,
)


def _emit_owner_event(owner: Any, event_type: str, payload: Dict[str, Any]):
    if owner is None:
        return
    emit = getattr(owner, "emit_event", None)
    if not callable(emit):
        return
    try:
        emit(event_type, payload)
    except Exception:
        return


def _abort_set(owner: Any) -> set:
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
    return current_invoke_id in _abort_set(owner)


def _clear_abort_requested(owner: Any, current_invoke_id: str):
    if not current_invoke_id:
        return
    _abort_set(owner).discard(current_invoke_id)


def _run_turn(
    *,
    agent: Any,
    owner: Any,
    messages: List[Dict[str, Any]],
    max_steps: int,
    timeout_sec: int,
    invoke_id: str,
    task_id: str,
) -> Dict[str, Any]:
    """Run one react_invoke with timeout + abort support; mirrors agent_dispatch._run_one."""
    executor = ThreadPoolExecutor(max_workers=1)
    future = None
    result: Dict[str, Any] = {
        "success": False,
        "aborted": False,
        "final_answer": "",
        "react_messages": [],
        "error": "",
        "elapsed_sec": 0.0,
    }
    start_ts = time.perf_counter()
    try:
        future = executor.submit(
            agent.react_invoke,
            messages=messages,
            max_steps=max_steps,
            return_messages=True,
            invoke_id=invoke_id,
            task_id=task_id,
        )
        deadline = time.perf_counter() + timeout_sec
        while True:
            if _is_abort_requested(owner, invoke_id):
                agent.request_interrupt()
                raise TaskAbortedError("User aborted task.")
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                raise FuturesTimeoutError()
            try:
                output = future.result(timeout=min(0.5, remaining))
                if isinstance(output, dict):
                    result["final_answer"] = str(output.get("final_answer") or "")
                    result["react_messages"] = _trim_react_messages_for_transcript(
                        output.get("messages") or []
                    )
                else:
                    result["final_answer"] = str(output or "")
                result["success"] = True
                break
            except FuturesTimeoutError:
                continue
    except TaskAbortedError:
        result["aborted"] = True
        result["error"] = "用户中止任务。"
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
    return result


def _build_panel_digest(
    *,
    panel_name: str,
    topic: str,
    transcript: List[Dict[str, Any]],
    owner: Any,
) -> str:
    """Summarize the shared message panel with the owner's LLM; fall back to a raw digest."""
    if owner is None:
        records_text = json.dumps(transcript, ensure_ascii=False, indent=2)
        return (
            f"面板名称：{panel_name}\n主题：\n{topic}\n\n"
            "主智能体总结暂不可用。\n完整发言记录：\n" + records_text
        )

    summary_system = (
        "你是主持这个子智能体工作流的主智能体。"
        "请基于主题、参与者和完整发言记录，输出一份高质量中文总结："
        "1) 最终结论与关键观察；"
        "2) 主要分歧、风险、证据强弱与后续动作；"
        "3) 结尾提醒：重要信息（如摘要、观察、总结等）可以写入工作区文件保存。"
    )
    records_text = json.dumps(transcript, ensure_ascii=False, indent=2)
    summary_user = (
        f"面板名称：{panel_name}\n"
        f"主题：\n{topic}\n\n"
        "参与者发言记录：\n"
        + records_text
    )
    try:
        response = owner.generate(
            messages=[
                {"role": "system", "content": summary_system},
                {"role": "user", "content": summary_user},
            ],
            tools=None,
        )
        summary_text = str(getattr(response, "content", None) or "").strip()
        if summary_text:
            return summary_text
    except Exception:
        pass
    return records_text


def create_debate_sub_agents_tool(agent_registry: Dict[str, Any], owner: Any = None):
    """Build a debate-mode orchestrator: dispatch once, then run multi-round
    text-only debate among sub-agents; each agent speaks in turn, building on
    the shared transcript. Returns a digest for final synthesis."""

    def _panel_summary_text(topic: str) -> str:
        return (
            "你正在参与由主智能体主持的多智能体辩论。\n"
            "请结合辩论主题、你自己的任务与之前所有发言记录，输出真实、有据的发言：\n"
            "1) 你确认了哪些事实或证据；\n"
            "2) 你赞同或反对谁的哪些观点，理由；\n"
            "3) 你发现的风险、遗漏、冲突或可改进点；\n"
            "4) 你的结论与下一步建议。\n"
            "不要凭空臆测和废话连篇。\n\n"
            f"辩论主题：\n{topic}"
        )

    def dispatch_sub_agents_debate(
        tasks_json: str,
        discussion_rounds: int = 3,
        outer_iterations: int = 3,
        default_max_steps: int = 40,
        default_timeout: int = 1800,
    ) -> str:
        begin_ts = time.perf_counter()
        start_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            tasks = _normalize_tasks(tasks_json, dispatch_prefix="debate")
        except Exception as exc:
            payload = {
                "ok": False,
                "error": str(exc),
                "results": [],
                "total_elapsed_sec": round(time.perf_counter() - begin_ts, 3),
            }
            if owner is not None:
                owner.last_debate_results = payload
            return json.dumps(payload, ensure_ascii=False)

        seen: set = set()
        for task in tasks:
            if task["agent_name"] in seen:
                payload = {
                    "ok": False,
                    "error": f"Duplicate agent_name in debate: {task['agent_name']} (each agent may appear at most once).",
                    "results": [],
                    "total_elapsed_sec": round(time.perf_counter() - begin_ts, 3),
                }
                if owner is not None:
                    owner.last_debate_results = payload
                return json.dumps(payload, ensure_ascii=False)
            seen.add(task["agent_name"])

        debate_invoke_id = uuid.uuid4().hex
        task_id = f"debate_{_safe_slug(str(tasks[0]['query']))[:24]}_{debate_invoke_id[:8]}"
        inner_rounds = _coerce_positive_int(discussion_rounds, 3)
        outer_rounds = _coerce_positive_int(outer_iterations, 3)
        total_rounds = inner_rounds * outer_rounds

        transcript: List[Dict[str, Any]] = []
        aborted = False

        _emit_owner_event(
            owner,
            "sub_agent_task_started",
            {
                "task_id": task_id,
                "invoke_id": debate_invoke_id,
                "agent_name": "debate",
                "query": tasks_json,
                "start_time": start_time,
                "kind": "debate",
            },
        )

        for outer in range(1, outer_rounds + 1):
            if aborted:
                break
            for inner in range(1, inner_rounds + 1):
                if aborted:
                    break
                current_round = (outer - 1) * inner_rounds + inner
                for task in tasks:
                    if _is_abort_requested(owner, debate_invoke_id):
                        aborted = True
                        break
                    agent = agent_registry.get(task["agent_name"])
                    if agent is None:
                        transcript.append(
                            {
                                "round": current_round,
                                "agent_name": task["agent_name"],
                                "speaker_type": "sub_agent",
                                "error": f"Unknown sub_agent: {task['agent_name']}",
                                "final_answer": "",
                            }
                        )
                        continue

                    if transcript:
                        prior_text = json.dumps(transcript[-8:], ensure_ascii=False, indent=2)
                        user_content = (
                            f"{_panel_summary_text(tasks[0]['query'])}\n\n"
                            f"当前轮次：第 {current_round}/{total_rounds} 轮\n"
                            f"当前发言智能体：{task['agent_name']}\n"
                            f"你收到的任务：{task['query']}\n\n"
                            "最近的发言记录：\n"
                            f"{prior_text}"
                        )
                    else:
                        user_content = (
                            f"{_panel_summary_text(tasks[0]['query'])}\n\n"
                            f"当前轮次：第 {current_round}/{total_rounds} 轮\n"
                            f"当前发言智能体：{task['agent_name']}\n"
                            f"你收到的任务：{task['query']}"
                        )

                    messages = [{"role": "user", "content": user_content}]
                    turn = _run_turn(
                        agent=agent,
                        owner=owner,
                        messages=messages,
                        max_steps=_coerce_positive_int(task.get("max_step"), default_max_steps),
                        timeout_sec=_coerce_positive_int(task.get("timeout"), default_timeout),
                        invoke_id=debate_invoke_id,
                        task_id=task_id,
                    )
                    if turn["aborted"]:
                        aborted = True
                        break
                    speech = {
                        "round": current_round,
                        "agent_name": task["agent_name"],
                        "speaker_type": "sub_agent",
                        "final_answer": turn["final_answer"] or turn["error"] or "(empty)",
                        "error": turn["error"],
                        "elapsed_sec": turn["elapsed_sec"],
                        "react_messages": turn["react_messages"],
                    }
                    transcript.append(speech)
                    _emit_owner_event(
                        owner,
                        "sub_agent_meeting_message",
                        {
                            "invoke_id": debate_invoke_id,
                            "task_id": task_id,
                            "meeting_name": task_id,
                            "speaker_type": "sub_agent",
                            "speaker_name": task["agent_name"],
                            "content": speech["final_answer"],
                            "round": current_round,
                            "seat_index": 0,
                            "rounds_total": total_rounds,
                            "seat_total": len(tasks),
                            "error": turn["error"],
                        },
                    )

        if aborted:
            _clear_abort_requested(owner, debate_invoke_id)
            _emit_owner_event(
                owner,
                "sub_agent_task_finished",
                {
                    "task_id": task_id,
                    "invoke_id": debate_invoke_id,
                    "agent_name": "debate",
                    "success": False,
                    "aborted": True,
                    "error": "User Interrupt",
                    "elapsed_sec": round(time.perf_counter() - begin_ts, 3),
                },
            )
            if owner is not None:
                owner.last_debate_results = {"ok": False, "aborted": True, "results": transcript}
            return "User Interrupt"

        digest = _build_panel_digest(
            panel_name=task_id,
            topic=tasks[0]["query"],
            transcript=transcript,
            owner=owner,
        )
        payload = {
            "ok": True,
            "task_id": task_id,
            "invoke_id": debate_invoke_id,
            "results": transcript,
            "summary": digest,
            "total_elapsed_sec": round(time.perf_counter() - begin_ts, 3),
        }
        if owner is not None:
            owner.last_debate_results = payload
            owner.aprint(f"[debate_summary][panel={task_id}]\n{digest}")
        _emit_owner_event(
            owner,
            "sub_agent_task_finished",
            {
                "task_id": task_id,
                "invoke_id": debate_invoke_id,
                "agent_name": "debate",
                "success": True,
                "aborted": False,
                "error": "",
                "elapsed_sec": payload["total_elapsed_sec"],
            },
        )
        _clear_abort_requested(owner, debate_invoke_id)
        return json.dumps(payload, ensure_ascii=False)

    return dispatch_sub_agents_debate


def create_chain_sub_agents_tool(agent_registry: Dict[str, Any], owner: Any = None):
    """Build a chain-mode orchestrator: dispatch once, then run fixed
    outer-iteration chain refinement. Each round executes sub-agents in
    parallel and appends final summaries to a persistent message board."""

    def dispatch_sub_agents_chain(
        tasks_json: str,
        outer_iterations: int = 3,
        default_max_steps: int = 40,
        default_timeout: int = 1800,
    ) -> str:
        begin_ts = time.perf_counter()
        start_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            tasks = _normalize_tasks(tasks_json, dispatch_prefix="chain")
        except Exception as exc:
            payload = {
                "ok": False,
                "error": str(exc),
                "results": [],
                "total_elapsed_sec": round(time.perf_counter() - begin_ts, 3),
            }
            if owner is not None:
                owner.last_chain_results = payload
            return json.dumps(payload, ensure_ascii=False)

        chain_invoke_id = uuid.uuid4().hex
        task_id = f"chain_{_safe_slug(str(tasks[0]['query']))[:24]}_{chain_invoke_id[:8]}"
        total_rounds = _coerce_positive_int(outer_iterations, 3)
        board: List[Dict[str, Any]] = []
        aborted = False

        _emit_owner_event(
            owner,
            "sub_agent_task_started",
            {
                "task_id": task_id,
                "invoke_id": chain_invoke_id,
                "agent_name": "chain",
                "query": tasks_json,
                "start_time": start_time,
                "kind": "chain",
            },
        )

        for current_round in range(1, total_rounds + 1):
            if aborted:
                break
            parallel_results: Dict[str, Dict[str, Any]] = {}

            def _work(task: Dict[str, Any]) -> Dict[str, Any]:
                agent = agent_registry.get(task["agent_name"])
                if agent is None:
                    return {
                        "task": task,
                        "turn": {
                            "success": False,
                            "final_answer": "",
                            "error": f"Unknown sub_agent: {task['agent_name']}",
                        },
                    }
                if board:
                    prior_text = json.dumps(board[-8:], ensure_ascii=False, indent=2)
                    user_content = (
                        "你正在参与主智能体组织的链式精化工作流。\n"
                        "每一轮你需要基于上一轮的消息板内容，推进或修正你的结论。\n"
                        "请输出真实、有据的结论与建议，不要凭空臆测和废话连篇。\n\n"
                        f"当前轮次：第 {current_round}/{total_rounds} 轮\n"
                        f"你的任务：{task['query']}\n\n"
                        "上一轮消息板（最近发言）：\n"
                        f"{prior_text}"
                    )
                else:
                    user_content = (
                        "你正在参与主智能体组织的链式精化工作流。\n"
                        "每一轮你需要基于上一轮的消息板内容，推进或修正你的结论。\n"
                        "请输出真实、有据的结论与建议，不要凭空臆测和废话连篇。\n\n"
                        f"当前轮次：第 {current_round}/{total_rounds} 轮\n"
                        f"你的任务：{task['query']}"
                    )
                turn = _run_turn(
                    agent=agent,
                    owner=owner,
                    messages=[{"role": "user", "content": user_content}],
                    max_steps=_coerce_positive_int(task.get("max_step"), default_max_steps),
                    timeout_sec=_coerce_positive_int(task.get("timeout"), default_timeout),
                    invoke_id=chain_invoke_id,
                    task_id=task_id,
                )
                return {"task": task, "turn": turn}

            with ThreadPoolExecutor(max_workers=max(1, len(tasks))) as executor:
                futures = {executor.submit(_work, task): task for task in tasks}
                for future in futures:
                    out = future.result()
                    parallel_results[out["task"]["agent_name"]] = out["turn"]
                    if out["turn"]["aborted"]:
                        aborted = True

            if aborted:
                break

            for task in tasks:
                turn = parallel_results[task["agent_name"]]
                speech = {
                    "round": current_round,
                    "agent_name": task["agent_name"],
                    "speaker_type": "sub_agent",
                    "final_answer": turn["final_answer"] or turn["error"] or "(empty)",
                    "error": turn["error"],
                    "elapsed_sec": turn["elapsed_sec"],
                    "react_messages": turn["react_messages"],
                }
                board.append(speech)
                _emit_owner_event(
                    owner,
                    "sub_agent_meeting_message",
                    {
                        "invoke_id": chain_invoke_id,
                        "task_id": task_id,
                        "meeting_name": task_id,
                        "speaker_type": "sub_agent",
                        "speaker_name": task["agent_name"],
                        "content": speech["final_answer"],
                        "round": current_round,
                        "seat_index": 0,
                        "rounds_total": total_rounds,
                        "seat_total": len(tasks),
                        "error": turn["error"],
                    },
                )

        if aborted:
            _clear_abort_requested(owner, chain_invoke_id)
            _emit_owner_event(
                owner,
                "sub_agent_task_finished",
                {
                    "task_id": task_id,
                    "invoke_id": chain_invoke_id,
                    "agent_name": "chain",
                    "success": False,
                    "aborted": True,
                    "error": "User Interrupt",
                    "elapsed_sec": round(time.perf_counter() - begin_ts, 3),
                },
            )
            if owner is not None:
                owner.last_chain_results = {"ok": False, "aborted": True, "results": board}
            return "User Interrupt"

        digest = _build_panel_digest(
            panel_name=task_id,
            topic=tasks[0]["query"],
            transcript=board,
            owner=owner,
        )
        payload = {
            "ok": True,
            "task_id": task_id,
            "invoke_id": chain_invoke_id,
            "results": board,
            "summary": digest,
            "total_elapsed_sec": round(time.perf_counter() - begin_ts, 3),
        }
        if owner is not None:
            owner.last_chain_results = payload
            owner.aprint(f"[chain_summary][board={task_id}]\n{digest}")
        _emit_owner_event(
            owner,
            "sub_agent_task_finished",
            {
                "task_id": task_id,
                "invoke_id": chain_invoke_id,
                "agent_name": "chain",
                "success": True,
                "aborted": False,
                "error": "",
                "elapsed_sec": payload["total_elapsed_sec"],
            },
        )
        _clear_abort_requested(owner, chain_invoke_id)
        return json.dumps(payload, ensure_ascii=False)

    return dispatch_sub_agents_chain
