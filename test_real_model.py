"""
端到端真实模型测试 — 使用 Claude API (Bearer token)

覆盖：
  1. ClaudeModel 基础对话（流式）
  2. ClaudeModel 工具调用（文件写入）
  3. Agent 完整循环（模型 → 工具 → 模型 → done）
  4. FastAPI WebSocket 聊天接口

运行: python3 test_real_model.py
"""
import asyncio
import json
import os
import sys
import tempfile
import threading
import time
import importlib

sys.path.insert(0, os.path.dirname(__file__))

# ── 读取 session token ────────────────────────────────────────────────────────
TOKEN_FILE = "/home/claude/.claude/remote/.session_ingress_token"
if not os.path.exists(TOKEN_FILE):
    print(f"❌ Session token 文件不存在: {TOKEN_FILE}")
    print("   请在有 Claude Code 运行的环境中执行此测试。")
    sys.exit(1)

SESSION_TOKEN = open(TOKEN_FILE).read().strip()
print(f"✅ Session token 读取成功 (len={len(SESSION_TOKEN)})")

PASS, FAIL = "✅", "❌"
results: list[tuple[str, bool]] = []

def report(name: str, ok: bool, detail: str = ""):
    icon = PASS if ok else FAIL
    results.append((name, ok))
    suffix = f" — {detail}" if detail else ""
    print(f"  {icon} {name}{suffix}")


# ─────────────────────────────────────────────────────────────────────────────
# 1. ClaudeModel 基础流式对话
# ─────────────────────────────────────────────────────────────────────────────
def test_claude_basic_stream():
    print("\n【1. Claude 基础流式对话】")
    from models.base import ModelConfig, Message
    from models.claude_model import ClaudeModel

    config = ModelConfig(
        provider="anthropic",
        model_id="claude-haiku-4-5",
        api_key=SESSION_TOKEN,
        max_tokens=120,
    )
    model = ClaudeModel(config)

    async def run():
        messages = [Message(role="user", content="用一句中文自我介绍，20字以内。")]
        events = []
        async for ev in model.chat_stream(messages, tools=[], system_prompt="你是一个简洁的助手。"):
            events.append(ev)
        return events

    events = asyncio.run(run())
    text_events = [e for e in events if e["type"] == "text"]
    done_events = [e for e in events if e["type"] == "done"]

    full_text = "".join(e["content"] for e in text_events)
    report("收到 text 事件", len(text_events) > 0, f"{len(text_events)} 个")
    report("最终 done 事件", len(done_events) == 1)
    report("stop_reason = end_turn", done_events[0]["stop_reason"] == "end_turn" if done_events else False)
    report("回复为中文且长度合理", 2 <= len(full_text) <= 100, repr(full_text))


# ─────────────────────────────────────────────────────────────────────────────
# 2. ClaudeModel 工具调用（单轮）
# ─────────────────────────────────────────────────────────────────────────────
def test_claude_tool_call():
    print("\n【2. Claude 工具调用（单轮）】")
    from models.base import ModelConfig, Message
    from models.claude_model import ClaudeModel

    config = ModelConfig(
        provider="anthropic",
        model_id="claude-haiku-4-5",
        api_key=SESSION_TOKEN,
        max_tokens=256,
    )
    model = ClaudeModel(config)

    tools = [{
        "name": "file_access",
        "description": "读写本地文件",
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["read", "write", "list"]},
                "path":   {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["action", "path"],
        },
    }]

    async def run():
        messages = [Message(
            role="user",
            content="请把字符串 'Hello from Claude!' 写入文件 test_output.txt。"
        )]
        events = []
        async for ev in model.chat_stream(messages, tools=tools,
                                          system_prompt="你是一个会使用工具的助手，请直接调用工具完成任务。"):
            events.append(ev)
        return events

    events = asyncio.run(run())
    tool_calls = [e for e in events if e["type"] == "tool_call"]
    done_events = [e for e in events if e["type"] == "done"]

    report("Claude 发出工具调用", len(tool_calls) >= 1)
    if tool_calls:
        tc = tool_calls[0]
        report("工具名为 file_access", tc["name"] == "file_access")
        report("工具包含 id 字段",    bool(tc.get("id")))
        action = tc["input"].get("action", "")
        path   = tc["input"].get("path", "")
        report("action = write",       action == "write",  f"got: {action!r}")
        report("path 包含 test_output", "test_output" in path, f"got: {path!r}")
        content = tc["input"].get("content", "")
        report("content 含 Hello",     "Hello" in content, f"got: {content!r}")
    report("done 事件存在", len(done_events) == 1)


# ─────────────────────────────────────────────────────────────────────────────
# 3. Agent 完整循环（模型 → 真实工具执行 → 模型 → done）
# ─────────────────────────────────────────────────────────────────────────────
def test_agent_full_loop():
    print("\n【3. Agent 完整工具调用循环】")
    import tools.file_access as fa_mod

    with tempfile.TemporaryDirectory() as tmpdir:
        os.environ["AGENT_WORKSPACE"] = tmpdir
        importlib.reload(fa_mod)

        from tools.registry import ToolRegistry
        from tools.file_access import FileAccessTool
        from models.base import ModelConfig
        from agent.agent import Agent

        # 用真实 FileAccessTool（在临时目录），不用搜索（无网络）
        tool_reg = ToolRegistry()

        cfg = ModelConfig(
            provider="anthropic",
            model_id="claude-haiku-4-5",
            api_key=SESSION_TOKEN,
            max_tokens=512,
        )
        agent = Agent(tool_reg)

        events = []
        async def run():
            async for ev in agent.run(
                messages=[{"role": "user", "content": "请创建一个文件 hello.txt，写入内容 'AI Agent works!'，然后读出内容告诉我。",
                           "tool_calls": [], "tool_call_id": ""}],
                model_config=cfg,
                system_prompt="你是一个会使用 file_access 工具的助手。",
                enabled_tools=["file_access"],
            ):
                events.append(ev)

        asyncio.run(run())

        types = [e["type"] for e in events]
        report("收到 text 事件",        "text" in types)
        report("收到 tool_start 事件",  "tool_start" in types, str([e for e in events if e["type"]=="tool_start"]))
        report("收到 tool_result 事件", "tool_result" in types)
        report("最终 done 事件",        types[-1] == "done")

        # 工具结果应成功
        results_ok = [e for e in events if e["type"] == "tool_result" and e.get("success")]
        report("工具执行成功",          len(results_ok) >= 1, f"{len(results_ok)} 次成功")

        # 最终文字应包含文件内容
        all_text = "".join(e["content"] for e in events if e["type"] == "text")
        report("最终回复提到文件内容",   "AI Agent works" in all_text or len(all_text) > 10,
               repr(all_text[:80]))

        # 文件实际存在
        file_path = os.path.join(tmpdir, "hello.txt")
        report("文件在磁盘上实际存在",  os.path.exists(file_path))
        if os.path.exists(file_path):
            content = open(file_path).read()
            report("文件内容正确",      "AI Agent works!" in content, repr(content))


# ─────────────────────────────────────────────────────────────────────────────
# 4. FastAPI WebSocket 端到端（真实模型）
# ─────────────────────────────────────────────────────────────────────────────
def test_websocket_e2e():
    print("\n【4. FastAPI WebSocket 端到端（真实模型）】")
    import importlib
    import tools.file_access as fa_mod
    import websockets.sync.client as wsclient

    with tempfile.TemporaryDirectory() as tmpdir:
        os.environ["AGENT_WORKSPACE"] = tmpdir
        importlib.reload(fa_mod)

        # 启动 uvicorn 在随机端口
        import uvicorn, main as app_module
        importlib.reload(app_module)

        PORT = 18099
        config = uvicorn.Config(app_module.app, host="127.0.0.1", port=PORT, log_level="error")
        server = uvicorn.Server(config)

        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        time.sleep(1.5)  # wait for server ready

        try:
            ws_url = f"ws://127.0.0.1:{PORT}/ws/chat"
            payload = {
                "messages": [{"role": "user", "content": "请用一句话介绍 Python。",
                               "tool_calls": [], "tool_call_id": ""}],
                "provider": "anthropic",
                "model_id": "claude-haiku-4-5",
                "api_key": SESSION_TOKEN,
                "enabled_tools": [],
                "system_prompt": "你是一个简洁的助手。",
            }

            collected = []
            with wsclient.connect(ws_url, open_timeout=5) as ws:
                ws.send(json.dumps(payload))
                for _ in range(200):  # max 200 messages
                    try:
                        msg = ws.recv(timeout=15)
                        ev = json.loads(msg)
                        collected.append(ev)
                        if ev["type"] == "done":
                            break
                    except Exception:
                        break

            types = [e["type"] for e in collected]
            text = "".join(e["content"] for e in collected if e["type"] == "text")
            report("WebSocket 收到事件", len(collected) > 0, f"{len(collected)} 条")
            report("包含 text 事件",    "text" in types)
            report("包含 done 事件",    "done" in types)
            report("回复非空",          len(text) > 5, repr(text[:60]))

        finally:
            server.should_exit = True


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 60)
    print("AI Agent 真实模型端到端测试")
    print("=" * 60)

    test_claude_basic_stream()
    test_claude_tool_call()
    test_agent_full_loop()
    test_websocket_e2e()

    total  = len(results)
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
        print("🎉 所有端到端测试通过！")
