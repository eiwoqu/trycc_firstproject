from abc import ABC, abstractmethod
from pydantic import BaseModel


class ToolResult(BaseModel):
    success: bool
    output: str
    error: str = ""


class BaseTool(ABC):
    name: str = ""
    description: str = ""
    parameters: dict = {}

    def to_schema(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }

    @abstractmethod
    async def run(self, **kwargs) -> ToolResult:
        ...
