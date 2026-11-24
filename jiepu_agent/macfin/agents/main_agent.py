import json
from typing import Dict

from .tool_agent import ToolAgent
from ..tools import (
    create_chain_sub_agents_tool,
    create_debate_sub_agents_tool,
    create_dispatch_sub_agents_tool,
    create_sub_agent_meeting_tool,
    create_sub_agent_pipeline_tool,
)


class MainAgent(ToolAgent):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.sub_agents: Dict[str, ToolAgent] = {}
        self.sub_agent_descriptions: Dict[str, str] = {}
        self.last_dispatch_results = None
        self.last_debate_results = None
        self.last_chain_results = None
        self.last_meeting_results = None

    def register_sub_agents(
        self,
        sub_agents: Dict[str, ToolAgent],
    ):
        self.sub_agents = dict(sub_agents or {})
        self.sub_agent_descriptions = {
            name: (getattr(agent, "description", "") or "").strip()
            for name, agent in self.sub_agents.items()
        }

    def build_sub_agent_context(self) -> str:
        if not self.sub_agents:
            return "No sub-agents registered."

        lines = [
            "Available sub-agents:",
        ]
        for name in self.sub_agents.keys():
            desc = self.sub_agent_descriptions.get(name) or "(no description provided)"
            lines.append(f"- {name}: {desc}")

        example_tasks = [
            {
                "task_id": "task_1",
                "agent_name": next(iter(self.sub_agents.keys())),
                "query": "sub-task query",
                "system_prompt": "optional",
                "max_step": 20,
            }
        ]
        lines.extend(
            [
                "",
                "dispatch_sub_agents arguments:",
                "- tasks_json: JSON string of a task list",
                "- dispatch_mode: serial | parallel | auto",
                "- default_max_steps: integer, optional",
                "- max_workers: integer, optional",
                "",
                "dispatch_sub_agents tasks_json example:",
                json.dumps(example_tasks, ensure_ascii=False),
                "",
                "dispatch_sub_agent_meeting arguments:",
                "- agent_names_json: JSON string of an ordered agent-name list; duplicates are allowed",
                "- meeting_topic: detailed meeting topic from main_agent, including recent progress, observations, required discussion points, and key reference files",
                "- name: optional meeting name",
                "- meeting_rounds: integer, optional, usually 2",
                "- default_max_steps: integer, optional, default 10",
                "- responsibilities_json: optional JSON string list aligned with agent_names_json",
                "",
                "dispatch_sub_agent_pipeline arguments:",
                "- stages_json: JSON string of an ordered stage list (each stage: agent_name + query;",
                "  optional system_prompt / max_step / task_id). Stages run strictly in order, and",
                "  each stage automatically receives all prior stages' final answers as context.",
                "- default_max_steps: integer, optional",
            ]
        )
        return "\n".join(lines)

    def enable_sub_agent_dispatch_tool(self) -> None:
        if not self.sub_agents:
            raise ValueError("No sub_agents registered. Call register_sub_agents first.")

        dispatch_tool = create_dispatch_sub_agents_tool(self.sub_agents, owner=self)
        dispatch_tool.__name__ = "dispatch_sub_agents"
        dispatch_tool.__qualname__ = "dispatch_sub_agents"

        self.register_tool_functions({"dispatch_sub_agents": dispatch_tool})
        available_names = ", ".join(self.sub_agents.keys())
        dispatch_schema = {
            "type": "function",
            "function": {
                "name": "dispatch_sub_agents",
                "description": "Dispatch tasks to named sub-agents and return each sub-agent final result as JSON string.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "tasks_json": {
                            "type": "string",
                            "description": (
                                "JSON string of a task list. Each task supports: agent_name, query, optional system_prompt, optional max_step, optional task_id. "
                                f"agent_name must be one of: {available_names}"
                            ),
                        },
                        "dispatch_mode": {
                            "type": "string",
                            "description": "Dispatch strategy: serial, parallel, or auto.",
                            "default": "auto",
                        },
                        "default_max_steps": {
                            "type": "integer",
                            "description": "Fallback max ReAct steps per sub-agent task.",
                            "default": 40,
                            "minimum": 1,
                        },
                        "max_workers": {
                            "type": "integer",
                            "description": "Maximum workers for parallel mode.",
                            "default": 4,
                            "minimum": 1,
                        },
                    },
                    "required": ["tasks_json"],
                },
            },
        }

        has_dispatch_schema = any(
            isinstance(tool, dict)
            and tool.get("type") == "function"
            and isinstance(tool.get("function"), dict)
            and tool.get("function", {}).get("name") == "dispatch_sub_agents"
            for tool in self.tools
        )
        if not has_dispatch_schema:
            self.tools.append(dispatch_schema)

    def enable_sub_agent_meeting(self) -> None:
        if not self.sub_agents:
            raise ValueError("No sub_agents registered. Call register_sub_agents first.")

        meeting_tool = create_sub_agent_meeting_tool(self.sub_agents, owner=self)
        meeting_tool.__name__ = "dispatch_sub_agent_meeting"
        meeting_tool.__qualname__ = "dispatch_sub_agent_meeting"

        self.register_tool_functions({"dispatch_sub_agent_meeting": meeting_tool})
        available_names = ", ".join(self.sub_agents.keys())
        meeting_schema = {
            "type": "function",
            "function": {
                "name": "dispatch_sub_agent_meeting",
                "description": (
                    "Open a new meeting panel for several sub-agents, let main_agent open remarks,"
                    "then let the selected sub-agents speak in order for several rounds, and finally return the host summary."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "agent_names_json": {
                            "type": "string",
                            "description": (
                                "JSON string of an ordered agent-name list. Duplicate names are allowed. "
                                f"Each name must be one of: {available_names}"
                            ),
                        },
                        "meeting_topic": {
                            "type": "string",
                            "description": (
                                "Detailed meeting topic from main_agent, including what was just done, what you noticed, "
                                "what needs collective discussion, and which files are important references."
                            ),
                        },
                        "name": {
                            "type": "string",
                            "description": "Optional meeting name shown in the sub-agent task panel.",
                        },
                        "meeting_rounds": {
                            "type": "integer",
                            "description": "Maximum meeting rounds. The general value is 1 or 2, but for complex tasks, 3 is recommended.",
                            "default": 2,
                            "minimum": 1,
                        },
                        "default_max_steps": {
                            "type": "integer",
                            "description": "Maximum ReAct steps for each single speech.",
                            "default": 10,
                            "minimum": 1,
                        },
                        "responsibilities_json": {
                            "type": "string",
                            "description": (
                                "Optional JSON string of responsibilities aligned with agent_names_json by index. "
                                "Recommended when the same agent appears multiple times with different divisions of labor."
                            ),
                            "default": "",
                        },
                    },
                    "required": ["agent_names_json", "meeting_topic"],
                },
            },
        }

        has_meeting_schema = any(
            isinstance(tool, dict)
            and tool.get("type") == "function"
            and isinstance(tool.get("function"), dict)
            and tool.get("function", {}).get("name") == "dispatch_sub_agent_meeting"
            for tool in self.tools
        )
        if not has_meeting_schema:
            self.tools.append(meeting_schema)

    def enable_sub_agent_pipeline(self) -> None:
        if not self.sub_agents:
            raise ValueError("No sub_agents registered. Call register_sub_agents first.")

        pipeline_tool = create_sub_agent_pipeline_tool(self.sub_agents, owner=self)
        pipeline_tool.__name__ = "dispatch_sub_agent_pipeline"
        pipeline_tool.__qualname__ = "dispatch_sub_agent_pipeline"

        self.register_tool_functions({"dispatch_sub_agent_pipeline": pipeline_tool})
        available_names = ", ".join(self.sub_agents.keys())
        pipeline_schema = {
            "type": "function",
            "function": {
                "name": "dispatch_sub_agent_pipeline",
                "description": (
                    "Run sub-agent stages strictly in order: each stage's final answer is "
                    "automatically injected as context into the next stage. Use for sequential "
                    "refinement workflows (e.g. spectrum parsing -> fragment mechanism -> library "
                    "validation -> structure proposal) and produce -> critique -> revise loops. "
                    "Intermediate results stay inside the pipeline; only the stage results JSON is returned."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "stages_json": {
                            "type": "string",
                            "description": (
                                "JSON string of an ordered stage list. Each stage supports: agent_name, query, "
                                "optional system_prompt, optional max_step, optional task_id. "
                                f"agent_name must be one of: {available_names}. "
                                "Stages run in the given order; each later stage receives all prior stages' "
                                "final answers as [Pipeline Context] in its prompt."
                            ),
                        },
                        "default_max_steps": {
                            "type": "integer",
                            "description": "Fallback max ReAct steps per stage.",
                            "default": 40,
                            "minimum": 1,
                        },
                    },
                    "required": ["stages_json"],
                },
            },
        }

        has_pipeline_schema = any(
            isinstance(tool, dict)
            and tool.get("type") == "function"
            and isinstance(tool.get("function"), dict)
            and tool.get("function", {}).get("name") == "dispatch_sub_agent_pipeline"
            for tool in self.tools
        )
        if not has_pipeline_schema:
            self.tools.append(pipeline_schema)

    # ------------------------------
    # The following code will soon be deprecated.
    # ------------------------------

    def enable_sub_agent_debate_tool(self) -> None:
        if not self.sub_agents:
            raise ValueError("No sub_agents registered. Call register_sub_agents first.")

        debate_tool = create_debate_sub_agents_tool(self.sub_agents, owner=self)
        debate_tool.__name__ = "dispatch_sub_agents_debate"
        debate_tool.__qualname__ = "dispatch_sub_agents_debate"

        self.register_tool_functions({"dispatch_sub_agents_debate": debate_tool})
        available_names = ", ".join(self.sub_agents.keys())
        debate_schema = {
            "type": "function",
            "function": {
                "name": "dispatch_sub_agents_debate",
                "description": (
                    "Dispatch once, then run multi-round text-only debate among sub-agents, "
                    "and return a shared message panel digest for final synthesis."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "tasks_json": {
                            "type": "string",
                            "description": (
                                "JSON string list of task objects. Each task supports: agent_name, query, optional system_prompt, optional max_step, optional task_id. "
                                f"agent_name must be one of: {available_names}. "
                                "In debate mode, each agent_name should appear at most once."
                            ),
                        },
                        "discussion_rounds": {
                            "type": "integer",
                            "description": "Number of text-only discussion rounds per outer iteration.",
                            "default": 3,
                            "minimum": 1,
                        },
                        "outer_iterations": {
                            "type": "integer",
                            "description": "Number of fixed outer iterations.",
                            "default": 3,
                            "minimum": 1,
                        },
                    },
                    "required": ["tasks_json"],
                },
            },
        }

        has_debate_schema = any(
            isinstance(tool, dict)
            and tool.get("type") == "function"
            and isinstance(tool.get("function"), dict)
            and tool.get("function", {}).get("name") == "dispatch_sub_agents_debate"
            for tool in self.tools
        )
        if not has_debate_schema:
            self.tools.append(debate_schema)

    def enable_sub_agent_chain_tool(self) -> None:
        if not self.sub_agents:
            raise ValueError("No sub_agents registered. Call register_sub_agents first.")

        chain_tool = create_chain_sub_agents_tool(self.sub_agents, owner=self)
        chain_tool.__name__ = "dispatch_sub_agents_chain"
        chain_tool.__qualname__ = "dispatch_sub_agents_chain"

        self.register_tool_functions({"dispatch_sub_agents_chain": chain_tool})
        available_names = ", ".join(self.sub_agents.keys())
        chain_schema = {
            "type": "function",
            "function": {
                "name": "dispatch_sub_agents_chain",
                "description": (
                    "Dispatch once and run fixed outer-iteration chain refinement. "
                    "Each round executes sub-agent react_invoke in parallel and appends final summaries "
                    "to a persistent message board."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "tasks_json": {
                            "type": "string",
                            "description": (
                                "JSON string list of task objects. Each task supports: agent_name, query, optional system_prompt, optional max_step, optional task_id. "
                                f"agent_name must be one of: {available_names}. "
                                "In chain mode, each agent_name should appear at most once."
                            ),
                        },
                        "outer_iterations": {
                            "type": "integer",
                            "description": "Number of fixed outer iterations for chain refinement.",
                            "default": 3,
                            "minimum": 1,
                        },
                    },
                    "required": ["tasks_json"],
                },
            },
        }

        has_chain_schema = any(
            isinstance(tool, dict)
            and tool.get("type") == "function"
            and isinstance(tool.get("function"), dict)
            and tool.get("function", {}).get("name") == "dispatch_sub_agents_chain"
            for tool in self.tools
        )
        if not has_chain_schema:
            self.tools.append(chain_schema)
