from abc import ABC, abstractmethod
from typing import AsyncGenerator, Any
from pydantic import BaseModel as PydanticBaseModel


class ModelConfig(PydanticBaseModel):
    model_config = {"protected_namespaces": ()}

    provider: str
    model_id: str
    api_key: str = ""
    base_url: str = ""
    display_name: str = ""
    max_tokens: int = 4096
    temperature: float = 0.7


class Message(PydanticBaseModel):
    role: str  # "user" | "assistant" | "system" | "tool"
    content: Any
    tool_calls: list = []
    tool_call_id: str = ""


class BaseModel(ABC):
    def __init__(self, config: ModelConfig):
        self.config = config

    @abstractmethod
    async def chat_stream(
        self,
        messages: list[Message],
        tools: list[dict],
        system_prompt: str = "",
    ) -> AsyncGenerator[dict, None]:
        """
        Stream chat completions. Yields dicts:
          {"type": "text", "content": str}
          {"type": "tool_call", "id": str, "name": str, "input": dict}
          {"type": "done", "stop_reason": str}
        """
        ...
