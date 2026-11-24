import os
import json
import re
import shlex
from typing import Any, Callable, Dict, List, Optional, Union, TYPE_CHECKING

from .base_agent import AgentInterruptedError, BaseAgent, _invoke_ctx
from ..tools import PersistentTerminal

if TYPE_CHECKING:
    from ..constitution import Constitution


# Skill rules 内联阈值：rules/*.md 总量超过该值时不做内联（超大 skill
# 如 msms-decode 388K 塞进会话上下文会挤占解谱预算），保持原行为——
# 只给 SKILL.md 指引，由模型自行决定是否二次读取。
SKILL_RULES_INLINE_MAX_CHARS = 40000


class ToolAgent(BaseAgent):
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
                 tools: Optional[List[dict]] = None,
                 tool_functions: Optional[Dict[str, Callable[..., Any]]] = None,
                 tool_requires_terminal: Optional[Dict[str, str]] = None,
                 bind_terminal: bool = False,
                 terminal_shell: str = "/bin/bash",
                 terminal_cwd: Optional[str] = None,
                 workspace: Optional[str] = None,
                 memory: Optional[str] = None,
                 terminal_init_commands: Optional[List[str]] = None,
                 terminal_safe_mode: bool = True,
                 terminal_blocked_command_patterns: Optional[List[str]] = None,
                 skill_dirs: Optional[List[str]] = None,
                 agent_prompt: Optional[str] = None,
                 name: Optional[str] = None,
                 description: Optional[str] = None,
                 tool_truncate_threshold: Optional[float] = 0.3,
                 max_print_chars: Optional[int] = None,
                 aprint_output_dir: Optional[str] = None,
                 debug_dir: Optional[str] = None,
                 constitution: Optional[Union[str, bool]] = None,
                 project_root: Optional[str] = None):
        """Initialize tool-enabled agent.

        Args:
            constitution: None=自动发现, str=文件路径, False=禁用
            project_root: 项目根目录，用于宪法自动发现
        """
        super().__init__(
            base_url=base_url,
            api_key=api_key,
            model=model,
            temperature=temperature,
            top_p=top_p,
            max_completion_tokens=max_completion_tokens,
            max_model_len=max_model_len,
            max_retry=max_retry,
            verbose=verbose,
            aprint_output_dir=aprint_output_dir,
            debug_dir=debug_dir,
            constitution=constitution,
            project_root=project_root,
        )

        self.terminal: Optional[PersistentTerminal] = None
        self.name = (name or self.__class__.__name__).strip() or self.__class__.__name__
        self.description = (description or "").strip()
        self.max_print_chars = max_print_chars if isinstance(max_print_chars, int) and max_print_chars > 0 else None
        self.tool_truncate_threshold = tool_truncate_threshold if isinstance(tool_truncate_threshold, (int, float)) and 0 < tool_truncate_threshold <= 1 else 0.3
        self.tools: List[dict] = list(tools or [])
        self.tool_functions: Dict[str, Callable[..., Any]] = dict(tool_functions or {})
        self.workspace = (
            os.path.abspath(workspace)
            if isinstance(workspace, str) and workspace.strip()
            else None
        )
        self.memory = (
            os.path.abspath(memory)
            if isinstance(memory, str) and memory.strip()
            else (
                os.path.join(self.workspace, "memory")
                if self.workspace is not None
                else None
            )
        )
        # value is the kwarg name used to inject terminal_run into the tool.
        self.tool_requires_terminal: Dict[str, str] = dict(tool_requires_terminal or {})
        self.skill_infos: Dict[str, Dict[str, str]] = {}
        self.agent_prompt = agent_prompt or ""

        for name, func in self.tool_functions.items():
            self._bind_terminal_requirement_if_needed(name, func)

        self._ensure_default_execute_tool()
        for skill_dir in (skill_dirs or []):
            self._register_skill(skill_dir)

        if bind_terminal:
            self.bind_terminal(
                shell=terminal_shell,
                cwd=self.workspace if self.workspace is not None else terminal_cwd,
                workspace=self.workspace,
                memory=self.memory,
                init_commands=terminal_init_commands,
                safe_mode=terminal_safe_mode,
                blocked_command_patterns=terminal_blocked_command_patterns,
            )

    def aprint(self, string: str):
        """Agent-scoped aprint with optional clipping, console output, and file append."""
        full_text = str(string)
        print_text = full_text
        if self.max_print_chars is not None and len(print_text) > self.max_print_chars:
            half = self.max_print_chars // 2
            if half <= 0:
                print_text = print_text[: self.max_print_chars]
            else:
                print_text = f"{print_text[:half]} ... {print_text[-half:]}"

        timestamp = self._timestamp()
        formatted = f"[{timestamp}] [{self.name}] {print_text}"
        formatted_full = f"[{timestamp}] [{self.name}] {full_text}"
        if self.verbose:
            print(f"\n{formatted}")
        # Prefer per-invocation log file from context; fall back to instance-level file.
        ctx = _invoke_ctx.get()
        log_file = (ctx.get("log_file") if ctx is not None else None) or self.aprint_output_file
        if log_file is not None:
            with open(log_file, "a", encoding="utf-8") as fp:
                fp.write(formatted_full + "\n")
        self.emit_event(
            "log",
            {
                "content": full_text,
                "display_content": print_text,
                "is_clipped": print_text != full_text,
            },
        )

    def _parse_skill_markdown(self, skill_md_text: str, fallback_name: str) -> Dict[str, str]:
        """Parse SKILL.md frontmatter and body into normalized metadata."""
        text = skill_md_text or ""
        normalized = text.replace("\r\n", "\n")

        name = fallback_name
        description = f"Load and use skill: {fallback_name}."
        body = normalized

        if normalized.startswith("---\n"):
            # Frontmatter block: --- ... ---
            end_index = normalized.find("\n---\n", 4)
            if end_index != -1:
                frontmatter = normalized[4:end_index]
                body = normalized[end_index + 5 :].lstrip("\n")

                for line in frontmatter.split("\n"):
                    stripped = line.strip()
                    if not stripped or stripped.startswith("#") or ":" not in stripped:
                        continue
                    key, value = stripped.split(":", 1)
                    key = key.strip().lower()
                    value = value.strip().strip('"').strip("'")
                    if key == "name" and value:
                        name = value
                    elif key == "description" and value:
                        description = value

        return {
            "name": name,
            "description": description,
            "body": body,
        }

    def _skill_tool_schema(self, name: str, description: str) -> dict:
        """Build function-tool schema entry for a registered skill."""
        return {
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": {
                    "type": "object",
                    "properties": {},
                    "required": [],
                },
            },
        }

    def _load_skill_rules(self, skill_dir: str) -> str:
        """Read skill_dir/rules/*.md into one text block (with size cap).

        让具体规则随 skill 调用直接进入模型上下文，而不是只给 SKILL.md
        索引让模型自行决定是否二次读取——否则模型会跳过规则文件凭记忆
        作答（如 ZGC0264 用幻觉的 C3O2 规则把 Genistein 判错母核）。
        读取失败或总量超阈值返回空串（调用方不内联，行为不变）。
        """
        rules_dir = os.path.join(skill_dir, "rules")
        if not os.path.isdir(rules_dir):
            return ""
        try:
            md_files = sorted(
                name for name in os.listdir(rules_dir)
                if name.lower().endswith(".md")
            )
        except OSError:
            return ""
        blocks: List[str] = []
        for name in md_files:
            try:
                with open(os.path.join(rules_dir, name), "r", encoding="utf-8") as fp:
                    text = fp.read()
            except OSError:
                continue
            blocks.append(f"--- {name} ---\n{text}")
        full = "\n\n".join(blocks)
        if len(full) > SKILL_RULES_INLINE_MAX_CHARS:
            return ""
        return full

    def _make_skill_tool(self, skill_name: str) -> Callable[..., str]:
        """Create callable that activates skill context and returns guidance."""
        def _skill_tool(**_ignored_kwargs: Any) -> str:
            """Switch terminal cwd to skill dir and return SKILL guidance text."""
            info = self.skill_infos[skill_name]
            skill_dir = info["dir"]
            if self.terminal is None:
                self.bind_terminal()

            cd_output = self.execute(f"cd {shlex.quote(skill_dir)} && pwd", timeout=30)
            parts = [
                f"[Skill Activated] {skill_name}",
                f"[Skill Directory] {skill_dir}",
                f"[Terminal CWD]\n{cd_output}",
                f"[Skill Guidance]\n{info['body']}",
            ]
            # 规则内联：rules/*.md 原文直接给出，模型无需（也不依赖）二次读取
            if info.get("rules"):
                parts.append(f"[Skill Rules]\n{info['rules']}")
            return "\n\n".join(parts)

        return _skill_tool

    def _register_skill(self, skill_dir: str):
        """Validate and register one skill as a callable tool."""
        abs_dir = os.path.abspath(skill_dir)
        skill_md = os.path.join(abs_dir, "SKILL.md")
        if not os.path.isdir(abs_dir):
            raise ValueError(f"Skill directory does not exist: {skill_dir}")
        if not os.path.isfile(skill_md):
            raise ValueError(f"SKILL.md not found in skill directory: {skill_dir}")

        with open(skill_md, "r", encoding="utf-8") as fp:
            parsed = self._parse_skill_markdown(fp.read(), fallback_name=os.path.basename(abs_dir))

        skill_name = parsed["name"]
        if skill_name in self.tool_functions:
            raise ValueError(f"Skill tool name conflicts with existing tool: {skill_name}")

        self.skill_infos[skill_name] = {
            "dir": abs_dir,
            "description": parsed["description"],
            "body": parsed["body"],
            "rules": self._load_skill_rules(abs_dir),
        }
        self.tool_functions[skill_name] = self._make_skill_tool(skill_name)
        self.tools.append(self._skill_tool_schema(skill_name, parsed["description"]))

    def _get_terminal_cwd_for_prompt(self) -> str:
        """Get terminal cwd text shown in runtime prompt context."""
        if self.terminal is None:
            return f"(terminal not started yet; default cwd: {os.getcwd()})"

        pwd_output = self.execute("/pwd", timeout=5)
        if not pwd_output or pwd_output.startswith("Timeout") or pwd_output.startswith("Exit code"):
            return "(failed to resolve cwd from terminal)"
        return pwd_output.strip()

    def _build_runtime_system_prompt(self, invoke_system_prompt: str) -> str:
        """Compose dynamic system prompt.

        Prompt 层级（从高到低）：
          [CONSTITUTION] ← 系统最高准则（框架自动注入）
          [Agent Description]
          [0] Agent-level Prompt
          [0b] Invocation System Prompt
          [1] Tool Usage Guidance
          [2] Skill-as-Tool Guidance
          [3] Execute/Terminal Context
          [3b] Workspace Write Policy
        """
        sections: List[str] = []

        # Level 0: Constitution（框架自动注入，最高优先级）
        if self.constitution is not None and not self.constitution.is_empty:
            sections.append(self.constitution.format_for_prompt())

        if self.description:
            sections.append(
                "[Agent Description]\n"
                f"{self.description}"
            )

        if self.agent_prompt:
            sections.append(
                "[0] Agent-level Prompt (provided at construction)\n"
                f"{self.agent_prompt}"
            )

        if invoke_system_prompt:
            sections.append(
                "[0b] Invocation System Prompt\n"
                f"{invoke_system_prompt}"
            )

        sections.append(
            "[1] Tool Usage Guidance\n"
            "- Prefer tool calls for factual or executable subtasks.\n"
            "- If tools are available for a step, call the right tool instead of guessing.\n"
            "- After each tool result, reason on the observation and decide next action."
        )

        sections.append(
            "[1b] Convergence Rules\n"
            "- Your reply must be a finished conclusion backed by evidence; never answer with "
            "unfinished thinking such as repeated 'let me reconsider' phrases.\n"
            "- Never re-examine a hypothesis you have already checked; cite the previous result instead.\n"
            "- If evidence is insufficient, give the most probable conclusion with its confidence "
            "and the remaining uncertainty.\n"
        )

        sections.append(
            "[1c] Hypothesis Management (structure elucidation)\n"
            "- Before any conclusion, enumerate at least 3 mutually exclusive candidate skeleton "
            "classes (e.g. flavone / flavanone / isoflavone / chalcone / C-glycoside / O-glycoside / "
            "terpenoid / etc.). Never start from a single hypothesis and never keep testing variations "
            "of one favored class.\n"
            "- Evaluate each candidate with tools, not mental arithmetic. When several candidate "
            "skeleton classes compete, call evaluate_structure_hypotheses ONCE with all candidates "
            "and use its verdict table as the decision; it checks aglycone DBE ranges, RDA ions, "
            "C-/O-glycoside diagnostic losses objectively.\n"
            "- A failed check is a REJECTION. If a candidate fails twice (mass mismatch, or DBE outside "
            "its class range, e.g. flavone aglycone requires DBE>=10), mark it REJECTED with the reason "
            "and never revisit it. Do not vary substituents to force a match.\n"
            "- Maintain one candidate table (candidate | evidence for | evidence against | verdict | "
            "confidence). Your final answer must reference this table.\n"
            "- The goal is the most probable conclusion with a confidence level, not necessarily a "
            "unique structure. If evidence is insufficient, state the best guess, its confidence, and "
            "the key unresolved questions.\n"
            "- Peak audit before concluding: every fragment with relative intensity >3% must get an "
            "assignment (ion formula + channel); a strong peak (>=5%) with no assignment means the "
            "evidence chain has a hole - stop and fill it before outputting a final report.\n"
            "- Check ion polarity before using any diagnostic ion: channels with a minus superscript "
            "(e.g. 0,3B- 133.0294) are negative-ion only and must not be used as exclusion evidence "
            "in positive-ion spectra.\n"
            "- For discriminating channels, compare relative intensity ratios against the scoring "
            "fragment tables (e.g. I(215)/I(153) ~= 0.82 vs genistein 15/18 from the paper), not just "
            "presence/absence.\n"
        )

        if self.skill_infos:
            skill_lines = []
            for skill_name, info in self.skill_infos.items():
                skill_lines.append(f"- {skill_name}: {info['description']}")

            sections.append(
                "[2] Skill-as-Tool Guidance\n"
                "- Skills are special tools: name/description are exposed before call.\n"
                "- Call a matching skill first when user intent overlaps.\n"
                "- The skill call returns full SKILL guidance; then follow it with other tools.\n"
                "Available skills:\n"
                + "\n".join(skill_lines)
            )

        cwd = self._get_terminal_cwd_for_prompt()
        sections.append(
            "[3] Execute/Terminal Context\n"
            "- `execute` runs commands in a persistent terminal session.\n"
            "- The terminal remains mounted across steps.\n"
            "- Assume required Python environment and third-party libraries are available there.\n"
            f"- Current terminal cwd: {cwd}"
        )

        if self.workspace:
            sections.append(
                "[3b] Workspace Write Policy\n"
                f"- WORKSPACE is set to: {self.workspace}\n"
                "- Treat this as a soft constraint: keep all file writes under $WORKSPACE whenever possible.\n"
                "- Prefer explicit write paths like: `cat file > $WORKSPACE/output.txt`.\n"
                "- Before writing, first check target path and avoid accidental writes outside $WORKSPACE.\n"
                "- Skills may switch cwd; still prioritize writing outputs back into $WORKSPACE."
            )

        return "\n\n".join(sections)

    def register_tool_functions(self, tool_functions: Dict[str, Callable[..., Any]]):
        """Register/override tool callables and auto-bind terminal injection metadata."""
        self.tool_functions.update(tool_functions)
        for name, func in (tool_functions or {}).items():
            self._bind_terminal_requirement_if_needed(name, func)

    def bind_tool_to_terminal(self, tool_name: str, inject_arg_name: str = "execute"):
        """Mark tool so terminal execute callable is injected to a specific arg."""
        self.tool_requires_terminal[tool_name] = inject_arg_name

    def _bind_terminal_requirement_if_needed(self, name: str, func: Callable[..., Any]):
        """Detect and apply tool function terminal-injection annotations."""
        if getattr(func, "__requires_terminal__", False):
            inject_key = getattr(func, "__terminal_inject_arg_name__", "execute")
            self.tool_requires_terminal.setdefault(name, inject_key)

    def _execute_tool_schema(self) -> dict:
        """Return schema for built-in execute terminal tool."""
        return {
            "type": "function",
            "function": {
                "name": "execute",
                "description": "Execute a command in the agent's persistent terminal.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": {
                            "type": "string",
                            "description": "Shell command or control command like /pwd, /refresh, /new.",
                        },
                        "timeout": {
                            "type": "integer",
                            "description": "Timeout in seconds.",
                            "default": 300,
                            "minimum": 1,
                        },
                    },
                    "required": ["command"],
                },
            },
        }

    def _ensure_default_execute_tool(self):
        """Ensure execute tool callable and schema exist exactly once."""
        if "execute" not in self.tool_functions:
            self.tool_functions["execute"] = self.execute

        has_execute_schema = any(
            isinstance(tool, dict)
            and tool.get("type") == "function"
            and isinstance(tool.get("function"), dict)
            and tool.get("function", {}).get("name") == "execute"
            for tool in self.tools
        )
        if not has_execute_schema:
            self.tools.append(self._execute_tool_schema())

    def bind_terminal(
        self,
        shell: str = "/bin/bash",
        cwd: Optional[str] = None,
        workspace: Optional[str] = None,
        memory: Optional[str] = None,
        init_commands: Optional[List[str]] = None,
        safe_mode: bool = True,
        blocked_command_patterns: Optional[List[str]] = None,
    ):
        """Create or recreate persistent terminal binding with given options."""
        if self.terminal is not None:
            self.terminal.close()

        workspace_dir = (
            os.path.abspath(workspace)
            if isinstance(workspace, str) and workspace.strip()
            else self.workspace
        )
        memory_dir = (
            os.path.abspath(memory)
            if isinstance(memory, str) and memory.strip()
            else (
                os.path.join(workspace_dir, "memory")
                if workspace_dir is not None
                else self.memory
            )
        )
        terminal_cwd = workspace_dir if workspace_dir is not None else cwd

        self.workspace = workspace_dir
        self.memory = memory_dir

        self.terminal = PersistentTerminal(
            shell=shell,
            cwd=terminal_cwd,
            workspace=workspace_dir,
            memory=memory_dir,
            init_commands=init_commands,
            safe_mode=safe_mode,
            blocked_command_patterns=blocked_command_patterns,
        )

    def execute(self, command: str, timeout: int = 300) -> str:
        """Run command in persistent terminal; auto-create terminal when absent."""
        if self.terminal is None:
            self.bind_terminal()
        return self.terminal.handle_command(command, timeout=timeout)

    def execute_tool(self,
                     tool_name: str,
                     args: Dict[str, Any],
                     tool_functions: Optional[Dict[str, Callable[..., Any]]] = None) -> str:
        """Dispatch tool call and inject execute callable for terminal-aware tools."""
        active_tool_functions = tool_functions or self.tool_functions

        if tool_name not in active_tool_functions:
            return "Tool not found, please check the tool name and try again."

        func = active_tool_functions[tool_name]
        call_args = dict(args)

        if tool_name in self.tool_requires_terminal:
            inject_key = self.tool_requires_terminal[tool_name]
            if inject_key not in call_args:
                call_args[inject_key] = self.execute

        try:
            result = func(**call_args)
        except ValueError as exc:
            # 参数校验错误（实测：delta_mass 传 '301.0703-286.0468'、候选类别
            # 不在枚举里等）——作为 observation 返回，模型修正参数后可继续，
            # 不升级成整轮 chat_error 导致解谱结果丢失。
            return f"[工具参数错误] {exc} 请按工具说明修正参数后重新调用。"
        except TypeError as exc:
            return f"[工具调用错误] {exc} 请检查参数名与类型后重新调用。"
        result = str(result) if result is not None else ""
        
        if len(result) > self.max_model_len * self.tool_truncate_threshold:
            result = result[: int(self.max_model_len * self.tool_truncate_threshold)] + "\n...[output clipped]"
        
        return result

    def close_terminal(self):
        """Close and clear the persistent terminal instance."""
        if self.terminal is not None:
            self.terminal.close()
            self.terminal = None

    def _looks_like_loop_answer(self, text: str) -> bool:
        """回答本身是否为重复循环文本（'让我重新审视/重新考虑/让我检查'式）。

        实测校准：正常回答中"让我"开头句子 0-2 个，循环回答 750+ 个
        （整个回答就是循环文本，被当作最终答案直接输出）。阈值 3 与
        真实数据间隔极大，不会误伤正常回答。
        """
        if not text:
            return False
        sentences = [s.strip() for s in re.split(r"[。！？!?\n]", text) if s.strip()]
        loop_sentences = sum(1 for s in sentences if s.startswith("让我"))
        return loop_sentences >= 3

    def _is_token_budget_reached(self, ratio: float = 0.9) -> bool:
        """Check whether latest response token usage reaches configured threshold."""
        if not isinstance(self.max_model_len, int) or self.max_model_len <= 0 or not self.last_usage:
            return False

        total_tokens = self.last_usage.get("total_tokens")
        if not isinstance(total_tokens, int):
            return False

        threshold = max(1, int(self.max_model_len * ratio))
        return total_tokens >= threshold

    def compress_conversation(self, messages: List[dict], rebirth_user_prompt: Optional[str] = None) -> Dict[str, str]:
        """Compress current session messages into rebirth-style prompt trio."""
        history = list(messages or [])
        system_prompt = ""
        if history and str(history[0].get("role") or "") == "system":
            system_prompt = str(history[0].get("content") or "")
            history = history[1:]

        default_rebirth_user_prompt = (
            "你已经新生了，带着前世的记忆。"
            "以下是你压缩后的历史记忆，请在后续对话中继承关键目标、用户偏好、约束条件、"
            "已完成结论与未完成事项，并自然承接下一步任务。"
        )
        rebirth_prompt = str(rebirth_user_prompt or default_rebirth_user_prompt)

        if not history:
            summary = "暂无可压缩的历史会话内容。"
        else:
            prepared_history = str(history)
            compression_system = (
                "你是会话压缩器。"
                "你的任务是将会话压缩成可续写的高质量记忆，输出中文纯文本。"
                "必须满足："
                "1) 近处消息更清晰，越新的内容越具体。"
                "2) 工具消息多省略，只保留关键结论、关键数据和关键失败原因。"
                "3) 全面概括，不遗失关键点（目标、约束、用户偏好、事实、已完成结论、未完成任务）。"
                "4) 抓住重点并承接下文，明确下一步建议。"
                "不要输出 JSON，不要输出额外解释。"
            )
            compression_user = (
                "请压缩以下会话（不含 system prompt）：\n"
                f"{json.dumps(prepared_history, ensure_ascii=False)}"
            )

            response = self.generate(
                messages=[
                    {"role": "system", "content": compression_system},
                    {"role": "user", "content": compression_user},
                ],
                tools=None,
            )
            summary = str(getattr(response, "content", None) or "").strip()
            if not summary:
                summary = "历史会话已压缩，但未生成有效摘要。"

        assistant_prompt = f"我的压缩后的记忆如下：\n{summary}"
        return {
            "system_prompt": system_prompt,
            "user_prompt": rebirth_prompt,
            "assistant_prompt": assistant_prompt,
            "summary": summary,
        }
    
    def react_invoke(self,
                     messages: List[dict],
                     tools: Optional[List[dict]] = None,
                     tool_functions: Optional[Dict[str, Callable[..., Any]]] = None,
                     max_steps: int = 100,
                     return_messages: bool = False,
                     invoke_id: Optional[str] = None,
                     task_id: Optional[str] = None) -> Any:
        """Run ReAct loop with tool execution until final answer or step/token limits."""
        # Build a per-invocation log file so that concurrent invocations of the same
        # agent write to separate files instead of racing on self.aprint_output_file.
        if invoke_id and self.aprint_output_dir is not None:
            inv_log_dir = os.path.join(self.aprint_output_dir, "invocations")
            os.makedirs(inv_log_dir, exist_ok=True)
            inv_log_file = os.path.join(inv_log_dir, f"{invoke_id}.log")
            with open(inv_log_file, "w", encoding="utf-8"):
                pass
        elif self.aprint_output_dir is not None:
            inv_log_dir = self.aprint_output_dir
            os.makedirs(inv_log_dir, exist_ok=True)
            inv_log_file = os.path.join(inv_log_dir, f"{self._timestamp(for_filename=True)}.log")
            with open(inv_log_file, "w", encoding="utf-8"):
                pass
        else:
            inv_log_file = None

        ctx_token = _invoke_ctx.set({
            "invoke_id": invoke_id or "",
            "task_id": task_id or "",
            "log_file": inv_log_file,
        })
        try:
            return self._react_invoke_inner(
                messages=messages,
                tools=tools,
                tool_functions=tool_functions,
                max_steps=max_steps,
                return_messages=return_messages,
            )
        finally:
            _invoke_ctx.reset(ctx_token)

    def _react_invoke_inner(self,
                     messages: List[dict],
                     tools: Optional[List[dict]] = None,
                     tool_functions: Optional[Dict[str, Callable[..., Any]]] = None,
                     max_steps: int = 100,
                     return_messages: bool = False) -> Any:
        """Internal ReAct loop (called within established invocation context)."""
        self.emit_event(
            "invoke_started",
            {
                "max_steps": max_steps,
            },
        )
        messages = list(messages)
        invoke_system_prompt = ""
        if messages and messages[0].get("role") == "system":
            invoke_system_prompt = messages[0].get("content") or ""
            messages = messages[1:]

        active_tools = tools if tools is not None else self.tools
        active_tool_functions = tool_functions if tool_functions is not None else self.tool_functions

        if not active_tools:
            raise ValueError("No tools provided. Pass tools to react_invoke or initialize ToolAgent with tools.")
        if not active_tool_functions:
            raise ValueError(
                "No tool_functions provided. Pass tool_functions to react_invoke or initialize ToolAgent with tool_functions."
            )
        
        # 退化循环检测：同一工具+同一参数连续重复调用（如对同一假设反复验算）。
        # 第 _REPEAT_NUDGE_LIMIT 次重复注入收敛指令（不执行工具），
        # 第 _REPEAT_HARD_LIMIT 次仍重复则终止任务——实测曾同一工具调用 355 次、
        # 单任务耗时 2 小时，重复计算不会产生新信息
        _REPEAT_NUDGE_LIMIT = 3
        _REPEAT_HARD_LIMIT = 5
        repeat_counts: Dict[str, int] = {}

        # 回答级循环检测：回答本身是重复循环文本（"让我重新审视…"链）时，
        # 注入收敛指令再给一次机会，仍循环则终止任务
        loop_nudged = False

        current_step = 1
        token_budget_reached = False

        while current_step <= max_steps:
            self._raise_if_interrupted()
            self.emit_event(
                "step_started",
                {
                    "step": current_step,
                    "max_steps": max_steps,
                },
            )
            last_message = messages[-1]
            last_role = last_message["role"]

            if last_role in ("user", "tool"):
                self._raise_if_interrupted()
                # 如果上一个消息是用户输入或工具结果，先让模型继续思考
                runtime_prompt = self._build_runtime_system_prompt(invoke_system_prompt)
                request_messages = [{"role": "system", "content": runtime_prompt}] + messages
                # 标记一次进展活动（配合停滞检测：长时间无事件且不在 LLM 请求中 → 判定卡死）
                self.touch_activity()
                response = self.generate(request_messages, active_tools)
                messages.append(json.loads(response.to_json(exclude_none=True)))
            
            last_message = messages[-1]
            last_role = last_message["role"]

            if last_role != "assistant":
                raise ValueError(f"Unknown message role: {last_role}")

            tool_calls = last_message.get("tool_calls") or []

            # 1️⃣ 如果模型要调用工具
            if tool_calls:
                if last_message.get("content"):
                    self.aprint(f"[Observation Before Action]\n{last_message['content']}")
                    self.emit_event(
                        "reasoning",
                        {
                            "step": current_step,
                            "content": str(last_message.get("content") or ""),
                        },
                    )
                elif last_message.get("reasoning_content"):
                    self.aprint(f"[Reasoning Before Action]\n{last_message['reasoning_content']}")
                    self.emit_event(
                        "reasoning",
                        {
                            "step": current_step,
                            "content": str(last_message.get("reasoning_content") or ""),
                        },
                    )

                for tool_call in tool_calls:
                    self._raise_if_interrupted()
                    function_info = tool_call.get("function", {})
                    name = function_info.get("name")
                    raw_args = function_info.get("arguments") or "{}"

                    # LLM 可能生成截断/非法的参数 JSON（如 '{"ionization": "[M+H]+"'），
                    # 解析失败会让整个会话崩溃（chat_error），这里先轻量修复再自愈
                    args = None
                    parse_error = ""
                    try:
                        args = json.loads(raw_args)
                    except json.JSONDecodeError as exc:
                        parse_error = str(exc)
                        for suffix in ("}", "]}"):
                            try:
                                args = json.loads(raw_args + suffix)
                                parse_error = ""
                                break
                            except json.JSONDecodeError:
                                continue

                    if args is None:
                        # 修复失败：把错误反馈给模型重新生成，不执行工具、不中断会话
                        self.aprint(f"[Action 参数解析失败] {name}({raw_args}) -> {parse_error}")
                        self.emit_event(
                            "reasoning",
                            {
                                "step": current_step,
                                "content": f"工具参数 JSON 解析失败: {parse_error}，请重新生成完整的 tool_call 参数。",
                            },
                        )
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tool_call.get("id"),
                                "content": f"工具参数 JSON 解析失败: {parse_error}。请重新生成合法的、完整的工具参数 JSON。",
                            }
                        )
                        continue

                    self.emit_event(
                        "tool_call",
                        {
                            "step": current_step,
                            "tool_name": name,
                            "tool_args": args,
                        },
                    )

                    # 退化循环检测：同一工具+同一参数连续重复
                    call_key = f"{name}|{json.dumps(args, sort_keys=True, ensure_ascii=False)}"
                    repeat_count = repeat_counts.get(call_key, 0) + 1
                    repeat_counts[call_key] = repeat_count
                    if repeat_count == _REPEAT_NUDGE_LIMIT:
                        # 不执行工具，注入收敛指令：把"重复验算"转成"基于已有证据作答"
                        self.aprint(
                            f"[Loop Detected] {name} 已连续调用 {repeat_count} 次（参数相同），"
                            "注入收敛指令，跳过本次执行"
                        )
                        self.emit_event(
                            "reasoning",
                            {
                                "step": current_step,
                                "content": f"检测到退化循环：{name} 已连续 {repeat_count} 次相同调用，"
                                "已注入收敛指令要求模型基于已有证据直接作答。",
                            },
                        )
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tool_call.get("id"),
                                "content": (
                                    f"【系统检测】你已连续 {repeat_count} 次调用同一工具"
                                    f"（{name}，参数完全相同），每次结果都一样——重复计算不会产生新信息。"
                                    "请立即停止重复检查，基于已有证据给出最终结论；"
                                    "若仍需分析，请提出一个真正不同的新假设或新检查。"
                                ),
                            }
                        )
                        continue
                    if repeat_count >= _REPEAT_HARD_LIMIT:
                        raise AgentInterruptedError(
                            f"任务陷入重复调用循环：{name} 已连续调用 {repeat_count} 次（参数相同），"
                            "无任何新进展，任务终止。"
                        )

                    if name == "execute":
                        command = str(args.get("command", ""))
                        timeout = args.get("timeout", 300)
                        self.aprint(
                            "[Action][execute]\n"
                            f"$ {command}\n"
                            f"(timeout={timeout}s)"
                        )
                    else:
                        self.aprint(f"[Action]\n{name}({args})")

                    result = self.execute_tool(
                        tool_name=name,
                        args=args,
                        tool_functions=active_tool_functions,
                    )
                    self._raise_if_interrupted()

                    self.aprint(f"[Observation]\n{result}")
                    self.emit_event(
                        "tool_result",
                        {
                            "step": current_step,
                            "tool_name": name,
                            "content": str(result),
                        },
                    )

                    # 回填结果
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tool_call.get("id"),
                            "content": str(result),
                        }
                    )

            # 2️⃣ 正常回答
            else:
                final_answer = last_message.get("content") or ""
                if self._looks_like_loop_answer(final_answer):
                    # 回答本身就是"让我重新审视/让我检查…"循环链，不是结论：
                    # 注入收敛指令再给一次机会，仍循环则终止任务
                    if not loop_nudged:
                        loop_nudged = True
                        self.aprint(
                            "[Loop Answer Detected] 回答为重复循环文本（"
                            f"{sum(1 for s in re.split(r'[。！？!?\\n]', final_answer) if s.strip().startswith('让我'))} 处'让我…'式句子），"
                            "注入收敛指令要求直接给出结论"
                        )
                        self.emit_event(
                            "reasoning",
                            {
                                "step": current_step,
                                "content": "检测到循环回答：回复是重复的'让我重新审视/让我重新考虑'式表述，"
                                "未包含结论。已要求模型直接给出最终结论。",
                            },
                        )
                        messages.append(
                            {
                                "role": "user",
                                "content": (
                                    "【系统检测】你的回复只是在重复'让我重新审视/让我重新考虑/"
                                    "让我检查'式的表述，没有给出任何结论。请立即停止这种表述，"
                                    "直接给出最终结论（附证据链）。已经检查过的假设直接引用结果，"
                                    "不要再重新审视；若证据不足，给出最可能的结论、置信度与不确定点。"
                                ),
                            }
                        )
                        current_step += 1
                        continue
                    raise AgentInterruptedError(
                        "模型输出陷入重复循环（反复'让我重新审视/重新考虑'式表述），"
                        "未给出结论，任务终止。"
                    )
                self.aprint(f"[Final Answer]\n{final_answer}")
                self.emit_event(
                    "final_answer",
                    {
                        "step": current_step,
                        "content": final_answer,
                    },
                )
                if return_messages:
                    return {
                        "final_answer": final_answer,
                        "messages": messages,
                    }
                return final_answer

            if self._is_token_budget_reached(ratio=0.9):
                threshold = max(1, int(self.max_model_len * 0.9))
                total_tokens = (self.last_usage or {}).get("total_tokens")
                self.aprint(
                    "[Token Budget Reached] "
                    f"total_tokens={total_tokens}, "
                    rf"threshold(90% of max_model_len)={threshold}. "
                    "Skip further tool calls and enter emergency summary."
                )
                self.emit_event(
                    "token_budget_stop",
                    {
                        "step": current_step,
                        "total_tokens": total_tokens,
                        "threshold": threshold,
                    },
                )
                token_budget_reached = True
                break

            current_step += 1

        # Reached max steps or token budget threshold: ask model to stop tool calls and provide a final summary.
        self._raise_if_interrupted()
        runtime_prompt = self._build_runtime_system_prompt(invoke_system_prompt)
        if token_budget_reached:
            stop_notice = (
                r"You have reached the token budget emergency threshold (90% of max_model_len). "
                "Do not call any tool anymore. "
                "Summarize what has been obtained so far and provide the best possible final answer directly."
            )
        else:
            stop_notice = (
                "You have reached the maximum number of allowed reasoning/tool steps. "
                "Do not call any tool anymore. "
                "Summarize what has been obtained so far and provide the best possible final answer directly."
            )
        request_messages = (
            [{"role": "system", "content": runtime_prompt}]
            + messages
            + [{"role": "user", "content": stop_notice}]
        )
        final_response = self.generate(request_messages, active_tools)

        final_content = (getattr(final_response, "content", None) or "").strip()

        if not final_content:
            self.aprint(f"Max steps {max_steps} reached without a final answer.")
            self.emit_event(
                "max_steps_stop",
                {
                    "max_steps": max_steps,
                },
            )
            fail_answer = "Max steps reached without a final answer."
            if return_messages:
                return {
                    "final_answer": fail_answer,
                    "messages": messages,
                }
            return fail_answer

        if self._looks_like_loop_answer(final_content):
            raise AgentInterruptedError(
                "模型在步骤耗尽后仍输出重复循环文本（反复'让我重新审视/重新考虑'式表述），任务终止。"
            )

        self.aprint(f"[Final Answer at Max Steps]\n{final_content}")
        self.emit_event(
            "final_answer",
            {
                "step": current_step,
                "content": final_content,
                "from_max_steps_summary": True,
            },
        )
        if return_messages:
            return {
                "final_answer": final_content,
                "messages": messages,
            }
        return final_content
