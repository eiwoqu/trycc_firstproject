from .base import BaseTool, ToolResult


class WebSearchTool(BaseTool):
    name = "web_search"
    description = (
        "Search the internet for up-to-date information. "
        "Use this to find current facts, news, documentation, or any information not in your training data."
    )
    parameters = {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "The search query to look up",
            },
            "max_results": {
                "type": "integer",
                "description": "Maximum number of results to return (default: 5)",
                "default": 5,
            },
        },
        "required": ["query"],
    }

    async def run(self, query: str, max_results: int = 5) -> ToolResult:
        try:
            from duckduckgo_search import DDGS
            results = []
            with DDGS() as ddgs:
                for r in ddgs.text(query, max_results=max_results):
                    results.append(
                        f"**{r.get('title', 'No title')}**\n"
                        f"URL: {r.get('href', '')}\n"
                        f"{r.get('body', '')}\n"
                    )
            if not results:
                return ToolResult(success=True, output="No results found.")
            output = f"Search results for: {query}\n\n" + "\n---\n".join(results)
            return ToolResult(success=True, output=output)
        except Exception as e:
            return ToolResult(success=False, output="", error=f"Search failed: {e}")
