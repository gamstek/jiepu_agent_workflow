import contextvars
import os
import random
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from openai import OpenAI
from openai.types.chat import ChatCompletion, ChatCompletionMessage
from typing import Any, Callable, Dict, List, Optional, Union, TYPE_CHECKING

if TYPE_CHECKING:
    from ..constitution import Constitution

# Per-invocation context: carries invoke_id, task_id, and the log file path.
# Using ContextVar ensures concurrent calls in different threads/coroutines
# each see their own context without touching shared mutable state.
_invoke_ctx: contextvars.ContextVar[Optional[Dict[str, Any]]] = contextvars.ContextVar(
    "_invoke_ctx", default=None
)


class AgentInterruptedError(RuntimeError):
    """Raised when an agent invocation is interrupted by user request."""


class BaseAgent:
    @staticmethod
    def _get_invoke_ctx() -> Optional[Dict[str, Any]]:
        return _invoke_ctx.get()

    @staticmethod
    def _set_invoke_ctx(ctx: Optional[Dict[str, Any]]) -> "contextvars.Token":
        return _invoke_ctx.set(ctx)

    @staticmethod
    def _reset_invoke_ctx(token: "contextvars.Token"):
        _invoke_ctx.reset(token)

    def __init__(self,
                 base_url: str,
                 api_key: str,
                 model: str,
                 temperature: float = 0.7,
                 top_p: float = 0.95,
                 max_completion_tokens: int = 32768,
                 max_model_len: int = 131072,
                 max_retry: int = 5,
                 verbose: bool = False,
                 aprint_output_dir: Optional[str] = None,
                 debug_dir: Optional[str] = None,
                 constitution: Optional[Union[str, bool]] = None,
                 project_root: Optional[str] = None):
        """Initialize base LLM client.

        Args:
            constitution: None=自动发现, str=文件路径, False=禁用
            project_root: 项目根目录，用于宪法自动发现
        """
        self.client = OpenAI(base_url=base_url, api_key=api_key)
        self.model = model
        self.temperature = temperature
        self.top_p = top_p
        self.max_completion_tokens = max_completion_tokens
        self.max_model_len = max_model_len
        self.max_retry = max_retry if isinstance(max_retry, int) and max_retry > 0 else 5
        self.verbose = verbose
        self.last_usage: Optional[Dict[str, int]] = None
        self._interrupt_event = threading.Event()
        # 最近一次产生进展的时间戳：用于停滞检测（长时间无任何输出/事件视为卡死）
        self.last_activity_at = time.time()
        # LLM 请求是否在途：请求期间不算停滞（一次生成可能耗时几分钟，无事件属正常）
        self._in_llm_call = False
        self.event_listeners: List[Callable[[Dict[str, Any]], None]] = []
        self.aprint_output_dir = (
            os.path.abspath(aprint_output_dir) if isinstance(aprint_output_dir, str) and aprint_output_dir.strip() else None
        )
        self.aprint_output_file: Optional[str] = None
        self.debug_dir = (
            os.path.abspath(debug_dir) if isinstance(debug_dir, str) and debug_dir.strip() else None
        )

        # ── 宪法加载（框架层自动发现）──
        from ..constitution import resolve_constitution, Constitution as _C
        self.constitution: Optional[_C] = resolve_constitution(constitution, project_root=project_root)

        if self.aprint_output_dir is not None:
            os.makedirs(self.aprint_output_dir, exist_ok=True)
        if self.debug_dir is not None:
            os.makedirs(self.debug_dir, exist_ok=True)

    def _retry_delay_seconds(self, attempt: int, base_delay: float = 2.0) -> float:
        """Return exponential-backoff delay with jitter for the next retry."""
        exponent = max(0, attempt - 1)
        backoff = base_delay * (2 ** exponent)
        jitter = random.uniform(0, base_delay)
        return backoff + jitter

    def request_interrupt(self):
        """Set interrupt flag for current/future invocation checks."""
        self._interrupt_event.set()

    def clear_interrupt(self):
        """Clear interrupt flag."""
        self._interrupt_event.clear()

    def is_interrupted(self) -> bool:
        """Return whether interruption has been requested."""
        return self._interrupt_event.is_set()

    def _raise_if_interrupted(self):
        if self.is_interrupted():
            raise AgentInterruptedError("Request timeout")

    @contextmanager
    def _retry_context(self, attempt: int, max_retry: int):
        """Retry guard: suppress intermediate failures and re-raise final one."""
        try:
            yield
        except Exception as exc:
            self._raise_if_interrupted()
            if attempt >= max_retry:
                raise
            delay = self._retry_delay_seconds(attempt=attempt, base_delay=2.0)
            self.aprint(
                f"[Retry] attempt={attempt}/{max_retry} failed: {type(exc).__name__}: {exc}. "
                f"sleep={delay:.2f}s"
            )
            elapsed = 0.0
            step = 0.1
            while elapsed < delay:
                self._raise_if_interrupted()
                time.sleep(min(step, delay - elapsed))
                elapsed += step

    def touch_activity(self):
        """记录一次进展活动（LLM 响应、事件输出等），供停滞检测判断任务是否还在推进。"""
        self.last_activity_at = time.time()

    def add_event_listener(self, listener: Callable[[Dict[str, Any]], None]):
        """Register an event listener callback(event_dict)."""
        if callable(listener):
            self.event_listeners.append(listener)

    def clear_event_listeners(self):
        """Clear all registered event listeners."""
        self.event_listeners = []

    def emit_event(self, event_type: str, payload: Optional[Dict[str, Any]] = None):
        """Emit a structured runtime event to listeners; never raise to caller."""
        # 事件本身就是进展信号（即使没有监听者也要打点）
        self.touch_activity()
        if not self.event_listeners:
            return

        merged_payload = dict(payload or {})
        ctx = _invoke_ctx.get()
        if ctx is not None:
            if "invoke_id" not in merged_payload and ctx.get("invoke_id"):
                merged_payload["invoke_id"] = ctx["invoke_id"]
            if "task_id" not in merged_payload and ctx.get("task_id"):
                merged_payload["task_id"] = ctx["task_id"]

        event = {
            "type": str(event_type or "unknown"),
            "agent_name": str(getattr(self, "name", self.__class__.__name__)),
            "timestamp": self._timestamp(),
            "payload": merged_payload,
        }

        for listener in list(self.event_listeners):
            try:
                listener(event)
            except Exception:
                # Never let UI/event failures affect core agent execution.
                continue

    def _timestamp(self, for_filename: bool = False) -> str:
        """Return current timestamp string for display or filename usage."""
        fmt = "%Y%m%d_%H%M%S_%f" if for_filename else "%Y-%m-%d %H:%M:%S"
        return datetime.now().strftime(fmt)

    def _refresh_aprint_output_file(self, file_name: Optional[str] = None):
        """Create/reset a log file; support custom file name or absolute path."""
        output_file: Optional[str] = None

        custom_name = file_name.strip() if isinstance(file_name, str) else ""
        if custom_name:
            if os.path.isabs(custom_name):
                output_file = custom_name
            elif self.aprint_output_dir is not None:
                output_file = os.path.join(self.aprint_output_dir, custom_name)
            else:
                output_file = os.path.abspath(custom_name)
        elif self.aprint_output_dir is not None:
            output_file = os.path.join(self.aprint_output_dir, f"{self._timestamp(for_filename=True)}.log")

        if output_file is None:
            self.aprint_output_file = None
            return

        output_dir = os.path.dirname(output_file)
        if output_dir:
            os.makedirs(output_dir, exist_ok=True)
        with open(output_file, "a", encoding="utf-8"):
            pass
        self.aprint_output_file = output_file

    def _write_debug_log(self, input_messages: List[dict], output_message: ChatCompletionMessage):
        """Write a concise per-call debug file with highlighted role/content."""
        if self.debug_dir is None:
            return

        raw_name = str(getattr(self, "name", self.__class__.__name__) or self.__class__.__name__)
        safe_name = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in raw_name).strip("_")
        if not safe_name:
            safe_name = self.__class__.__name__
        debug_file = os.path.join(self.debug_dir, safe_name, f"{self._timestamp(for_filename=True)}.txt")
        os.makedirs(os.path.dirname(debug_file), exist_ok=True)

        with open(debug_file, "w", encoding="utf-8") as fp:
            fp.write("========== INPUT_MESSAGE ==========" + "\n")
            for idx, msg in enumerate(input_messages, start=1):
                role = str(msg.get("role", "<MISSING_ROLE>"))
                content = msg.get("content")
                fp.write(f"\n[[{idx}]] ROLE: {role}\n")
                fp.write("CONTENT:\n\n")
                fp.write(content + "\n")
                fp.write("-" * 50 + "\n")

            fp.write("\n========== OUTPUT_MESSAGE ==========" + "\n")
            out_content = output_message.content
            full_call = output_message.tool_calls
            fp.write("CONTENT:\n")
            fp.write(out_content + "\n")
            if full_call:
                fp.write("\nTOOL_CALLS:\n")
                for call in full_call:
                    func_info = call.function
                    name = func_info.name
                    args = func_info.arguments
                    fp.write(f"- {name}({args})\n")

    def aprint(self, string: str):
        """Print (optional) and append a timestamped log line to the output file."""
        formatted = f"[{self._timestamp()}] {string}"
        if self.verbose:
            print(formatted)
        # Use per-invocation log file from context if available; otherwise fall back
        # to the instance-level file (e.g. invoke() / non-dispatch callers).
        ctx = _invoke_ctx.get()
        log_file = (ctx.get("log_file") if ctx is not None else None) or self.aprint_output_file
        if log_file is not None:
            with open(log_file, "a", encoding="utf-8") as fp:
                fp.write(formatted + "\n")
        self.emit_event(
            "log",
            {
                "content": str(string),
            },
        )
    
    def generate(self,
                 messages: List[dict], 
                 tools: List[dict] = None,
                 return_raw: bool = False,
                 print_token: bool = True) -> ChatCompletion | ChatCompletionMessage:
        """Call chat completion API and track token usage metadata."""
        request_kwargs: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "top_p": self.top_p,
            "max_completion_tokens": self.max_completion_tokens,
        }
        if tools is not None:
            request_kwargs["tools"] = tools
            request_kwargs["tool_choice"] = "auto"

        response: Optional[ChatCompletion] = None
        self._in_llm_call = True
        try:
            for attempt in range(1, self.max_retry + 1):
                self._raise_if_interrupted()
                with self._retry_context(attempt=attempt, max_retry=self.max_retry):
                    response = self.client.chat.completions.create(**request_kwargs)
                if response is not None:
                    break
        finally:
            self._in_llm_call = False

        if response is None:
            raise RuntimeError("Failed to get chat completion after retries.")
        self._raise_if_interrupted()

        usage = getattr(response, "usage", None)
        prompt_tokens = getattr(usage, "prompt_tokens", None)
        completion_tokens = getattr(usage, "completion_tokens", None)
        total_tokens = getattr(usage, "total_tokens", None)
        max_completion_tokens = (
            self.max_completion_tokens if isinstance(self.max_completion_tokens, int) else None
        )
        max_model_len = self.max_model_len if isinstance(self.max_model_len, int) else None
        if usage is None:
            self.last_usage = None
        else:
            self.last_usage = {
                "prompt_tokens": prompt_tokens if isinstance(prompt_tokens, int) else 0,
                "completion_tokens": completion_tokens if isinstance(completion_tokens, int) else 0,
                "total_tokens": total_tokens if isinstance(total_tokens, int) else 0,
            }

        self.emit_event(
            "token_usage",
            {
                "prompt_tokens": prompt_tokens if isinstance(prompt_tokens, int) else None,
                "completion_tokens": completion_tokens if isinstance(completion_tokens, int) else None,
                "total_tokens": total_tokens if isinstance(total_tokens, int) else None,
                "max_completion_tokens": max_completion_tokens,
                "max_model_len": max_model_len,
            },
        )

        if print_token:
            self.aprint(
                "[Token Usage] "
                f"prompt_tokens={prompt_tokens}, "
                f"completion_tokens={completion_tokens}, "
                f"total_tokens={total_tokens}"
            )
        
        self._write_debug_log(input_messages=messages, output_message=response.choices[0].message)

        if return_raw:
            return response
        else:
            return response.choices[0].message

    def invoke(self, messages: List[dict], return_raw: bool = False) -> ChatCompletion | ChatCompletionMessage:
        """Single-shot invoke with fresh per-call output log file."""
        self._refresh_aprint_output_file()
        return self.generate(messages, return_raw=return_raw)
