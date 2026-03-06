import json
from typing import AsyncGenerator
from models.base import BaseModel, Message, ModelConfig
from models.registry import ModelRegistry
from tools.registry import ToolRegistry


class Agent:
    """
    AI Agent with tool-calling support.
    Manages the agentic loop: call model -> execute tools -> call model again.
    """

    MAX_TOOL_ROUNDS = 10
    DEFAULT_SYSTEM_PROMPT = (
        "You are a helpful AI assistant with access to tools. "
        "When you need to search the internet or access files, use the appropriate tools. "
        "Think step by step and use tools proactively to give accurate, up-to-date answers."
    )

    def __init__(self, tool_registry: ToolRegistry):
        self.tool_registry = tool_registry
        self.model_registry = ModelRegistry()

    async def run(
        self,
        messages: list[dict],
        model_config: ModelConfig,
        system_prompt: str = "",
        enabled_tools: list[str] | None = None,
    ) -> AsyncGenerator[dict, None]:
        """
        Run the agent loop and stream events:
          {"type": "text", "content": str}          - streamed text token
          {"type": "tool_start", "name": str, "input": dict}  - tool is about to run
          {"type": "tool_result", "name": str, "output": str, "success": bool}
          {"type": "done"}
          {"type": "error", "message": str}
        """
        model: BaseModel = self.model_registry.create(model_config)

        # Build tool schemas filtered by enabled_tools
        all_schemas = self.tool_registry.list_schemas()
        if enabled_tools is not None:
            tool_schemas = [s for s in all_schemas if s["name"] in enabled_tools]
        else:
            tool_schemas = all_schemas

        # Convert raw dicts to Message objects
        conv_messages = [Message(**m) for m in messages]
        sys_prompt = system_prompt or self.DEFAULT_SYSTEM_PROMPT

        for _round in range(self.MAX_TOOL_ROUNDS):
            tool_calls_this_round = []
            text_buffer = ""

            # Stream from model
            async for event in model.chat_stream(conv_messages, tool_schemas, sys_prompt):
                etype = event["type"]

                if etype == "text":
                    text_buffer += event["content"]
                    yield event

                elif etype == "tool_call":
                    tool_calls_this_round.append(event)

                elif etype == "done":
                    stop_reason = event.get("stop_reason", "stop")

                    # If no tool calls, we're done
                    if not tool_calls_this_round:
                        yield {"type": "done"}
                        return

                    # Add assistant message with tool calls
                    conv_messages.append(Message(
                        role="assistant",
                        content=text_buffer,
                        tool_calls=[
                            {"id": tc["id"], "name": tc["name"], "input": tc["input"]}
                            for tc in tool_calls_this_round
                        ],
                    ))

                    # Execute each tool and add results
                    for tc in tool_calls_this_round:
                        tool_name = tc["name"]
                        tool_input = tc["input"]
                        tool_id = tc["id"]

                        yield {"type": "tool_start", "name": tool_name, "input": tool_input}

                        result = await self.tool_registry.execute(tool_name, tool_input)

                        yield {
                            "type": "tool_result",
                            "name": tool_name,
                            "output": result.output if result.success else result.error,
                            "success": result.success,
                        }

                        # Add tool result to conversation
                        content = result.output if result.success else f"Error: {result.error}"
                        conv_messages.append(Message(
                            role="tool",
                            content=content,
                            tool_call_id=tool_id,
                        ))

                    text_buffer = ""
                    break  # next round

        else:
            yield {"type": "error", "message": "Maximum tool-calling rounds reached."}
            yield {"type": "done"}
