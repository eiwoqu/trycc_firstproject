from .base import BaseModel, ModelConfig
from .claude_model import ClaudeModel
from .openai_model import OpenAICompatibleModel

PROVIDER_MAP = {
    "anthropic": ClaudeModel,
    "openai": OpenAICompatibleModel,
    "local": OpenAICompatibleModel,  # Ollama / LM Studio / any OpenAI-compatible
}

PRESET_MODELS = [
    {"provider": "anthropic", "model_id": "claude-opus-4-6",   "display_name": "Claude Opus 4.6"},
    {"provider": "anthropic", "model_id": "claude-sonnet-4-6", "display_name": "Claude Sonnet 4.6"},
    {"provider": "anthropic", "model_id": "claude-haiku-4-5",  "display_name": "Claude Haiku 4.5"},
    {"provider": "openai",    "model_id": "gpt-4o",            "display_name": "GPT-4o"},
    {"provider": "openai",    "model_id": "gpt-4o-mini",       "display_name": "GPT-4o Mini"},
    {"provider": "local",     "model_id": "llama3.2",          "display_name": "Llama 3.2 (Local)",
     "base_url": "http://localhost:11434/v1"},
    {"provider": "local",     "model_id": "qwen2.5",           "display_name": "Qwen 2.5 (Local)",
     "base_url": "http://localhost:11434/v1"},
]


class ModelRegistry:
    def create(self, config: ModelConfig) -> BaseModel:
        provider = config.provider
        cls = PROVIDER_MAP.get(provider)
        if not cls:
            raise ValueError(f"Unknown provider: {provider}")
        return cls(config)

    def list_presets(self) -> list[dict]:
        return PRESET_MODELS
