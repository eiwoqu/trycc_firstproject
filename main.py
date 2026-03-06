import json
import os
from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel as PydanticModel

from config import load_config, save_config, AppConfig
from models.base import ModelConfig
from models.registry import ModelRegistry
from tools.registry import ToolRegistry
from agent.agent import Agent

app = FastAPI(title="AI Agent")

# Static files
static_dir = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

# Global instances
tool_registry = ToolRegistry()
model_registry = ModelRegistry()

# ── REST Endpoints ────────────────────────────────────────────────────────────

@app.get("/")
async def index():
    return FileResponse(str(static_dir / "index.html"))


@app.get("/api/config")
async def get_config():
    cfg = load_config()
    # Mask API keys (show only first 8 chars)
    masked_keys = {k: v[:8] + "..." if len(v) > 8 else "***" for k, v in cfg.api_keys.items()}
    return {
        "api_keys_masked": masked_keys,
        "default_provider": cfg.default_provider,
        "default_model_id": cfg.default_model_id,
        "system_prompt": cfg.system_prompt,
        "enabled_tools": cfg.enabled_tools,
        "custom_models": cfg.custom_models,
    }


class ConfigUpdate(PydanticModel):
    api_keys: dict[str, str] = {}
    default_provider: str = ""
    default_model_id: str = ""
    system_prompt: str = ""
    enabled_tools: list[str] = []
    custom_models: list[dict] = []


@app.post("/api/config")
async def update_config(update: ConfigUpdate):
    cfg = load_config()
    if update.api_keys:
        cfg.api_keys.update({k: v for k, v in update.api_keys.items() if v})
    if update.default_provider:
        cfg.default_provider = update.default_provider
    if update.default_model_id:
        cfg.default_model_id = update.default_model_id
    if update.system_prompt is not None:
        cfg.system_prompt = update.system_prompt
    if update.enabled_tools:
        cfg.enabled_tools = update.enabled_tools
    if update.custom_models is not None:
        cfg.custom_models = update.custom_models
    save_config(cfg)
    return {"status": "ok"}


@app.get("/api/models")
async def list_models():
    cfg = load_config()
    presets = model_registry.list_presets()
    custom = cfg.custom_models
    return {"presets": presets, "custom": custom}


@app.get("/api/tools")
async def list_tools():
    return {"tools": tool_registry.list_info()}


# ── WebSocket Chat ────────────────────────────────────────────────────────────

@app.websocket("/ws/chat")
async def websocket_chat(ws: WebSocket):
    await ws.accept()
    cfg = load_config()
    agent = Agent(tool_registry)

    try:
        while True:
            raw = await ws.receive_text()
            payload = json.loads(raw)

            messages = payload.get("messages", [])
            provider = payload.get("provider", cfg.default_provider)
            model_id = payload.get("model_id", cfg.default_model_id)
            api_key = payload.get("api_key", "") or cfg.api_keys.get(provider, "")
            base_url = payload.get("base_url", "")
            enabled_tools = payload.get("enabled_tools", cfg.enabled_tools)
            system_prompt = payload.get("system_prompt", cfg.system_prompt)

            # Find base_url for custom/local models
            if not base_url:
                for cm in cfg.custom_models:
                    if cm.get("model_id") == model_id:
                        base_url = cm.get("base_url", "")
                        break
                if not base_url and provider == "local":
                    for preset in model_registry.list_presets():
                        if preset["model_id"] == model_id:
                            base_url = preset.get("base_url", "")
                            break

            model_config = ModelConfig(
                provider=provider,
                model_id=model_id,
                api_key=api_key,
                base_url=base_url,
            )

            try:
                async for event in agent.run(
                    messages=messages,
                    model_config=model_config,
                    system_prompt=system_prompt,
                    enabled_tools=enabled_tools,
                ):
                    await ws.send_text(json.dumps(event))
            except Exception as e:
                await ws.send_text(json.dumps({"type": "error", "message": str(e)}))
                await ws.send_text(json.dumps({"type": "done"}))

    except WebSocketDisconnect:
        pass
    except Exception as e:
        try:
            await ws.send_text(json.dumps({"type": "error", "message": str(e)}))
        except Exception:
            pass


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
