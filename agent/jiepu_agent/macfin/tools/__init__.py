from typing import Dict, List
from langchain_core.utils.function_calling import convert_to_openai_tool

from .persistent_terminal import PersistentTerminal
from .agent_dispatch import (
    create_dispatch_sub_agents_tool,
    create_sub_agent_meeting_tool,
    create_sub_agent_pipeline_tool,
)
from .agent_work_deprecated import (
    create_chain_sub_agents_tool,
    create_debate_sub_agents_tool, 
)


def get_tool_schemas(functions: List[callable]) -> List[dict]:
    return [
        convert_to_openai_tool(func)
        for func in functions
    ]
    
    
def get_tool_functions(functions: List[callable]) -> Dict[str, callable]:
    return {
        func.__name__: func
        for func in functions
    }
