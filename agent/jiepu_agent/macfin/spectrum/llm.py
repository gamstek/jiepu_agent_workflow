"""DeepSeek chat-completions 轻量客户端(读环境变量,不落盘明文 key)。

复用 macfin/base_agent 的 openai 客户端模式:base_url/api_key 来自
DEEPSEEK_BASE_URL / DEEPSEEK_API_KEY,默认模型 deepseek-chat。
"""
from __future__ import annotations

import json
import os
from typing import List, Optional

from openai import OpenAI


def get_client() -> Optional[OpenAI]:
    key = os.environ.get("DEEPSEEK_API_KEY", "")
    if not key:
        return None
    base = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    return OpenAI(base_url=base, api_key=key)


def chat_text(prompt: str, system: str = "", model: Optional[str] = None,
              max_tokens: int = 2048, temperature: float = 0.2) -> Optional[str]:
    client = get_client()
    if client is None:
        return None
    messages: List[dict] = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    try:
        resp = client.chat.completions.create(
            model=model or os.environ.get("DEEPSEEK_MODEL", "deepseek-chat"),
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        return resp.choices[0].message.content
    except Exception as e:  # noqa: BLE001
        return None


def chat_json(prompt: str, system: str = "", model: Optional[str] = None,
              max_tokens: int = 4096, temperature: float = 0.2):
    """尝试解析返回 JSON;失败返回 None。"""
    text = chat_text(prompt, system=system, model=model,
                     max_tokens=max_tokens, temperature=temperature)
    if text is None:
        return None
    # 去掉可能的 ```json 围栏
    import re

    text = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text, flags=re.MULTILINE).strip()
    try:
        return json.loads(text)
    except Exception:
        return None
