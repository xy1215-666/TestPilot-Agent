import pytest


def test_default_openai_model(monkeypatch):
    from testpilot.agent import configured_model
    monkeypatch.setenv("OPENAI_API_KEY","fake-local-only")
    monkeypatch.delenv("TESTPILOT_MODEL", raising=False)
    monkeypatch.setenv("TESTPILOT_PROVIDER","openai")
    assert configured_model() is not None
    assert configured_model().model_name == "gpt-5.4-mini"


@pytest.mark.parametrize("provider,url,model_id", [
    ("openai", "https://api.openai.com/v1/chat/completions", "gpt-5.4-mini"),
    ("opencode", "https://opencode.ai/inference/go/openai/v1/chat/completions", "deepseek-v4.1-flash"),
    (None, "https://opencode.ai/inference/go/openai/v1/chat/completions", "deepseek-v4.1-flash"),
])
def test_provider_endpoint(monkeypatch, provider, url, model_id):
    from testpilot.agent import configured_model

    monkeypatch.delenv("TESTPILOT_PROVIDER", raising=False)
    monkeypatch.delenv("TESTPILOT_MODEL", raising=False)
    model = configured_model("fake-local-only", provider=provider)
    assert model.model_name == model_id
    assert model.openai_api_base == url.removesuffix("/chat/completions")


def test_opencode_isolated(monkeypatch):
    from testpilot.agent import configured_model
    monkeypatch.setenv("TESTPILOT_PROVIDER","opencode")
    monkeypatch.setenv("OPENAI_API_KEY","fake-local-only")
    monkeypatch.delenv("OPENCODE_API_KEY",raising=False)
    assert configured_model() is None
    monkeypatch.setenv("OPENCODE_API_KEY","fake-local-only")
    model = configured_model()
    assert model.openai_api_base == "https://opencode.ai/inference/go/openai/v1"
    assert model.use_responses_api is False
