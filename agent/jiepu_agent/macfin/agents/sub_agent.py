from .tool_agent import ToolAgent


class SubAgent(ToolAgent):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
