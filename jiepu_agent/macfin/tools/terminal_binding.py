from functools import wraps
import inspect
from typing import Any, Callable, Optional


def get_executor_from_kwargs(
    kwargs: dict,
    inject_arg_name: str = "execute",
) -> Optional[Callable[..., str]]:
    executor = kwargs.get(inject_arg_name)
    if callable(executor):
        return executor
    return None


def terminal_tool(inject_arg_name: str = "execute"):
    """Mark a tool as requiring terminal injection and validate injected executor."""

    def decorator(func: Callable[..., str]):
        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> str:
            executor = get_executor_from_kwargs(kwargs, inject_arg_name=inject_arg_name)
            readonly=(func.__name__ in {"read_memory","search_memory","semantic_search_memory"}
                      and kwargs.get("memory_root") is not None and kwargs.get("read_only") is True)
            if executor is None and not readonly:
                return (
                    f"Error: {inject_arg_name} is required. "
                    "This tool must be bound to ToolAgent terminal."
                )
            return func(*args, **kwargs)

        setattr(wrapper, "__requires_terminal__", True)
        setattr(wrapper, "__terminal_inject_arg_name__", inject_arg_name)
        wrapper.__signature__ = inspect.signature(func)
        return wrapper

    return decorator
