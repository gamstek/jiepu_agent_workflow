"""
宪法模块 — 框架级最高准则加载与注入机制。

模仿 Claude Code 对 CLAUDE.md 的处理方式：
- 自动发现：从项目根目录向上查找宪法文件
- 框架层注入：Agent 构造时自动加载，不是应用层手动拼字符串
- 独立层级：在 system prompt 中以最高层级注入

用法：
    agent = ToolAgent(..., constitution=None)   # 自动发现
    agent = ToolAgent(..., constitution="path/to/AGENT.md")  # 指定路径
    agent = ToolAgent(..., constitution=False)  # 禁用
"""

import os
from typing import Optional, Union


DEFAULT_CONSTITUTION_NAMES = [
    "AGENT.md",
    "METHODOLOGY.md",
    "方法.txt",
]

MAX_SEARCH_DEPTH = 5


class Constitution:
    """项目的最高准则文档。

    被加载为 Constitution 后，自动注入到每个 Agent 的 system prompt 最高层级。
    """

    def __init__(self, text: str = "", source_path: str = ""):
        self.text = text.strip() if text else ""
        self.source_path = source_path

    @property
    def is_empty(self) -> bool:
        return not self.text

    def format_for_prompt(self) -> str:
        if self.is_empty:
            return ""
        source_info = f" (来源: {os.path.basename(self.source_path)})" if self.source_path else ""
        return (
            "═══════════════════════════════════════════════════════════\n"
            f"[CONSTITUTION] — 系统最高准则，以下全部内容必须严格遵守{source_info}\n"
            "═══════════════════════════════════════════════════════════\n\n"
            f"{self.text}"
        )

    _cache: dict = {}

    @classmethod
    def discover(cls, start_dir: Optional[str] = None) -> "Constitution":
        current = os.path.abspath(start_dir or os.getcwd())
        for _ in range(MAX_SEARCH_DEPTH):
            for name in DEFAULT_CONSTITUTION_NAMES:
                candidate = os.path.join(current, name)
                if os.path.isfile(candidate):
                    return cls.from_file(candidate)
            parent = os.path.dirname(current)
            if parent == current:
                break
            current = parent
        return cls(text="", source_path="")

    @classmethod
    def from_file(cls, file_path: str) -> "Constitution":
        abs_path = os.path.abspath(file_path)
        if abs_path in cls._cache:
            return cls._cache[abs_path]
        if not os.path.isfile(abs_path):
            raise FileNotFoundError(f"Constitution file not found: {abs_path}")
        with open(abs_path, "r", encoding="utf-8") as fp:
            text = fp.read().strip()
        instance = cls(text=text, source_path=abs_path)
        cls._cache[abs_path] = instance
        return instance

    @classmethod
    def from_text(cls, text: str) -> "Constitution":
        return cls(text=text, source_path="")


def resolve_constitution(
    constitution: Union[None, str, Constitution, bool] = None,
    project_root: Optional[str] = None,
) -> Optional[Constitution]:
    if constitution is False:
        return None
    if isinstance(constitution, Constitution):
        return constitution
    if isinstance(constitution, str) and constitution.strip():
        resolved = constitution.strip()
        if not os.path.isabs(resolved) and project_root:
            resolved = os.path.join(project_root, resolved)
        return Constitution.from_file(resolved)
    start = project_root or os.getcwd()
    result = Constitution.discover(start)
    if result.is_empty:
        return None
    return result
