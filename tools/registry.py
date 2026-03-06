from .base import BaseTool, ToolResult
from .web_search import WebSearchTool
from .file_access import FileAccessTool


class ToolRegistry:
    """Central registry for all available tools. Add new tools here."""

    def __init__(self):
        self._tools: dict[str, BaseTool] = {}
        # Register built-in tools
        self.register(WebSearchTool())
        self.register(FileAccessTool())

    def register(self, tool: BaseTool):
        self._tools[tool.name] = tool

    def unregister(self, name: str):
        self._tools.pop(name, None)

    def get(self, name: str) -> BaseTool | None:
        return self._tools.get(name)

    def list_tools(self) -> list[BaseTool]:
        return list(self._tools.values())

    def list_schemas(self) -> list[dict]:
        return [t.to_schema() for t in self._tools.values()]

    def list_info(self) -> list[dict]:
        return [
            {
                "name": t.name,
                "description": t.description,
                "enabled": True,
            }
            for t in self._tools.values()
        ]

    async def execute(self, name: str, kwargs: dict) -> ToolResult:
        tool = self.get(name)
        if not tool:
            return ToolResult(success=False, output="", error=f"Tool '{name}' not found")
        return await tool.run(**kwargs)
