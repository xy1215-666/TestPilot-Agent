import os
import httpx
from .models import TestCase


def fetch_jira_cases(jql: str, limit: int = 100) -> list[TestCase]:
    base = os.getenv("JIRA_BASE_URL", "").rstrip("/")
    token = os.getenv("JIRA_API_TOKEN", "")
    if not base or not token:
        raise ValueError("未配置 JIRA_BASE_URL 或 JIRA_API_TOKEN")
    response = httpx.get(f"{base}/rest/api/2/search", params={"jql": jql, "maxResults": limit},
                        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}, timeout=30)
    response.raise_for_status()
    cases = []
    for issue in response.json().get("issues", []):
        fields = issue.get("fields", {})
        cases.append(TestCase(caswid=issue.get("key", ""), summary=fields.get("summary", ""),
            module=str(fields.get("components", [{}])[0].get("name", "")) if fields.get("components") else "",
            priority=str((fields.get("priority") or {}).get("name", "")),
            steps=str(fields.get("description", "") or "")))
    return cases
