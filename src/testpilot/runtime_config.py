import os
from dataclasses import dataclass


@dataclass(frozen=True)
class ModelStatus:
    provider: str
    model: str
    configured: bool
    api_key_env: str


def model_status() -> ModelStatus:
    provider = os.getenv("TESTPILOT_PROVIDER", "offline")
    if provider == "qwen-cpu":
        from .local_inference import available

        return ModelStatus(provider, "Qwen2.5-0.5B-Instruct · CPU", available(), "")
    from .agent import PROVIDERS

    key_env, _, default, _ = PROVIDERS.get(
        provider,
        ("", "", "qwen2.5:0.5b" if provider in ("local","ollama","compatible") else "offline-reference", False),
    )
    return ModelStatus(
        provider,
        os.getenv("TESTPILOT_MODEL") or default,
        provider in ("local","ollama","compatible") or bool(key_env and os.getenv(key_env)),
        key_env,
    )
