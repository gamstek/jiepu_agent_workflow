"""Web entry point and session APIs for the controlled MS/MS workflow."""
import asyncio
import json
import re
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, StreamingResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from macfin.orchestration.spectrum.input_parser import parse_spectrum
from macfin.orchestration.llm.model_client import ModelSettings
from macfin.orchestration.core.recovery import ENGINE_VERSION
from macfin.orchestration.core.service import WorkflowService, write_json
from macfin.orchestration.core.workflow import WorkflowInterrupted
from macfin.orchestration.llm.experience import memory_configuration
from macfin.orchestration.reporting.prediction_records import export_prediction_csv
from macfin.web.workflow_visualization import graph_presentation, execution_presentation, display_payload, call_statistics
from macfin.web.workflow_records import export_record, record_review


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


@dataclass
class WebSession:
    session_id: str
    created_at: str
    updated_at: str
    title: str
    events: list = field(default_factory=list)
    running: bool = False
    cancelled: threading.Event = field(default_factory=threading.Event)
    lock: threading.RLock = field(default_factory=threading.RLock)
    workflow: dict | None = None
    call_stats: tuple | None = None
    last_run_id: str | None = None
    runtime: dict = field(default_factory=dict)


class WorkflowSessions:
    def __init__(self, *, config_path, result_dir, history_dir, service_factory=None):
        self.config_path = Path(config_path).resolve()
        self.result_dir = Path(result_dir).resolve()
        self.history_dir = Path(history_dir).resolve()
        self.result_dir.mkdir(parents=True, exist_ok=True)
        self.history_dir.mkdir(parents=True, exist_ok=True)
        self.sessions = {}
        self.lock = threading.RLock()
        self.capacity = threading.BoundedSemaphore(2)
        self.service_factory = service_factory or self._service
        self.memory_defaults=memory_configuration()

    def _service(self, **kwargs):
        return WorkflowService(ModelSettings.from_config(self.config_path),prediction_table_dir=self.result_dir, **kwargs)

    def get(self, sid):
        if not re.fullmatch(r"\d{20}", sid):
            raise KeyError(sid)
        with self.lock:
            if sid not in self.sessions:
                raise KeyError(sid)
            return self.sessions[sid]

    def _root(self, session):
        return self.result_dir / session.session_id

    def _run_dir(self, session):
        if not session.last_run_id or not re.fullmatch(r"\d{20}-[0-9a-f]{32}", session.last_run_id):
            return self._root(session)
        return self._root(session) / session.last_run_id

    def agents(self, session):
        return [{"name": "main_agent", "description": "六阶段分析＋谱库检索 workflow；固定工具与结构化模型节点",
                 "tools": ["S1事实卡", "S2公式筛选", "R谱库检索", "S3母核", "S4修饰与一致性", "S5 RDKit", "S6报告"],
                 "skills": ["按阶段从本地规则文件检索"],
                 "workspace_status": {"exists": True, "label": "WORKSPACE", "path": str(self._run_dir(session))},
                 "memory_status": {"exists": False, "label": "MEMORY", "path": "", "reason": "workflow不读写长期记忆"}}]

    def summary(self, session):
        first = next((e["payload"]["content"] for e in session.events if e["type"] == "user_message"), "")
        answer = next((e["payload"]["content"] for e in reversed(session.events) if e["type"] == "final_answer"), "")
        return dict(session_id=session.session_id, engine="workflow", created_at=session.created_at,
                    updated_at=session.updated_at, title=session.title, first_user_message=first,
                    first_answer_summary=answer[:500], loadable=True, load_error="",
                    chat_running=session.running, selected_agent_names=["workflow"])

    def snapshot(self, session):
        with session.lock:
            state=(session.workflow or {}).get("state") or {}
            read=state.get("policy",{}).get("memory_read",self.memory_defaults["mode"]=="read_only")
            data = dict(session_id=session.session_id, engine="workflow", created_at=session.created_at,
                updated_at=session.updated_at, title=session.title, selected_agent_names=["workflow"],
                workspace=str(self._run_dir(session)), memory=self.memory_defaults["root"] if read else None, result_dir=str(self._root(session)),
                workspace_mode="auto", memory_mode="read_only" if read else "disabled", max_steps=7,
                agents=self.agents(session), tasks=[], task_read_state={}, events=session.events,
                event_seq=len(session.events), runtime_status={"main_agent": session.runtime},
                chat_running=session.running, history_entry=self.summary(session),
                workflow=session.workflow, last_run_id=session.last_run_id)
            data = json.loads(json.dumps(data, ensure_ascii=False, default=str))
            for event in data["events"]:
                event["payload"] = display_payload(event["payload"])
            return data

    def persist(self, session):
        with session.lock:
            snapshot = self.snapshot(session)
            write_json(self.history_dir / session.session_id / "session.json", snapshot)

    def push(self, session, kind, payload, *, persist=False):
        payload = display_payload(payload)
        with session.lock:
            stamp = now()
            session.events.append(dict(type=kind, agent_name="user" if kind == "user_message" else "main_agent",
                payload=json.loads(json.dumps(payload, ensure_ascii=False, default=str)),
                timestamp=stamp, seq=len(session.events) + 1))
            session.updated_at = stamp
            if kind in ("step_started", "token_usage"):
                session.runtime.update(payload)
                if kind == "step_started":
                    session.runtime["current_step"] = payload["step"]
            if persist:
                self.persist(session)

    def create(self):
        sid, stamp = datetime.now().strftime("%Y%m%d%H%M%S%f"), now()
        session = WebSession(sid, stamp, stamp, f"{stamp} | 六阶段分析＋谱库检索 workflow")
        self._root(session).mkdir(parents=True, exist_ok=True)
        with self.lock:
            self.sessions[sid] = session
        memory_note="按配置只读召回历史经验，不自动写卡；旧结论仍须本次核对。" if self.memory_defaults["mode"]=="read_only" else "本会话已禁用长期经验召回。"
        self.push(session, "final_answer", {"content": "已创建六阶段分析＋谱库检索 workflow 会话。请粘贴一张谱图，包含 `>parentmass`、`>ionization` 和 `>ms2peaks`。程序固定计算与流程，模型负责阶段分析和综合判断。"+memory_note}, persist=True)
        return self.snapshot(session)

    def history(self):
        result = {}
        for path in self.history_dir.glob("*/session.json"):
            if not re.fullmatch(r"\d{20}", path.parent.name):
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if data.get("engine") == "workflow":
                    item = data["history_entry"]
                    item["chat_running"] = False  # unfinished workers cannot survive a server restart
                    result[data["session_id"]] = item
            except (OSError, ValueError, KeyError):
                continue
        with self.lock:
            for sid, session in self.sessions.items():
                with session.lock:
                    result[sid] = self.summary(session)
        return sorted(result.values(), key=lambda s: s["updated_at"], reverse=True)

    def load(self, sid):
        if not re.fullmatch(r"\d{20}", sid):
            raise KeyError(sid)
        with self.lock:
            if sid in self.sessions:
                return self.snapshot(self.sessions[sid])
        path = self.history_dir / sid / "session.json"
        if not path.is_file():
            raise KeyError(sid)
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("engine") != "workflow" or data.get("session_id") != sid:
            raise ValueError("这不是workflow历史会话")
        session = WebSession(sid, data["created_at"], data["updated_at"], data["title"],
                             events=data.get("events", []), workflow=data.get("workflow"),
                             last_run_id=data.get("last_run_id"))
        with self.lock:
            self.sessions[sid] = session
        if data.get("chat_running"):
            try:
                info=WorkflowService.inspect_saved(self._run_dir(session))
                session.workflow=(read_saved(self._run_dir(session)/"workflow.json") or session.workflow)
                if session.workflow:
                    session.workflow["graph"]=dict(backend="langgraph",next_nodes=info["next_nodes"],checkpoint_id=info["checkpoint_id"],
                        finished=info["finished"],execution_status="finished" if info["finished"] else "interrupted")
                self.push(session,"tool_result",dict(tool_name="langgraph_control",content="服务曾退出，已找到LangGraph检查点，可单步或继续全部。"),persist=True)
            except ValueError:
                self.push(session,"chat_error",dict(error="该历史没有可恢复的LangGraph检查点，可查看记录或重新提交谱图。"),persist=True)
        return self.snapshot(session)

    def start(self, sid, text, *, single_step=False):
        session = self.get(sid)
        spectrum = parse_spectrum(text, spectrum_id="input-" + sid)
        with session.lock:
            if session.running:
                raise RuntimeError("当前会话仍在运行，请等待或中止")
            if not self.capacity.acquire(blocking=False):
                raise RuntimeError("已有两个workflow在运行，请稍后重试")
            session.running = True
            session.cancelled.clear()
            session.last_run_id = sid + "-" + uuid.uuid4().hex
            session.workflow = None
            session.call_stats = None
            session.runtime = {}
            session.title = f"{session.created_at} | workflow {spectrum.spectrum_id} m/z {spectrum.precursor_mz}"
            self.push(session, "user_message", {"content": text}, persist=True)

        return self._launch(session,spectrum=spectrum,single_step=single_step)

    def continue_run(self,sid,*,single_step=False):
        session=self.get(sid)
        with session.lock:
            if session.running:raise RuntimeError("当前会话仍在执行")
            info=WorkflowService.inspect_saved(self._run_dir(session))
            if info["finished"]:raise RuntimeError("该LangGraph运行已经结束，请新建运行")
            if not self.capacity.acquire(blocking=False):raise RuntimeError("已有两个workflow在运行，请稍后重试")
            session.running=True
            session.call_stats=None
            session.cancelled.clear()
            self.persist(session)
        return self._launch(session,spectrum=None,single_step=single_step)

    def _launch(self,session,*,spectrum,single_step):
        sid=session.session_id

        def worker():
            service = None
            try:
                def emit(kind, payload):
                    if service and kind in ("tool_result", "token_usage", "step_started"):
                        stats = call_statistics(dict(tool_calls=service.runner.records, model_calls=service.client.records))
                        with session.lock:
                            session.call_stats = stats
                            if kind == "step_started" and service.latest is not None:
                                if session.workflow is None:
                                    session.workflow = {}
                                session.workflow["state"] = service.latest.model_dump(mode="json")
                    if service and ("workflow_event" in payload or "graph_checkpoint" in payload):
                        with session.lock:
                            session.workflow = json.loads(json.dumps(service.bundle(), default=str))
                    self.push(session, kind, payload)

                service = self.service_factory(output_dir=self._run_dir(session), emit=emit,
                                               cancelled=session.cancelled.is_set)
                report = (service.run(spectrum,run_id=session.last_run_id,single_step=single_step) if spectrum is not None
                          else service.resume(run_id=session.last_run_id,single_step=single_step))
                self.push(session, "final_answer", {"content": report})
            except WorkflowInterrupted:
                self.push(session, "final_answer", {"content": "workflow已中止。已完成的阶段与调用记录保留；未验证部分不作结论。", "interrupted": True})
            except Exception as exc:
                self.push(session, "chat_error", {"error": f"{type(exc).__name__}: {exc}"})
            finally:
                with session.lock:
                    if service and service.latest is not None:
                        session.workflow = json.loads(json.dumps(service.bundle(), default=str))
                    session.running = False
                    self.push(session, "chat_turn_finished", {}, persist=True)
                self.capacity.release()

        threading.Thread(target=worker, daemon=True, name=f"workflow-{sid}").start()
        return {"accepted": True, "engine": "workflow", "run_id": session.last_run_id}

    def abort(self, sid):
        session = self.get(sid)
        session.cancelled.set()
        self.push(session, "tool_result", {"tool_name": "workflow_control", "content": "已请求中止；在途HTTP请求返回或超时后停止，不启动下一节点。"})
        return {"accepted": True}

    def delete(self, sid, *, history=False):
        session = self.get(sid)
        with session.lock:
            if session.running:
                raise RuntimeError("请先中止或等待运行结束")
        with self.lock:
            self.sessions.pop(sid, None)
        if history:
            # Delete only the exact server-owned history file, leaving run artifacts recoverable.
            (self.history_dir / sid / "session.json").unlink(missing_ok=True)
        return {"ok": True}


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=250000)
    execution_mode: Literal["auto","step"] = "auto"


def read_saved(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def create_workflow_app(*, config_path="config/default.py", result_dir="result/workflow",
                        history_dir="result/workflow_history", service_factory=None):
    project = Path(__file__).resolve().parents[2]
    resolve = lambda p: Path(p) if Path(p).is_absolute() else project / p
    manager = WorkflowSessions(config_path=resolve(config_path), result_dir=resolve(result_dir),
                               history_dir=resolve(history_dir), service_factory=service_factory)
    app = FastAPI(title="解谱 Agent LangGraph Workflow", version="0.21")
    app.state.workflow_manager = manager
    static = Path(__file__).parent / "static"
    workflow_static = Path(__file__).parent / "static_dev"
    app.mount("/static", StaticFiles(directory=static), name="static")
    app.mount("/workflow-assets", StaticFiles(directory=workflow_static), name="workflow-assets")

    def invoke(function, *args, **kwargs):
        try:
            return function(*args, **kwargs)
        except KeyError:
            raise HTTPException(404, "会话或文件不存在")
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        except RuntimeError as exc:
            raise HTTPException(409, str(exc))

    @app.get("/")
    def index():
        return FileResponse(workflow_static / "workflow-home.html")

    @app.get("/workflow/console")
    def console():
        html=(static/"index.html").read_text(encoding="utf-8")
        return HTMLResponse(html.replace("</body>",'<script src="/workflow-assets/workflow-controls.js"></script></body>'))

    @app.get("/workflow/graph")
    def graph_page():
        return FileResponse(workflow_static / "workflow-graph.html")

    @app.get("/api/workflow/setup")
    def setup():
        if service_factory is not None:
            return {"configured": True, "version": ENGINE_VERSION}
        try:
            settings = ModelSettings.from_config(manager.config_path)
        except (ValueError, OSError, KeyError):
            return {"configured": False, "version": ENGINE_VERSION}
        return {"configured": True, "version": ENGINE_VERSION, "model": settings.model}

    @app.post("/api/workflow/input/preview")
    def preview_spectrum(body: ChatRequest):
        spectrum = invoke(parse_spectrum, body.message, spectrum_id="input-check")
        return {"peak_count": len(spectrum.peaks), "precursor_mz": str(spectrum.precursor_mz),
                "adduct": spectrum.declared_adduct, "mass_convention": spectrum.mass_convention}

    @app.get("/api/workflow/graph")
    def graph_topology():
        return graph_presentation()

    @app.post("/api/workflow/records/inspect")
    async def inspect_record(request: Request):
        content = bytearray()
        async for chunk in request.stream():
            if len(content) + len(chunk) > 30 * 1024 * 1024:
                raise HTTPException(413, "记录文件超过30MB，请导入单次运行记录")
            content.extend(chunk)
        try:
            document = json.loads(content.decode("utf-8-sig"))
            return record_review(document)
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            raise HTTPException(400, f"无法读取运行记录：{exc}")

    @app.get("/api/bootstrap")
    def bootstrap():
        return {"engine": "workflow", "orchestration":"langgraph", "workflow_version": "0.21-input-warnings-peak-bindings", "memory_policy":manager.memory_defaults,
                "defaults": {"workspace_default": "", "memory_default": manager.memory_defaults["root"],
                "use_auto_workspace_by_default": True, "auto_workspace_option_disabled": True},
                "sub_agents": [{"name": "workflow", "description": "六阶段分析＋固定谱库检索", "default_selected": True}],
                "history_sessions": manager.history()}

    @app.get("/api/memory")
    def memory():
        return {"categories": [], "total": 0, "disabled": True}

    @app.get("/api/workflow/catalog")
    def workflow_catalog():
        from macfin.orchestration.llm.context_policy import workflow_catalog as catalog
        return catalog()

    @app.get("/api/workflow/predictions.csv")
    def prediction_table():
        path=invoke(export_prediction_csv,manager.result_dir)
        return FileResponse(path,media_type="text/csv; charset=utf-8",filename="predictions.csv")

    @app.post("/api/session")
    def create(payload: dict | None = None):
        return manager.create()

    @app.get("/api/session/{sid}")
    def snapshot(sid: str):
        return invoke(lambda: manager.snapshot(manager.get(sid)))

    @app.get("/api/session/{sid}/workflow")
    def workflow(sid: str):
        return invoke(lambda: manager.snapshot(manager.get(sid))["workflow"])

    @app.get("/api/session/{sid}/workflow/export")
    def workflow_export(sid: str):
        session = invoke(manager.get, sid)
        with session.lock:
            if not (session.workflow or {}).get("state"):
                raise HTTPException(409, "本会话尚无运行记录，请先提交谱图")
            document = invoke(export_record, session.workflow, running=session.running)
        return JSONResponse(document, headers={"Content-Disposition": f'attachment; filename="workflow-{sid}.json"'})

    @app.get("/api/session/{sid}/workflow/review")
    def workflow_review(sid: str, stage: str = Query(..., pattern=r"^(S[1-6]|R)$")):
        session = invoke(manager.get, sid)
        with session.lock:
            if not (session.workflow or {}).get("state"):
                raise HTTPException(409, "本会话尚无阶段记录")
            review = invoke(record_review, session.workflow)
        return dict(review=review["reviews"][stage], record_info=review["record_info"])

    @app.get("/api/session/{sid}/workflow/status")
    def workflow_status(sid:str):
        session=invoke(manager.get,sid)
        with session.lock:
            return dict(session_id=sid,chat_running=session.running,
                        graph=(session.workflow or {}).get("graph"),runtime=session.runtime,
                        visualization=execution_presentation(session.workflow,running=session.running,statistics=session.call_stats))

    @app.post("/api/session/{sid}/chat")
    def chat(sid: str, body: ChatRequest):
        return invoke(manager.start, sid, body.message,single_step=body.execution_mode=="step")

    @app.post("/api/session/{sid}/workflow/step")
    def step(sid:str):
        return invoke(manager.continue_run,sid,single_step=True)

    @app.post("/api/session/{sid}/workflow/resume")
    def resume(sid:str):
        return invoke(manager.continue_run,sid,single_step=False)

    @app.get("/api/session/{sid}/workflow/checkpoints")
    def checkpoints(sid:str):
        info=invoke(lambda:WorkflowService.inspect_saved(manager._run_dir(manager.get(sid))))
        return {key:info[key] for key in ("thread_id","checkpoint_id","next_nodes","finished","checkpoints")}

    @app.get("/api/session/{sid}/workflow/graph")
    def graph(sid:str):
        invoke(manager.get,sid)
        return graph_presentation()

    @app.post("/api/session/{sid}/chat/abort")
    def abort(sid: str):
        return invoke(manager.abort, sid)

    @app.get("/api/session/{sid}/agents")
    def agents(sid: str):
        return invoke(lambda: {"agents": manager.agents(manager.get(sid))})

    @app.get("/api/session/{sid}/tasks")
    def tasks(sid: str):
        invoke(manager.get, sid)
        return {"tasks": [], "task_read_state": {}}

    @app.get("/api/history")
    def history():
        return {"sessions": manager.history()}

    @app.post("/api/history/{sid}/load")
    def load(sid: str):
        return invoke(manager.load, sid)

    @app.delete("/api/history/{sid}")
    def delete_history(sid: str):
        invoke(manager.load, sid)
        return invoke(manager.delete, sid, history=True)

    @app.delete("/api/session/{sid}")
    def delete(sid: str):
        return invoke(manager.delete, sid)

    @app.get("/api/session/{sid}/events")
    async def events(sid: str, after_seq: int = Query(0, ge=0)):
        invoke(manager.get, sid)
        async def stream():
            cursor = after_seq
            while True:
                try:
                    session = manager.get(sid)
                    with session.lock:
                        pending = list(session.events[cursor:])
                except KeyError:
                    yield 'data: {"type":"session_closed"}\n\n'
                    break
                for event in pending:
                    if event["seq"] > cursor:
                        cursor = event["seq"]
                        shown = dict(event, payload=display_payload(event["payload"]))
                        yield "data: " + json.dumps(shown, ensure_ascii=False) + "\n\n"
                yield ": keepalive\n\n"
                await asyncio.sleep(.5)
        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.get("/api/session/{sid}/agents/{agent}/workspace-files")
    def workspace_files(sid: str, agent: str):
        session = invoke(manager.get, sid)
        directory = manager._run_dir(session)
        if not directory.is_dir():
            return {"files": []}
        return {"files": [p.name for p in directory.iterdir() if p.is_file() and p.name in
                          {"workflow.json", "tool_calls.json", "model_calls.json", "report.md","audit_report.md","evidence_index.json","graph.mmd","checkpoints.json","run.json","control_events.json","prediction_record.json","prediction_record.csv","prediction_export.json"}]}

    @app.get("/api/session/{sid}/agents/{agent}/memory-files")
    def memory_files(sid: str, agent: str):
        invoke(manager.get, sid)
        return {"files": {}, "disabled": True}

    @app.get("/api/session/{sid}/agents/{agent}/workspace-file-content")
    def file_content(sid: str, agent: str, path: str):
        session = invoke(manager.get, sid)
        if path not in {"workflow.json", "tool_calls.json", "model_calls.json", "report.md","audit_report.md","evidence_index.json","graph.mmd","checkpoints.json","run.json","control_events.json","prediction_record.json","prediction_record.csv","prediction_export.json"}:
            raise HTTPException(400, "仅允许读取本次workflow产物")
        file = manager._run_dir(session) / path
        if not file.is_file():
            raise HTTPException(404, "产物尚未生成")
        return {"content": file.read_text(encoding="utf-8-sig"), "path": path}

    @app.post("/api/session/{sid}/compress")
    @app.post("/api/session/{sid}/invoke-skill")
    def unsupported(sid: str):
        invoke(manager.get, sid)
        raise HTTPException(409, "workflow按阶段管理上下文，不支持ReAct压缩或手动自由调用skill")

    return app
