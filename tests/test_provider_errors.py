import httpx
import pytest
from openai import APIStatusError
from testpilot.agent import configured_model


def test_opencode_diagnostics(monkeypatch):
    from testpilot import agent
    monkeypatch.delenv("TESTPILOT_MODEL", raising=False)

    def payment(request):
        assert str(request.url) == "https://opencode.ai/inference/openai/v1/responses"
        return httpx.Response(402, json={"error":{"code":"insufficient_balance",
            "message":"Insufficient balance, private-text"}})

    with httpx.Client(transport=httpx.MockTransport(payment)) as transport:
        model = configured_model("fake-key", provider="opencode-console", http_client=transport)
        with pytest.raises(APIStatusError) as error:
            model.invoke("test")
    assert hasattr(agent, "describe_error")
    text = agent.describe_error(error.value)
    assert "HTTP 402" in text and "余额" in text
    assert "private-text" not in text and "fake-key" not in text
