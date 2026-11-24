import json
import shlex
from typing import Any, Dict, Optional

from .terminal_binding import get_executor_from_kwargs, terminal_tool


DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


def _quote_arg(value: str) -> str:
    return shlex.quote(value)


def _build_curl_command(
    url: str,
    timeout: int,
    follow_redirects: bool,
    user_agent: Optional[str],
    headers: Optional[Dict[str, str]],
    max_chars: int,
) -> str:
    args = [
        "curl",
        "-sS",
        "--compressed",
        f"--max-time {int(timeout)}",
        f"--connect-timeout {min(int(timeout), 10)}",
        "-L" if follow_redirects else "",
        f"-A {_quote_arg(user_agent or DEFAULT_USER_AGENT)}",
    ]

    if headers:
        for key, value in headers.items():
            args.append(f"-H {_quote_arg(f'{key}: {value}')}")

    # Append response metadata to make debugging easier for the model/user.
    args.append(
        "-w "
        + _quote_arg(
            "\\n__MACFIN_WEBFETCH_META__"
            "status=%{http_code};"
            "content_type=%{content_type};"
            "url=%{url_effective}"
        )
    )
    args.append(_quote_arg(url))

    curl_cmd = " ".join([part for part in args if part])
    return f"{curl_cmd} | head -c {int(max_chars)}"


@terminal_tool()
def web_fetch(
    url: str,
    timeout: int = 20,
    max_chars: int = 20000,
    follow_redirects: bool = True,
    user_agent: Optional[str] = None,
    headers: Optional[Dict[str, str]] = None,
    include_meta: bool = True,
    **kwargs: Any,
) -> str:
    """Fetch web content via terminal curl, with optional headers and truncation."""
    execute = get_executor_from_kwargs(kwargs)
    assert execute is not None

    if not url or not isinstance(url, str):
        return "Error: url must be a non-empty string."

    if timeout < 1 or timeout > 120:
        return "Error: timeout must be between 1 and 120 seconds."

    if max_chars < 200 or max_chars > 300000:
        return "Error: max_chars must be between 200 and 300000."

    if headers is not None and not isinstance(headers, dict):
        return "Error: headers must be a dict like {'Accept-Language': 'zh-CN'}."

    command = _build_curl_command(
        url=url,
        timeout=timeout,
        follow_redirects=follow_redirects,
        user_agent=user_agent,
        headers=headers,
        max_chars=max_chars,
    )
    result = execute(command)

    if not include_meta and "__MACFIN_WEBFETCH_META__" in result:
        result = result.split("__MACFIN_WEBFETCH_META__", 1)[0].rstrip()

    summary = {
        "url": url,
        "timeout": timeout,
        "max_chars": max_chars,
        "follow_redirects": follow_redirects,
    }

    return f"web_fetch params: {json.dumps(summary, ensure_ascii=False)}\n{result}"


if __name__ == "__main__":
    import subprocess
    
    # Simulate the execute function with subprocess for standalone testing
    execute = lambda command: subprocess.check_output(command, shell=True, text=True)
    
    # Quick test
    print(web_fetch("https://tushare.pro/document/1?doc_id=5", timeout=5, max_chars=10000, execute=execute))
