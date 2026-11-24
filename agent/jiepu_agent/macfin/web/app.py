import asyncio
import json
import os
import logging
from typing import List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from main_multi_agent import DEFAULT_SYSTEM_PROMPT
from .session_manager import SessionManager
from .solve_api import router as solve_router


logger = logging.getLogger(__name__)


class ChatRequest(BaseModel):
    message: str


class CreateSessionRequest(BaseModel):
    selected_agent_names: Optional[List[str]] = None
    workspace: Optional[str] = None
    memory: Optional[str] = None
    use_auto_workspace: bool = False
    sandbox: bool = False


class InvokeSkillRequest(BaseModel):
    skill_name: str
    agent_name: str = "main_agent"
    user_text: str = ""


def create_app(
    *,
    config_path: str = "config/default.py",
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    workspace: Optional[str] = None,
    memory: Optional[str] = "memory",
    result_dir: str = "result/multi_agent",
    history_dir: str = "result/history",
    max_steps: int = 40,
    verbose: bool = True,
    max_print_chars: int = 1200,
    sub_agent_spec_path: str = "config/default_sub_agents.json",
):
    app = FastAPI(title="质谱解谱 Multi-Agent Console", version="0.1.0")

    manager = SessionManager(
        config_path=config_path,
        system_prompt=system_prompt,
        workspace=workspace,
        memory=memory,
        result_dir=result_dir,
        history_dir=history_dir,
        max_steps=max_steps,
        verbose=verbose,
        max_print_chars=max_print_chars,
        sub_agent_spec_path=sub_agent_spec_path,
    )
    app.state.session_manager = manager

    static_dir = os.environ.get("WEB_STATIC_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
    app.mount("/static", StaticFiles(directory=static_dir), name="static")
    app.include_router(solve_router)

    @app.get("/")
    def index():
        return FileResponse(os.path.join(static_dir, "index.html"))

    @app.get("/console")
    def console():
        return FileResponse(os.path.join(static_dir, "console.html"))

    @app.get("/solve")
    def solve():
        return FileResponse(os.path.join(static_dir, "solve.html"))

    @app.get("/api/memory")
    def list_memory():
        """列出记忆库卡片（按类别分组），返回每张卡的 META 元数据与摘要。"""
        memory_root = manager.startup_memory_default
        if not memory_root or not os.path.isdir(memory_root):
            return JSONResponse({"categories": [], "total": 0})

        categories = []
        total = 0
        for cat in ("EXPERIENCE", "FAILURE_CASES"):
            cat_dir = os.path.join(memory_root, cat)
            if not os.path.isdir(cat_dir):
                categories.append({"category": cat, "cards": [], "count": 0})
                continue
            cards = []
            for fname in sorted(os.listdir(cat_dir)):
                fpath = os.path.join(cat_dir, fname)
                if not os.path.isfile(fpath):
                    continue
                meta = {}
                summary = ""
                content = ""
                try:
                    with open(fpath, "r", encoding="utf-8", errors="replace") as f:
                        lines = f.read().splitlines()
                    for line in lines[:5]:
                        if line.startswith("#MACFIN_META "):
                            raw = line[len("#MACFIN_META "):].strip()
                            meta = json.loads(raw) if raw else {}
                            break
                    # 摘要：META 行之后的正文，最多 3 行；content：完整正文（前端点击展开详情用）
                    body_lines = [l for l in lines if l.strip() and not l.startswith("#MACFIN_META ")]
                    summary = "\n".join(body_lines[:3])[:200]
                    content = "\n".join(body_lines)
                except Exception as exc:  # 单卡解析失败不拖垮整体
                    logger.warning("parse memory card %s failed: %s", fpath, exc)
                cards.append({
                    "name": fname,
                    "confidence": meta.get("confidence"),
                    "scope": meta.get("scope", ""),
                    "layer": meta.get("layer", ""),
                    "field": meta.get("field", ""),
                    "used_count": meta.get("used_count", 0),
                    "created_at": meta.get("created_at"),
                    "last_used": meta.get("last_used"),
                    "summary": summary,
                    "content": content,
                })
            total += len(cards)
            categories.append({"category": cat, "cards": cards, "count": len(cards)})
        return JSONResponse({"categories": categories, "total": total})

    @app.get("/api/bootstrap")
    def bootstrap():
        try:
            return manager.get_bootstrap_payload()
        except Exception as exc:
            logger.exception("Failed to build bootstrap payload")
            raise HTTPException(status_code=500, detail=str(exc))

    @app.post("/api/session")
    def create_session(payload: Optional[CreateSessionRequest] = None):
        try:
            request = payload or CreateSessionRequest()
            return manager.create_session(
                selected_agent_names=request.selected_agent_names,
                workspace=request.workspace,
                memory=request.memory,
                use_auto_workspace=request.use_auto_workspace,
                sandbox=request.sandbox,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        except Exception as exc:
            logger.exception("Failed to create session")
            raise HTTPException(status_code=500, detail=str(exc))

    @app.get("/api/session/{session_id}")
    def get_session_snapshot(session_id: str):
        try:
            return manager.get_session_snapshot(session_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.delete("/api/session/{session_id}")
    def delete_session(session_id: str):
        manager.delete_session(session_id)
        return {"ok": True}

    @app.get("/api/history")
    def list_history():
        try:
            return {"sessions": manager.list_history_sessions()}
        except Exception as exc:
            logger.exception("Failed to list history")
            raise HTTPException(status_code=500, detail=str(exc))

    @app.post("/api/history/{session_id}/load")
    def load_history_session(session_id: str):
        try:
            return manager.load_history_session(session_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc))

    @app.delete("/api/history/{session_id}")
    def delete_history_session(session_id: str):
        try:
            manager.delete_history_session(session_id)
            return {"ok": True}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc))

    # ---- 子智能体插件(D S H 风格:目录/启动/状态,执行仍走原管线) ----
    _SUBAGENT_SPEC_PATH = "config/default_sub_agents.json"

    @app.get("/api/subagents")
    def list_subagent_plugins():
        """插件目录:注册的子智能体及其描述(参照 dsh-subagent 插件注册表形态)。"""
        try:
            with open(_SUBAGENT_SPEC_PATH, "r", encoding="utf-8") as fh:
                spec = json.load(fh)
        except Exception:
            spec = []
        items = []
        for a in spec if isinstance(spec, list) else []:
            if not isinstance(a, dict) or not a.get("name"):
                continue
            items.append({
                "id": a["name"],
                "label": a["name"],
                "description": str(a.get("description") or "").strip(),
                "mode": "once",
                "default": bool(a.get("default")),
            })
        return JSONResponse({"subagents": items, "count": len(items)})

    @app.post("/api/session/{session_id}/subagents/{plugin_id}/start")
    def start_subagent_plugin(session_id: str, plugin_id: str, payload: ChatRequest):
        """启动一个子智能体插件:路由到原 dispatch 管线执行(不改原功能)。"""
        try:
            msg = (
                f"请调度子智能体 {plugin_id} 处理以下任务"
                f"(严格遵守 AGENT.md 协议、技能与工具调用纪律):\n"
                f"<subagent-task>\n{payload.message}\n</subagent-task>"
            )
            return manager.start_chat(session_id, msg)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/session/{session_id}/agents")
    def list_agents(session_id: str):
        try:
            return {"agents": manager.list_agents(session_id)}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.get("/api/session/{session_id}/tasks")
    def list_tasks(session_id: str):
        try:
            return {
                "tasks": manager.list_tasks(session_id),
                "task_read_state": manager.get_task_read_state(session_id),
            }
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.post("/api/session/{session_id}/tasks/{invoke_id}/abort")
    def abort_task(session_id: str, invoke_id: str):
        try:
            return manager.abort_task(session_id, invoke_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/session/{session_id}/tasks/{invoke_id}/read")
    def mark_task_read(session_id: str, invoke_id: str):
        try:
            return manager.mark_task_read(session_id, invoke_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/session/{session_id}/chat")
    def chat(session_id: str, payload: ChatRequest):
        try:
            return manager.start_chat(session_id, payload.message)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/session/{session_id}/invoke-skill")
    def invoke_skill(session_id: str, payload: InvokeSkillRequest):
        try:
            return manager.invoke_skill(
                session_id,
                skill_name=payload.skill_name,
                agent_name=payload.agent_name,
                user_text=payload.user_text,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/session/{session_id}/compress")
    def compress_session(session_id: str):
        try:
            return manager.compress_session(session_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/session/{session_id}/chat/abort")
    def abort_chat(session_id: str):
        try:
            return manager.abort_chat(session_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc))

    @app.get("/api/session/{session_id}/events")
    async def stream_events(session_id: str, after_seq: int = Query(default=0, ge=0)):
        async def _iter_events():
            cursor = after_seq
            while True:
                try:
                    events = manager.get_events_since(session_id, cursor)
                except KeyError:
                    error_data = json.dumps({"type": "session_closed", "seq": cursor}, ensure_ascii=False)
                    yield f"data: {error_data}\n\n"
                    break

                if events:
                    for event in events:
                        cursor = int(event.get("seq", cursor))
                        data = json.dumps(event, ensure_ascii=False)
                        yield f"data: {data}\n\n"
                else:
                    yield ": keepalive\n\n"

                await asyncio.sleep(0.5)

        return StreamingResponse(_iter_events(), media_type="text/event-stream")

    @app.get("/api/session/{session_id}/agents/{agent_name}/workspace-files")
    def list_workspace_files(session_id: str, agent_name: str):
        try:
            files = manager.list_workspace_files(session_id, agent_name)
            return {"files": files}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/session/{session_id}/agents/{agent_name}/workspace-file-content")
    def read_workspace_file(session_id: str, agent_name: str, path: str):
        try:
            content = manager.read_workspace_file(session_id, agent_name, path)
            return JSONResponse({"content": content})
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/session/{session_id}/agents/{agent_name}/memory-files")
    def list_memory_files(session_id: str, agent_name: str):
        try:
            return {"files": manager.list_memory_files(session_id, agent_name)}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/session/{session_id}/agents/{agent_name}/memory-file-content")
    def read_memory_file(session_id: str, agent_name: str, category: str, title: str):
        try:
            content = manager.read_memory_file(session_id, agent_name, category, title)
            return JSONResponse({"content": content})
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    return app
