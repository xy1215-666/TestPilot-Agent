import httpx
from testpilot.jira_service import fetch_jira_cases


def test_jira_mapping(monkeypatch):
    monkeypatch.setenv("JIRA_BASE_URL", "https://jira.example")
    monkeypatch.setenv("JIRA_API_TOKEN", "token")
    class Response:
        def raise_for_status(self): pass
        def json(self):
            return {"issues": [{"key":"ELUX-1","fields":{"summary":"重连","description":"步骤","components":[{"name":"Citrix"}],"priority":{"name":"High"}}}]}
    monkeypatch.setattr(httpx, "get", lambda *args, **kwargs: Response())
    cases = fetch_jira_cases("project=ELUX")
    assert cases[0].caswid == "ELUX-1"
    assert cases[0].module == "Citrix"
