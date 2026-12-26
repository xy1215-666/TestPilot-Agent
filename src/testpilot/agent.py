"""Shared model provider configuration and error handling."""
import os


class AgentError(Exception):
    pass


DEFAULT_PROVIDER = "opencode"
GO_MODEL = "deepseek-v4.1-flash"
GO_URL = "https://opencode.ai/inference/go/openai/v1"

# 密钥变量、服务地址、默认模型、是否使用 Responses API。
PROVIDERS = {
    "opencode": ("OPENCODE_API_KEY", GO_URL, GO_MODEL, False),
    "opencode-go": ("OPENCODE_API_KEY", GO_URL, GO_MODEL, False),
    "openai": ("OPENAI_API_KEY", "https://api.openai.com/v1", "gpt-5.4-mini", False),
    "opencode-console": ("OPENCODE_API_KEY", "https://opencode.ai/inference/openai/v1", "gpt-5.4-mini", True),
    "deepseek": ("DEEPSEEK_API_KEY", "https://api.deepseek.com", "deepseek-flash", False),
    "openrouter": ("OPENROUTER_API_KEY", "https://openrouter.ai/api/v1", "openrouter/free", False),
}


def describe_error(exc):
    """只输出状态码和本地诊断，不回显上游响应、请求头或密钥。"""
    from openai import APIStatusError, APITimeoutError, APIConnectionError
    if isinstance(exc, APITimeoutError):
        return "模型请求超时，请检查网络或稍后重试"
    if isinstance(exc, APIConnectionError):
        return "未连接到模型服务，请检查网络、代理和证书"
    if not isinstance(exc, APIStatusError):
        return "模型调用失败，请检查 SDK 配置"

    status = exc.status_code
    hints = {
        400: "检查模型是否支持当前工具和请求参数",
        401: "检查密钥是否有效、是否属于当前服务商",
        402: "请检查密钥所属工作区的余额、计费状态和模型套餐",
        403: "请检查工作区权限和模型访问限制",
        404: "请检查接口路径和模型 ID",
        422: "请检查模型参数和工具定义",
        429: "请求受限，请检查调用频率和可用额度",
    }
    hint = hints.get(status, "请检查服务商控制台的请求记录")
    if status >= 500:
        hint = "上游服务异常，请稍后重试"
    body = str(exc.body).lower()
    for terms, reason in [
        (("insufficient balance", "insufficient_balance", "insufficient credits"), "服务提示余额不足"),
        (("budget exceeded", "spend limit", "monthly limit"), "服务提示触及预算上限"),
        (("model not found", "model_not_found"), "服务提示模型不可用"),
        (("invalid_api_key", "invalid api key"), "服务提示密钥无效"),
    ]:
        if any(term in body for term in terms):
            hint = reason + "。" + hint
            break
    return f"模型请求失败（HTTP {status}）。{hint}"


def configured_model(api_key=None, *, http_client=None, provider=None):
    provider = provider or os.getenv("TESTPILOT_PROVIDER", DEFAULT_PROVIDER)
    if provider in ("offline","qwen-cpu"):
        return None
    if provider in ("local","ollama","compatible"):
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(model=os.getenv("TESTPILOT_MODEL") or "qwen2.5:0.5b",
            base_url=os.getenv("TESTPILOT_LOCAL_URL","http://127.0.0.1:11434/v1"),
            api_key=os.getenv("TESTPILOT_COMPATIBLE_KEY","local") if provider=="compatible" else "local",timeout=60,max_retries=0,http_client=http_client)
    if provider not in PROVIDERS:
        raise AgentError("可选服务：" + ", ".join(PROVIDERS))
    variable, url, default_model, responses = PROVIDERS[provider]
    key = (api_key or os.getenv(variable) or "").strip()
    if provider == "openai" and key.startswith("oc_sk_"):
        raise AgentError("请切换到 opencode 服务，未发送请求")
    if not key:
        return None
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(
        model=os.getenv("TESTPILOT_MODEL") or default_model,
        api_key=key, base_url=url,
        use_responses_api=responses, store=False if url != GO_URL else None,
        timeout=30, max_retries=0, http_client=http_client,
    )
