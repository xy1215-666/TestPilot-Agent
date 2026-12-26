from pathlib import Path
import json
import pytest
import httpx
from testpilot.agent import configured_model

SAMPLE = Path("data/citrix_reconnect.json")


def test_analysis_roundtrip():
    from testpilot.case_analysis import analyze
    example = json.loads(SAMPLE.read_text(encoding="utf8"))

    def reply(request):
        body = json.loads(request.content)
        assert body["model"] == "deepseek-v4.1-flash"
        assert body["response_format"]["type"] == "json_object"
        assert json.loads(body["messages"][-1]["content"]) == example["case"]
        message = {"role":"assistant", "content":json.dumps(example["example_output"])}
        return httpx.Response(200, json={"id":"chatcmpl-test","model":body["model"],
            "object":"chat.completion","created":1,"choices":[{"index":0,"message":message,"finish_reason":"stop"}]})

    with httpx.Client(transport=httpx.MockTransport(reply)) as transport:
        model = configured_model("fake-local-only", provider="opencode", http_client=transport)
        assert analyze(model, example["case"]).model_dump(mode="json") == example["example_output"]


@pytest.mark.parametrize("field,bad", [("quote","WiFi"), ("minimum","L9"), ("skill","A09")])
def test_invalid_requirements(field,bad):
    from testpilot.case_analysis import validate
    data = json.loads(SAMPLE.read_text(encoding="utf8"))
    data["example_output"]["requirements"][0][field] = bad
    with pytest.raises(ValueError):
        validate(data["case"], data["example_output"])


@pytest.mark.parametrize("problem", ["wrong_id", "duplicate", "missing_question"])
def test_inconsistent_profile(problem):
    from testpilot.case_analysis import validate
    data = json.loads(SAMPLE.read_text(encoding="utf8"))
    output = data["example_output"]
    if problem == "wrong_id":
        output["caswid"] = "OTHER"
    elif problem == "duplicate":
        output["requirements"].append(output["requirements"][0])
    else:
        output["requirements"][0]["minimum"] = "Unknown"
        output["questions"] = []
    with pytest.raises(ValueError):
        validate(data["case"], output)
