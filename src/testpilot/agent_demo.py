"""直接运行或按模块启动。默认离线，--live 才会请求模型。"""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

# PyCharm 按文件运行时只将脚本目录加入搜索路径，补上包所在的 src。
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langchain_core.messages import AIMessage
from testpilot.agent import chat, configured_model, AgentError, describe_error, DEFAULT_PROVIDER, PROVIDERS
from testpilot.agent_tools import AgentTools
from testpilot.db import connect, initialize_database, import_cases, upsert_tester
from testpilot.models import TestCase
from testpilot.release_service import get_or_create_release


class DemoModel:
    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        import json
        if messages[-1].type == "human":
            name, args = "list_releases", {}
        elif len(messages) == 4:
            release = json.loads(messages[-1].content)[0]
            name, args = "preview_allocation", {"release_id":release["id"]}
        else:
            count = json.loads(messages[-1].content)["assigned_count"]
            return AIMessage(content=f"已生成 {count} 条分配预览，请带教审核。")
        print("模型模拟调用", name, args)
        return AIMessage(content="", tool_calls=[{"name":name, "args":args, "id":str(len(messages))}])


def main():
    import argparse
    from getpass import getpass
    from openai import OpenAIError
    import os
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", choices=list(PROVIDERS),
                        default=os.getenv("TESTPILOT_PROVIDER", DEFAULT_PROVIDER))
    parser.add_argument("--live", action="store_true", help="调用模型 API，可能产生费用")
    args = parser.parse_args()
    model = DemoModel()
    if args.live:
        if args.provider in ("opencode", "opencode-go"):
            print("OpenCode Go 订阅接口，仅使用临时模拟数据。请留意套餐额度和余额回退设置。")
        else:
            print(f"即将调用 {args.provider} API，仅使用临时模拟数据，可能产生费用。")
        try:
            model = configured_model(provider=args.provider)
            if model is None:
                key = getpass(f"{args.provider} API Key（输入隐藏，仅本次使用）: ")
                model = configured_model(key, provider=args.provider)
        except AgentError as exc:
            raise SystemExit(str(exc)) from None
        if model is None:
            raise SystemExit("未提供密钥，未调用 API")
        print("模型", model.model_name)
    with TemporaryDirectory() as folder:
        db = Path(folder) / "demo.db"
        initialize_database(db)
        from contextlib import closing
        with closing(connect(db)) as conn, conn:
            for person in "AB":
                upsert_tester(conn, person, person, "THIN-" + person)
            import_cases(conn, [TestCase("C1", "Login", module="RDP"),
                                TestCase("C2", "Playback", module="Audio")])
            rid = get_or_create_release(conn, "1", "Alpha")
        tools = AgentTools(db)
        try:
            response = chat(model, tools, "先查批次 ID，再给 Alpha 生成分配预览")
        except OpenAIError as exc:
            raise SystemExit(describe_error(exc)) from None
        except (AgentError, PermissionError) as exc:
            raise SystemExit(str(exc)) from None
        print("调用顺序", response["steps"])
        if not response["preview"] or "assignments" not in response["preview"]:
            print(response["answer"])
            raise SystemExit("本次没有生成分配预览")
        for item in response["preview"]["assignments"]:
            print(item["caswid"], "->", item["tester_name"], item["execution_device"])
        print(response["answer"], "正式分配数", len(tools.list_assignments(rid)))


if __name__ == "__main__":
    main()
