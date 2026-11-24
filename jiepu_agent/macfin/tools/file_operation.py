import json
import shlex
from typing import Any

from .terminal_binding import get_executor_from_kwargs, terminal_tool


def _heredoc_delimiter(content: str) -> str:
    base = "__MACFIN_EOF__"
    delimiter = base
    idx = 1
    while delimiter in content:
        delimiter = f"{base}_{idx}"
        idx += 1
    return delimiter


@terminal_tool()
def read_file(
    file_path: str,
    start_line: int = 1,
    end_line: int = 200,
    show_line: bool = False,
    **kwargs: Any,
) -> str:
    """Read file content by line range using the bound persistent terminal."""
    execute = get_executor_from_kwargs(kwargs)
    assert execute is not None

    if start_line < 1 or end_line < start_line:
        return "Error: invalid line range. start_line must be >= 1 and end_line must be >= start_line."

    qpath = shlex.quote(file_path)
    if show_line:
        command = (
            f"awk 'NR>={start_line} && NR<={end_line} {{print NR \" \" $0}}' {qpath}"
        )
    else:
        command = f"sed -n '{start_line},{end_line}p' {qpath}"
    return execute(command)


@terminal_tool()
def write_file(file_path: str, content: str, append: bool = False, **kwargs: Any) -> str:
    """Write or append text to a file using the bound persistent terminal."""
    execute = get_executor_from_kwargs(kwargs)
    assert execute is not None

    qpath = shlex.quote(file_path)
    delimiter = _heredoc_delimiter(content)
    redirect = ">>" if append else ">"
    command = (
        f"cat <<'{delimiter}' {redirect} {qpath}\n"
        f"{content}\n"
        f"{delimiter}"
    )
    result = execute(command)
    action = "Appended" if append else "Wrote"
    if result:
        return f"{action} {len(content)} chars to {file_path}.\n{result}"
    return f"{action} {len(content)} chars to {file_path}."


@terminal_tool()
def edit_file(file_path: str, line_number: int, new_content: str, **kwargs: Any) -> str:
    """Edit one specific line in a file using the bound persistent terminal."""
    execute = get_executor_from_kwargs(kwargs)
    assert execute is not None

    if line_number < 1:
        return "Error: invalid line_number. It must be >= 1."

    # Use inline python with embedded literals so no shell env injection is needed.
    py_code = f"""
from pathlib import Path

path = Path({json.dumps(file_path)})
if not path.exists():
    print("Error: file not found")
    raise SystemExit(0)

line_number = {line_number}
new_content = {json.dumps(new_content)}

text = path.read_text(encoding="utf-8")
lines = text.splitlines()

if line_number > len(lines):
    print(f"Error: line_number out of range. file has {{len(lines)}} lines.")
    raise SystemExit(0)

lines[line_number - 1] = new_content
updated = "\\n".join(lines)
if text.endswith("\\n"):
    updated += "\\n"

path.write_text(updated, encoding="utf-8")
print(f"Edited line {{line_number}} in {{path}}")
""".strip()

    command = (
        "python - <<'PY'\n"
        f"{py_code}\n"
        "PY"
    )

    result = execute(command)
    if result:
        return result
    return f"Edit finished for {file_path}."


@terminal_tool()
def ls(path: str = ".", show_hidden: bool = False, long: bool = False, **kwargs: Any) -> str:
    """List directory contents using the bound persistent terminal."""
    execute = get_executor_from_kwargs(kwargs)
    assert execute is not None

    flags = []
    if show_hidden:
        flags.append("-a")
    if long:
        flags.append("-l")

    flags_text = " ".join(flags)
    qpath = shlex.quote(path)
    command = f"ls {flags_text} {qpath}".strip()
    return execute(command)


if __name__ == "__main__":
    import subprocess
    
    # Simulate the execute function with subprocess for standalone testing
    execute = lambda command: subprocess.check_output(command, shell=True, text=True)
    
    # Example usage
    print(write_file("temp/example.txt", "Hello\nWorld\n", append=False, execute=execute))
    print(read_file("temp/example.txt", start_line=1, end_line=10, show_line=True, execute=execute))
    print(edit_file("temp/example.txt", line_number=2, new_content="MAC-Fin", execute=execute))
    print(ls(path="temp", show_hidden=False, long=False, execute=execute))
