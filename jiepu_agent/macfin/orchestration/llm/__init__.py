"""模型调用客户端、路径脱敏、阶段提示词协议、上下文策略与响应修复。"""

# Evidence paths are relative to macfin. Archived runs use the pre-split path.
PROTOCOL_SOURCE = "orchestration/llm/protocol.py"


def is_stage_protocol(source: str) -> bool:
    return source.startswith((PROTOCOL_SOURCE + "#", "orchestration/protocol.py#"))
