import json
from typing import AsyncGenerator
import anthropic
from .base import BaseModel, ModelConfig, Message


class ClaudeModel(BaseModel):
    def __init__(self, config: ModelConfig):
        super().__init__(config)
        kwargs = {"api_key": config.api_key}
        if config.base_url:
            kwargs["base_url"] = config.base_url
        self.client = anthropic.AsyncAnthropic(**kwargs)

    async def chat_stream(
        self,
        messages: list[Message],
        tools: list[dict],
        system_prompt: str = "",
    ) -> AsyncGenerator[dict, None]:
        # Convert messages to Anthropic format
        anthropic_messages = []
        for msg in messages:
            if msg.role == "system":
                continue  # system handled separately
            if msg.role == "tool":
                # tool result
                anthropic_messages.append({
                    "role": "user",
                    "content": [{
                        "type": "tool_result",
                        "tool_use_id": msg.tool_call_id,
                        "content": str(msg.content),
                    }]
                })
            elif msg.role == "assistant" and msg.tool_calls:
                # assistant with tool calls
                content = []
                if msg.content:
                    content.append({"type": "text", "text": str(msg.content)})
                for tc in msg.tool_calls:
                    content.append({
                        "type": "tool_use",
                        "id": tc["id"],
                        "name": tc["name"],
                        "input": tc["input"],
                    })
                anthropic_messages.append({"role": "assistant", "content": content})
            else:
                anthropic_messages.append({"role": msg.role, "content": str(msg.content)})

        # Build tools in Anthropic format
        anthropic_tools = []
        for tool in tools:
            anthropic_tools.append({
                "name": tool["name"],
                "description": tool["description"],
                "input_schema": tool["parameters"],
            })

        kwargs = {
            "model": self.config.model_id,
            "max_tokens": self.config.max_tokens,
            "messages": anthropic_messages,
        }
        if system_prompt:
            kwargs["system"] = system_prompt
        if anthropic_tools:
            kwargs["tools"] = anthropic_tools

        async with self.client.messages.stream(**kwargs) as stream:
            current_tool_id = None
            current_tool_name = None
            current_tool_input_json = ""
            in_tool_block = False

            async for event in stream:
                etype = event.type

                if etype == "content_block_start":
                    block = event.content_block
                    if block.type == "tool_use":
                        in_tool_block = True
                        current_tool_id = block.id
                        current_tool_name = block.name
                        current_tool_input_json = ""

                elif etype == "content_block_delta":
                    delta = event.delta
                    if delta.type == "text_delta":
                        yield {"type": "text", "content": delta.text}
                    elif delta.type == "input_json_delta":
                        current_tool_input_json += delta.partial_json

                elif etype == "content_block_stop":
                    if in_tool_block and current_tool_name:
                        try:
                            tool_input = json.loads(current_tool_input_json) if current_tool_input_json else {}
                        except json.JSONDecodeError:
                            tool_input = {}
                        yield {
                            "type": "tool_call",
                            "id": current_tool_id,
                            "name": current_tool_name,
                            "input": tool_input,
                        }
                        in_tool_block = False
                        current_tool_id = None
                        current_tool_name = None

                elif etype == "message_stop":
                    final = await stream.get_final_message()
                    yield {"type": "done", "stop_reason": final.stop_reason}
