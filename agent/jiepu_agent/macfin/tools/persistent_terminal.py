import os
import re
import time
import uuid
import shlex
import select
import threading
import subprocess
from typing import List, Optional


class PersistentTerminal:
    """A long-lived shell process that executes multiple commands in one session."""

    def __init__(
        self,
        shell: str = "/bin/bash",
        cwd: Optional[str] = None,
        workspace: Optional[str] = None,
        memory: Optional[str] = None,
        init_commands: Optional[List[str]] = None,
        safe_mode: bool = True,
        blocked_command_patterns: Optional[List[str]] = None,
    ):
        self.shell = shell
        self.workspace = self._normalize_workspace_path(workspace)
        self.memory = self._normalize_workspace_path(memory)
        self.cwd = self.workspace or cwd or os.getcwd()
        self.init_commands = init_commands or []
        self.safe_mode = safe_mode
        self.blocked_command_patterns = blocked_command_patterns or []
        self._process: Optional[subprocess.Popen] = None
        self._lock = threading.RLock()
        self._compiled_blocked_patterns = self._compile_blocked_patterns()
        self._start_process()

    def _normalize_workspace_path(self, workspace: Optional[str]) -> Optional[str]:
        if not isinstance(workspace, str):
            return None
        normalized = workspace.strip()
        if not normalized:
            return None
        return os.path.abspath(normalized)

    def _find_env_file(self) -> Optional[str]:
        current = os.path.abspath(self.cwd)
        while True:
            candidate = os.path.join(current, ".env")
            if os.path.isfile(candidate):
                return candidate

            parent = os.path.dirname(current)
            if parent == current:
                return None
            current = parent

    def _load_env_variables(self) -> dict:
        env_file = self._find_env_file()
        if env_file is None:
            return {}

        loaded = {}
        with open(env_file, "r", encoding="utf-8") as fp:
            for raw_line in fp:
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue

                if line.startswith("export "):
                    line = line[7:].strip()

                if "=" not in line:
                    continue

                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip()

                if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key):
                    continue

                if len(value) >= 2 and (
                    (value[0] == '"' and value[-1] == '"')
                    or (value[0] == "'" and value[-1] == "'")
                ):
                    value = value[1:-1]

                loaded[key] = value

        return loaded

    def _compile_blocked_patterns(self):
        default_blocked_patterns = [
            # Destructive filesystem operations.
            r"(^|[;&|]\\s*)rm(\\s|$)",
            r"(^|[;&|]\\s*)rmdir(\\s|$)",
            r"(^|[;&|]\\s*)shred(\\s|$)",
            # Disk and partition operations.
            r"(^|[;&|]\\s*)mkfs(\\.[a-z0-9_+-]+)?(\\s|$)",
            r"(^|[;&|]\\s*)fdisk(\\s|$)",
            r"(^|[;&|]\\s*)parted(\\s|$)",
            r"(^|[;&|]\\s*)dd(\\s|$)",
            # System shutdown and reboot.
            r"(^|[;&|]\\s*)(shutdown|reboot|poweroff|halt)(\\s|$)",
            r"(^|[;&|]\\s*)init\\s+[06](\\s|$)",
            # Classic fork bomb.
            r":\\(\\)\\s*\\{\\s*:\\|:\\s*&\\s*\\};:",
            # Writing directly to block devices.
            r"(>|>>)\\s*/dev/(sd[a-z]\\d*|vd[a-z]\\d*|nvme\\d+n\\d+p?\\d*)",
        ]

        patterns = default_blocked_patterns + self.blocked_command_patterns
        return [re.compile(p, re.IGNORECASE) for p in patterns]

    def _check_command_safety(self, command: str) -> Optional[str]:
        if not self.safe_mode:
            return None

        normalized = (command or "").strip()
        if not normalized:
            return None

        for pattern in self._compiled_blocked_patterns:
            if pattern.search(normalized):
                return (
                    "Blocked by terminal safety policy: detected potentially dangerous "
                    f"command pattern ({pattern.pattern})."
                )
        return None

    def _check_command_syntax(self, command: str) -> Optional[str]:
        """Pre-check shell quoting issues that can leave the terminal waiting for input."""
        normalized = (command or "").strip()
        if not normalized:
            return None

        try:
            shlex.split(normalized, posix=True)
        except ValueError as exc:
            return (
                "Command rejected before execution: shell syntax looks incomplete "
                f"({exc}). Please escape or balance quotes first."
            )

        return None

    def _start_process(self):
        process_env = os.environ.copy()
        process_env.update(self._load_env_variables())
        if self.workspace is not None:
            process_env["WORKSPACE"] = self.workspace
        if self.memory is not None:
            process_env["MEMORY"] = self.memory

        self._process = subprocess.Popen(
            [self.shell],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            cwd=self.cwd,
            env=process_env,
            text=False,
            bufsize=0,
        )

        # Keep the shell quiet and deterministic for marker parsing.
        self.execute("unset PROMPT_COMMAND", timeout=5)
        self.execute("export PS1=''", timeout=5)

        for command in self.init_commands:
            self.execute(command, timeout=30)

    def _ensure_process(self):
        if self._process is None or self._process.poll() is not None:
            self._start_process()

    def execute(self, command: str, timeout: int = 30) -> str:
        if not command.strip():
            return ""

        syntax_error = self._check_command_syntax(command)
        if syntax_error is not None:
            return syntax_error

        safety_error = self._check_command_safety(command)
        if safety_error is not None:
            return safety_error

        with self._lock:
            self._ensure_process()
            assert self._process is not None
            assert self._process.stdin is not None
            assert self._process.stdout is not None

            marker = str(uuid.uuid4())
            start_tag = f"__MACFIN_START__{marker}"
            cwd_tag = f"__MACFIN_CWD__{marker}"
            end_tag = f"__MACFIN_END__{marker}"

            script = (
                f"printf '{start_tag}\\n'\n"
                f"{command}\n"
                "__macfin_exit_code=$?\n"
                f"printf '{cwd_tag}:%s\\n' \"$PWD\"\n"
                f"printf '{end_tag}:%s\\n' \"$__macfin_exit_code\"\n"
            )

            self._process.stdin.write(script.encode("utf-8"))
            self._process.stdin.flush()

            fd = self._process.stdout.fileno()
            deadline = time.time() + timeout
            buffer = ""
            output_parts: List[str] = []
            seen_start = False
            start_token = f"{start_tag}\n"
            cwd_pattern = re.compile(re.escape(cwd_tag) + r":(.*)\n")
            end_pattern = re.compile(re.escape(end_tag) + r":(-?\d+)\n")

            while True:
                remaining = deadline - time.time()
                if remaining <= 0:
                    partial = ("".join(output_parts) + buffer).strip()
                    recovery = self.refresh()
                    if partial:
                        return (
                            f"Timeout after {timeout}s. Partial output:\n{partial}\n\n"
                            f"{recovery}"
                        )
                    return f"Timeout after {timeout}s with no output.\n{recovery}"

                ready, _, _ = select.select([fd], [], [], remaining)
                if not ready:
                    continue

                chunk = os.read(fd, 4096)
                if not chunk:
                    self._start_process()
                    break

                buffer += chunk.decode("utf-8", errors="replace")

                if not seen_start:
                    start_index = buffer.find(start_token)
                    if start_index == -1:
                        # Keep only a short tail in case the start marker spans chunks.
                        tail_keep = len(start_token)
                        if len(buffer) > tail_keep:
                            buffer = buffer[-tail_keep:]
                        continue
                    seen_start = True
                    buffer = buffer[start_index + len(start_token):]

                end_match = end_pattern.search(buffer)
                if end_match is not None:
                    output_parts.append(buffer[: end_match.start()])
                    exit_code = end_match.group(1)
                    output_with_cwd = "".join(output_parts)
                    cwd_match = cwd_pattern.search(output_with_cwd)
                    if cwd_match is not None:
                        cwd_value = cwd_match.group(1).strip()
                        if cwd_value:
                            self.cwd = os.path.abspath(cwd_value)
                    output = cwd_pattern.sub("", output_with_cwd).strip()
                    if exit_code != "0":
                        if output:
                            return f"Exit code {exit_code}. Output:\n{output}"
                        return f"Exit code {exit_code}."
                    return output

                # Keep enough trailing characters so split markers can be matched across chunks.
                tail_keep = len(end_tag) + 32
                if len(buffer) > tail_keep:
                    output_parts.append(buffer[:-tail_keep])
                    buffer = buffer[-tail_keep:]

            return "Terminal process exited unexpectedly. Terminal was auto-restarted."

    def refresh(self, cwd: Optional[str] = None) -> str:
        if isinstance(cwd, str) and cwd.strip():
            target_cwd = os.path.abspath(os.path.expanduser(cwd.strip()))
            if not os.path.isdir(target_cwd):
                return f"Invalid refresh cwd: {target_cwd} (directory does not exist)."
            self.cwd = target_cwd

        self.close()
        self._start_process()
        return f"Terminal refreshed. CWD: {self.cwd}"

    def run_init(self) -> str:
        if not self.init_commands:
            return "No init commands configured."

        results = []
        for command in self.init_commands:
            result = self.execute(command, timeout=30)
            if result:
                results.append(f"$ {command}\n{result}")
            else:
                results.append(f"$ {command}")
        return "\n\n".join(results)

    def handle_command(self, command: str, timeout: int = 30) -> str:
        text = (command or "").strip()
        if not text:
            return "Empty command."

        if not text.startswith("/"):
            return self.execute(text, timeout=timeout)

        if text.startswith("/new") or text.startswith("/refresh"):
            try:
                parts = shlex.split(text, posix=True)
            except ValueError as exc:
                return f"Invalid control command syntax: {exc}"

            if not parts:
                return "Empty command."

            if parts[0] in {"/new", "/refresh"}:
                if len(parts) > 2:
                    return f"Usage: {parts[0]} [cwd]"
                refresh_cwd = parts[1] if len(parts) == 2 else None
                return self.refresh(cwd=refresh_cwd)

        if text == "/init":
            return self.run_init()
        if text == "/pwd":
            return self.execute("pwd", timeout=timeout)
        if text == "/close":
            self.close()
            return "Terminal closed."
        if text == "/help":
            return (
                "Supported commands: /new [cwd], /refresh [cwd], /init, /pwd, /close, /help, /safety\\n"
                f"Safety mode: {'on' if self.safe_mode else 'off'}"
            )
        if text == "/safety":
            return f"Safety mode: {'on' if self.safe_mode else 'off'}"

        return f"Unknown control command: {text}"

    def close(self):
        with self._lock:
            if self._process is None:
                return

            process = self._process
            self._process = None

            try:
                if process.stdin:
                    process.stdin.write(b"exit\n")
                    process.stdin.flush()
            except Exception:
                pass

            try:
                process.terminate()
                process.wait(timeout=1)
            except Exception:
                try:
                    process.kill()
                except Exception:
                    pass
