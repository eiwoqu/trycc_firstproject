import json
from typing import AsyncGenerator
from openai import AsyncOpenAI
from .base import BaseModel, ModelConfig, Message


class OpenAICompatibleModel(BaseModel):
    """Supports OpenAI API and any OpenAI-compatible local models (Ollama, LM Studio, etc.)"""

    def __init__(self, config: ModelConfig):
        super().__init__(config)
        kwargs = {"api_key": config.api_key or "ollama"}
        if config.base_url:
            kwargs["base_url"] = config.base_url
        self.client = AsyncOpenAI(**kwargs)

    async def chat_stream(
        self,
        messages: list[Message],
        tools: list[dict],
        system_prompt: str = "",
    ) -> AsyncGenerator[dict, None]:
        # Build OpenAI-format messages
        oai_messages = []
        if system_prompt:
            oai_messages.append({"role": "system", "content": system_prompt})

        for msg in messages:
            if msg.role == "system":
                oai_messages.append({"role": "system", "content": str(msg.content)})
            elif msg.role == "tool":
                oai_messages.append({
                    "role": "tool",
                    "tool_call_id": msg.tool_call_id,
                    "content": str(msg.content),
                })
            elif msg.role == "assistant" and msg.tool_calls:
                oai_messages.append({
                    "role": "assistant",
                    "content": str(msg.content) if msg.content else None,
                    "tool_calls": [
                        {
                            "id": tc["id"],
                            "type": "function",
                            "function": {
                                "name": tc["name"],
                                "arguments": json.dumps(tc["input"]),
                            }
                        }
                        for tc in msg.tool_calls
                    ]
                })
            else:
                oai_messages.append({"role": msg.role, "content": str(msg.content)})

        # Build OpenAI tools
        oai_tools = []
        for tool in tools:
            oai_tools.append({
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool["description"],
                    "parameters": tool["parameters"],
                }
            })

        kwargs = {
            "model": self.config.model_id,
            "messages": oai_messages,
            "max_tokens": self.config.max_tokens,
            "temperature": self.config.temperature,
            "stream": True,
        }
        if oai_tools:
            kwargs["tools"] = oai_tools

        stream = await self.client.chat.completions.create(**kwargs)

        tool_calls_accumulator = {}
        stop_reason = "stop"

        async for chunk in stream:
            choice = chunk.choices[0] if chunk.choices else None
            if not choice:
                continue

            delta = choice.delta
            finish_reason = choice.finish_reason

            # Text content
            if delta.content:
                yield {"type": "text", "content": delta.content}

            # Tool calls streaming
            if delta.tool_calls:
                for tc_delta in delta.tool_calls:
                    idx = tc_delta.index
                    if idx not in tool_calls_accumulator:
                        tool_calls_accumulator[idx] = {
                            "id": "",
                            "name": "",
                            "arguments": "",
                        }
                    if tc_delta.id:
                        tool_calls_accumulator[idx]["id"] += tc_delta.id
                    if tc_delta.function:
                        if tc_delta.function.name:
                            tool_calls_accumulator[idx]["name"] += tc_delta.function.name
                        if tc_delta.function.arguments:
                            tool_calls_accumulator[idx]["arguments"] += tc_delta.function.arguments

            if finish_reason:
                stop_reason = finish_reason

        # Emit accumulated tool calls
        for idx in sorted(tool_calls_accumulator.keys()):
            tc = tool_calls_accumulator[idx]
            try:
                tool_input = json.loads(tc["arguments"]) if tc["arguments"] else {}
            except json.JSONDecodeError:
                tool_input = {}
            yield {
                "type": "tool_call",
                "id": tc["id"],
                "name": tc["name"],
                "input": tool_input,
            }

        yield {"type": "done", "stop_reason": stop_reason}
