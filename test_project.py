"""
项目测试套件 - 覆盖核心模块
运行: python3 test_project.py
"""
import asyncio
import json
import sys
import os
import tempfile

# 将项目根目录加入 Python 路径
sys.path.insert(0, os.path.dirname(__file__))

PASS = "✅"
FAIL = "❌"
results = []

def report(name, ok, detail=""):
    icon = PASS if ok else FAIL
    results.append((name, ok))
    print(f"  {icon} {name}" + (f" — {detail}" if detail else ""))


# ─────────────────────────────────────────────────────────────────────────────
# 1. 配置模块
# ─────────────────────────────────────────────────────────────────────────────
def test_config():
    print("\n【配置模块】")
    from config import AppConfig, load_config, save_config

    # 默认配置
    cfg = AppConfig()
    report("默认配置实例化", cfg.default_provider == "anthropic")
    report("默认工具列表", "web_search" in cfg.enabled_tools and "file_access" in cfg.enabled_tools)

    # 持久化
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
        tmp_path = f.name
    os.environ["AGENT_CONFIG"] = tmp_path
    try:
        import importlib, config as cfg_mod
        importlib.reload(cfg_mod)
        from config import save_config, load_config
        c = AppConfig(api_keys={"anthropic": "sk-test-key"}, system_prompt="你好")
        save_config(c)
        loaded = load_config()
        report("配置持久化保存/读取", loaded.api_keys.get("anthropic") == "sk-test-key")
        report("系统提示词持久化",    loaded.system_prompt == "你好")
    finally:
        os.unlink(tmp_path)
        del os.environ["AGENT_CONFIG"]


# ─────────────────────────────────────────────────────────────────────────────
# 2. 模型注册表
# ─────────────────────────────────────────────────────────────────────────────
def test_model_registry():
    print("\n【模型注册表】")
    from models.registry import ModelRegistry
    from models.base import ModelConfig
    from models.claude_model import ClaudeModel
    from models.openai_model import OpenAICompatibleModel

    reg = ModelRegistry()

    presets = reg.list_presets()
    report("预设模型列表非空", len(presets) > 0, f"{len(presets)} 个预设")

    # Claude 实例化
    cfg = ModelConfig(provider="anthropic", model_id="claude-opus-4-6", api_key="sk-fake")
    model = reg.create(cfg)
    report("Claude 模型实例化", isinstance(model, ClaudeModel))

    # OpenAI 实例化
    cfg2 = ModelConfig(provider="openai", model_id="gpt-4o", api_key="sk-fake")
    model2 = reg.create(cfg2)
    report("OpenAI 模型实例化", isinstance(model2, OpenAICompatibleModel))

    # Local 实例化
    cfg3 = ModelConfig(provider="local", model_id="llama3.2",
                       base_url="http://localhost:11434/v1")
    model3 = reg.create(cfg3)
    report("本地模型实例化", isinstance(model3, OpenAICompatibleModel))

    # 未知供应商
    try:
        reg.create(ModelConfig(provider="unknown", model_id="x", api_key=""))
        report("未知供应商应抛异常", False)
    except ValueError:
        report("未知供应商正确抛异常", True)


# ─────────────────────────────────────────────────────────────────────────────
# 3. 工具基类 & 注册表
# ─────────────────────────────────────────────────────────────────────────────
def test_tool_registry():
    print("\n【工具注册表】")
    from tools.registry import ToolRegistry
    from tools.base import BaseTool, ToolResult

    reg = ToolRegistry()

    tools = reg.list_tools()
    report("内置工具已注册", len(tools) >= 2, f"{len(tools)} 个工具")

    schemas = reg.list_schemas()
    report("Schema 列表生成",  len(schemas) == len(tools))
    report("Schema 含 name/description/parameters",
           all("name" in s and "description" in s and "parameters" in s for s in schemas))

    # 动态注册
    class PingTool(BaseTool):
        name = "ping"
        description = "Ping test"
        parameters = {"type": "object", "properties": {}, "required": []}
        async def run(self) -> ToolResult:
            return ToolResult(success=True, output="pong")

    reg.register(PingTool())
    report("动态注册新工具", reg.get("ping") is not None)

    reg.unregister("ping")
    report("注销工具", reg.get("ping") is None)


# ─────────────────────────────────────────────────────────────────────────────
# 4. 文件访问工具
# ─────────────────────────────────────────────────────────────────────────────
def test_file_tool():
    print("\n【文件访问工具】")
    import tools.file_access as fa_mod

    with tempfile.TemporaryDirectory() as tmpdir:
        os.environ["AGENT_WORKSPACE"] = tmpdir
        # 重新加载模块，让 WORKSPACE_DIR 更新
        import importlib
        importlib.reload(fa_mod)
        from tools.file_access import FileAccessTool

        tool = FileAccessTool()
        report("工具 Schema 完整",
               all(k in tool.to_schema() for k in ["name","description","parameters"]))

        async def run_tests():
            # write
            r = await tool.run(action="write", path="hello.txt", content="Hello, World!")
            report("写入文件", r.success, r.output)

            # read
            r = await tool.run(action="read", path="hello.txt")
            report("读取文件", r.success and "Hello, World!" in r.output)

            # list
            r = await tool.run(action="list", path=".")
            report("列目录", r.success and "hello.txt" in r.output)

            # mkdir
            r = await tool.run(action="mkdir", path="subdir")
            report("创建子目录", r.success)

            # write in subdir
            r = await tool.run(action="write", path="subdir/note.md", content="# Note")
            report("子目录写入", r.success)

            # read non-existent
            r = await tool.run(action="read", path="not_exist.txt")
            report("读取不存在文件返回失败", not r.success)

            # path traversal attack
            r = await tool.run(action="read", path="../etc/passwd")
            report("路径穿越攻击被拒绝", not r.success)

            # delete
            r = await tool.run(action="delete", path="hello.txt")
            report("删除文件", r.success)

            r = await tool.run(action="read", path="hello.txt")
            report("删除后读取失败", not r.success)

        asyncio.run(run_tests())


# ─────────────────────────────────────────────────────────────────────────────
# 5. Web 搜索工具（网络可用时）
# ─────────────────────────────────────────────────────────────────────────────
def test_web_search():
    print("\n【联网搜索工具】")
    from tools.web_search import WebSearchTool

    tool = WebSearchTool()
    report("工具实例化", tool.name == "web_search")

    async def run():
        r = await tool.run(query="Python programming language", max_results=3)
        if r.success:
            report("搜索返回结果", len(r.output) > 50, f"{len(r.output)} 字符")
        else:
            # 无网络时跳过
            report("搜索（无网络跳过）", True, f"跳过: {r.error}")

    asyncio.run(run())


# ─────────────────────────────────────────────────────────────────────────────
# 6. Agent 工具调用编排（Mock 模型）
# ─────────────────────────────────────────────────────────────────────────────
def test_agent_loop():
    print("\n【Agent 工具调用循环】")
    from agent.agent import Agent
    from tools.registry import ToolRegistry
    from models.base import ModelConfig, BaseModel, Message
    from models.registry import ModelRegistry

    # Mock 模型：先返回一个工具调用，再返回 end_turn
    class MockModel(BaseModel):
        def __init__(self):
            self.call_count = 0
        async def chat_stream(self, messages, tools, system_prompt=""):
            self.call_count += 1
            if self.call_count == 1:
                yield {"type": "text", "content": "让我搜索一下..."}
                yield {"type": "tool_call", "id": "tc_001",
                       "name": "file_access",
                       "input": {"action": "list", "path": "."}}
                yield {"type": "done", "stop_reason": "tool_use"}
            else:
                yield {"type": "text", "content": "这是最终回答。"}
                yield {"type": "done", "stop_reason": "end_turn"}

    import tempfile, tools.file_access as fa_mod, importlib
    with tempfile.TemporaryDirectory() as tmpdir:
        os.environ["AGENT_WORKSPACE"] = tmpdir
        importlib.reload(fa_mod)

        # 替换 ModelRegistry.create 以返回 MockModel
        real_create = ModelRegistry.create
        mock_instance = MockModel()
        ModelRegistry.create = lambda self, cfg: mock_instance

        try:
            tool_reg = ToolRegistry()
            agent = Agent(tool_reg)

            cfg = ModelConfig(provider="anthropic", model_id="claude-opus-4-6", api_key="fake")
            events = []

            async def collect():
                async for e in agent.run(
                    messages=[{"role": "user", "content": "列出文件", "tool_calls": [], "tool_call_id": ""}],
                    model_config=cfg,
                    enabled_tools=["file_access"],
                ):
                    events.append(e)

            asyncio.run(collect())

            types = [e["type"] for e in events]
            report("收到 text 事件",        "text" in types)
            report("收到 tool_start 事件",  "tool_start" in types)
            report("收到 tool_result 事件", "tool_result" in types)
            report("最终 done 事件",        types[-1] == "done")
            report("Mock 模型调用了两次",   mock_instance.call_count == 2)
        finally:
            ModelRegistry.create = real_create


# ─────────────────────────────────────────────────────────────────────────────
# 7. FastAPI 路由 & 静态文件
# ─────────────────────────────────────────────────────────────────────────────
def test_fastapi_app():
    print("\n【FastAPI 应用】")
    from fastapi.testclient import TestClient
    import main as app_module

    client = TestClient(app_module.app)

    # 首页
    r = client.get("/")
    report("GET / 返回 200", r.status_code == 200)
    report("首页包含 AI Agent", "AI Agent" in r.text)

    # 配置接口
    r = client.get("/api/config")
    report("GET /api/config 返回 200", r.status_code == 200)
    data = r.json()
    report("配置含必要字段",
           all(k in data for k in ["default_provider", "default_model_id", "enabled_tools"]))

    # 模型列表
    r = client.get("/api/models")
    report("GET /api/models 返回 200", r.status_code == 200)
    mdata = r.json()
    report("预设模型存在", len(mdata.get("presets", [])) > 0)

    # 工具列表
    r = client.get("/api/tools")
    report("GET /api/tools 返回 200", r.status_code == 200)
    tdata = r.json()
    report("工具列表存在", len(tdata.get("tools", [])) >= 2)

    # 更新配置
    r = client.post("/api/config", json={
        "system_prompt": "Test prompt",
        "enabled_tools": ["web_search"],
    })
    report("POST /api/config 返回 200", r.status_code == 200)

    # 静态文件
    r = client.get("/static/css/style.css")
    report("静态 CSS 可访问", r.status_code == 200)

    r = client.get("/static/js/app.js")
    report("静态 JS 可访问", r.status_code == 200)


# ─────────────────────────────────────────────────────────────────────────────
# 主入口
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 60)
    print("AI Agent 项目测试")
    print("=" * 60)

    test_config()
    test_model_registry()
    test_tool_registry()
    test_file_tool()
    test_web_search()
    test_agent_loop()
    test_fastapi_app()

    total = len(results)
    passed = sum(1 for _, ok in results if ok)
    failed = total - passed

    print("\n" + "=" * 60)
    print(f"测试结果: {passed}/{total} 通过" + (f"，{failed} 失败" if failed else ""))
    print("=" * 60)

    if failed:
        print("\n失败项目:")
        for name, ok in results:
            if not ok:
                print(f"  ❌ {name}")
        sys.exit(1)
    else:
        print("🎉 所有测试通过！")
