# AI Agent - 多模型智能对话工具

一个可扩展的 AI Agent，支持工具调用（联网搜索、本地文件访问），可配置多种大模型和本地模型，并提供简洁的聊天界面。

## 功能特性

- 🤖 **多模型支持**：Claude (Anthropic)、OpenAI GPT、本地模型 (Ollama / LM Studio)
- 🔧 **工具调用**：联网搜索（DuckDuckGo）、本地文件读写
- ➕ **可扩展工具**：继承 `BaseTool` 即可添加新工具
- 💬 **流式聊天**：WebSocket 实时流式输出
- ⚙️ **配置界面**：通过 UI 配置 API Key、模型、系统提示词
- 🔒 **安全文件访问**：文件操作限制在 workspace 目录内

## 快速启动

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 配置 API Key（可选，也可在界面中配置）
cp .env.example .env
# 编辑 .env 填入你的 API Key

# 3. 启动服务
python main.py

# 4. 访问
open http://localhost:8000
```

## 目录结构

```
├── main.py            # FastAPI 入口
├── config.py          # 配置管理
├── agent/
│   └── agent.py       # Agent 主循环（工具调用编排）
├── models/
│   ├── base.py        # 模型基类
│   ├── claude_model.py   # Claude / Anthropic
│   ├── openai_model.py   # OpenAI 及兼容本地模型
│   └── registry.py    # 模型注册表
├── tools/
│   ├── base.py        # 工具基类
│   ├── web_search.py  # 联网搜索工具
│   ├── file_access.py # 文件访问工具
│   └── registry.py    # 工具注册表
└── static/            # 前端 (HTML/CSS/JS)
```

## 添加自定义工具

```python
# tools/my_tool.py
from tools.base import BaseTool, ToolResult

class MyTool(BaseTool):
    name = "my_tool"
    description = "这个工具做 XXX"
    parameters = {
        "type": "object",
        "properties": {
            "input": {"type": "string", "description": "输入参数"}
        },
        "required": ["input"],
    }

    async def run(self, input: str) -> ToolResult:
        result = f"处理结果: {input}"
        return ToolResult(success=True, output=result)
```

然后在 `tools/registry.py` 的 `__init__` 中注册：

```python
from .my_tool import MyTool
self.register(MyTool())
```

## 支持的模型

| 供应商 | 模型 | 说明 |
|--------|------|------|
| Anthropic | claude-opus-4-6 | 最强推理 |
| Anthropic | claude-sonnet-4-6 | 均衡 |
| Anthropic | claude-haiku-4-5 | 快速廉价 |
| OpenAI | gpt-4o | OpenAI 旗舰 |
| OpenAI | gpt-4o-mini | 轻量版 |
| 本地 | 任意 Ollama 模型 | http://localhost:11434/v1 |
| 本地 | LM Studio | http://localhost:1234/v1 |

## 环境变量

| 变量 | 说明 |
|------|------|
| `AGENT_WORKSPACE` | 文件工具的工作目录（默认 `~/agent_workspace`）|
| `AGENT_CONFIG` | 配置文件路径（默认 `~/.ai_agent_config.json`）|
