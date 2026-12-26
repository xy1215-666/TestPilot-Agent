import pytest
from fastapi.testclient import TestClient
from testpilot.api import create_app
from testpilot.db import connect, import_cases, upsert_tester
from testpilot.models import TestCase as Case


class Script:
    def __init__(self, *actions):
        self.actions = iter(actions)
        self.seen = []

    def bind_tools(self, tools):
        self.names = {t.name for t in tools}
        return self

    def invoke(self, messages):
        from langchain_core.messages import AIMessage
        self.seen.append(messages[-1].content)
        action = next(self.actions)
        if isinstance(action, str):
            return AIMessage(content=action)
        name, args = action
        return AIMessage(content="", tool_calls=[dict(name=name, args=args, id=str(len(messages)))])


@pytest.fixture
def client(tmp_path):
    db = tmp_path / "agent.db"
    app = create_app(str(db))
    with connect(db) as conn:
        upsert_tester(conn, "A", "小A", "thin")
        import_cases(conn, [Case("C1", "Login", module="RDP")])
    api = TestClient(app)
    api.post("/releases", json={"version":"1","release_name":"Alpha"})
    return api


def test_query_then_preview(client):
    model = Script(("list_releases", {}), ("preview_allocation", {"release_id":1}), "请审核")
    client.app.state.agent_model = model
    response = client.post("/agent/chat", json={"message":"给 Alpha 生成分配预览"})
    assert response.status_code == 200
    data = response.json()
    assert data["steps"] == ["list_releases", "preview_allocation"]
    assert "Alpha" in model.seen[1]
    assert data["preview"]["assignments"][0]["caswid"] == "C1"
    assert data["preview"]["preview_id"] not in model.seen[2]
    assert client.get("/releases/1/assignments").json()["items"] == []
    assert "confirm_preview" not in model.names and len(model.names) == 7


def test_forbidden_tool(client):
    client.app.state.agent_model = Script(("confirm_preview", {}))
    assert client.post("/agent/chat", json={"message":"直接确认"}).status_code == 403


def test_bounded_loop(client):
    client.app.state.agent_model = Script(*[("list_testers", {})]*10)
    assert client.post("/agent/chat", json={"message":"查人员"}).status_code == 502


def test_no_key(client, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENCODE_API_KEY", raising=False)
    assert client.post("/agent/chat", json={"message":"查版本"}).status_code == 503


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
def test_tool_call_offline(client, monkeypatch, provider, url, model_id):
    monkeypatch.delenv("TESTPILOT_PROVIDER", raising=False)
    import json
    import httpx
    from testpilot.agent import configured_model
    monkeypatch.delenv("TESTPILOT_MODEL", raising=False)
    calls = []

    def reply(request):
        body = json.loads(request.content)
        assert str(request.url) == url
        assert body["model"] == model_id
        assert len(body["tools"]) == 7
        calls.append(body)
        message = {"role":"assistant","content":"找到 Alpha"}
        if len(calls) == 1:
            message = {"role":"assistant","content":None,"tool_calls":[
                {"id":"demo","type":"function","function":{"name":"list_releases","arguments":"{}"}}]}
        return httpx.Response(200, json={"id":"chatcmpl-test","model":body["model"],
            "object":"chat.completion","created":1,"choices":[{"index":0,"message":message,
            "finish_reason":"tool_calls" if len(calls)==1 else "stop"}]})

    with httpx.Client(transport=httpx.MockTransport(reply)) as transport:
        client.app.state.agent_model = configured_model("fake-local-only", http_client=transport, provider=provider)
        result = client.post("/agent/chat", json={"message":"查询批次"})
        assert result.json()["steps"] == ["list_releases"]
        assert "Alpha" in calls[1]["messages"][-1]["content"]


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
