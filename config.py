import json
import os
from pathlib import Path
from pydantic import BaseModel

CONFIG_FILE = Path(os.environ.get("AGENT_CONFIG", str(Path.home() / ".ai_agent_config.json")))


class AppConfig(BaseModel):
    api_keys: dict[str, str] = {}       # provider -> api_key
    default_provider: str = "anthropic"
    default_model_id: str = "claude-opus-4-6"
    system_prompt: str = ""
    enabled_tools: list[str] = ["web_search", "file_access"]
    custom_models: list[dict] = []


def load_config() -> AppConfig:
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text())
            return AppConfig(**data)
        except Exception:
            pass
    return AppConfig()


def save_config(config: AppConfig):
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(config.model_dump_json(indent=2))
