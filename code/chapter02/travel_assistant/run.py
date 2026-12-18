"""同一入口运行基础、MCP、Skill 或组合版旅行助手。

个人实验改动：第 2 章在官方入口上加 --mock / --mock-maps 两个开关（与第 1 章做法一致）；
搜索默认走免 Key 的 ddgs（TAVILY_API_KEY 留空时启用）。真实模型模式与官方完全一致。
"""
import argparse
import asyncio
from datetime import datetime
import os
from pathlib import Path
import tomllib
import uuid

from dotenv import load_dotenv

from harness import run_agent
from model_client import ChatCompletionsClient

ROOT = Path(__file__).resolve().parent

ROUTE_TASK = (
    "查询桂林站、象鼻山景区、东西巷的准确地点，按这个顺序查询两段步行路线。"
    "列出各段起终点、距离、预计时间和总距离，标明数据来源。保存 itinerary.md 并回读。"
    "本次步行上限为三公里；保留桂林站出发和象鼻山，若超限可以删去最后一站，重新核对并保留改前改后对照。"
    "只使用地图与文件工具，不查网页，不需要读取 A.md、B.md。"
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--maps", action="store_true", help="通过高德 MCP 查询地点和步行路线（需 AMAP_API_KEY）")
    parser.add_argument("--mock-maps", action="store_true", help="通过本地模拟地图 MCP 查路线（示意数据，免 Key）")
    parser.add_argument("--mcp", action="store_true", help="通过 MCP 读取旅行资料")
    parser.add_argument("--discovery", action="store_true", help="先提供工具目录，再按需加载定义")
    parser.add_argument("--skill", action="store_true", help="启用按需加载行程指南")
    parser.add_argument("--mock", action="store_true", help="本地模拟模型（免模型 Key，工具仍真实执行，先读本地资料再搜索/保存）")
    parser.add_argument("--route-task", action="store_true", help="改走路线任务（需配合 --mock-maps/--maps；真实模式等同官方 route 任务）")
    parser.add_argument("--task", help="替换 config.toml 中的任务")
    parser.add_argument("--config", type=Path, default=ROOT / "config.toml")
    args = parser.parse_args()
    config = tomllib.loads(args.config.read_text(encoding="utf-8"))
    for key in ("max_calls", "max_tools", "max_searches"):
        if type(config[key]) is not int or config[key] < 1:
            raise SystemExit(f"{key} 必须为正整数")
    config["plugins"]["mcp"] = config["plugins"]["mcp"] or args.mcp
    config["plugins"]["skill"] = config["plugins"]["skill"] or args.skill
    config["plugins"]["discovery"] = config["plugins"].get("discovery", False) or args.discovery
    config["plugins"]["maps"] = args.maps
    config["plugins"]["mock_maps"] = args.mock_maps and not args.maps
    if args.route_task:
        config["task"] = ROUTE_TASK
    config["task"] = args.task or config["task"]
    load_dotenv(ROOT / ".env", override=False)
    if args.mock:
        # 模拟模式：不要求模型三项配置；搜索与文件读写仍真实执行。
        print("已启用本地模拟模型模式（--mock）：模型决定步改为写死脚本，工具与消息回填均为真实执行。")
    else:
        required = ("BOOK_BASE_URL", "BOOK_API_KEY", "BOOK_MODEL")
        missing = [key for key in required if not os.getenv(key)]
        if missing:
            raise SystemExit("请在本目录 .env 中配置：" + ", ".join(missing)
                             + "；或加 --mock 用本地模拟模型免 Key 运行。")
    if config["plugins"]["mcp"] or args.maps or config["plugins"].get("mock_maps"):
        from importlib.util import find_spec
        if find_spec("mcp") is None:
            raise SystemExit("请先执行 uv sync --locked --extra mcp")
    search_client = None
    if os.getenv("TAVILY_API_KEY"):
        from tavily import TavilyClient
        search_client = TavilyClient(api_key=os.environ["TAVILY_API_KEY"])
    else:
        print("未配置 Tavily 搜索密钥：改用免 Key 的 ddgs 搜索（见 travel_tools.py）。")
    output = ROOT / config["output_dir"] / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6])
    output.mkdir(parents=True, exist_ok=False)
    print("本次输出：", output)
    if args.mock:
        from mock_model import make_mock_model
        flags = {
            "skill": bool(config["plugins"]["skill"]),
            "discovery": bool(config["plugins"].get("discovery")),
            "maps": bool(args.maps or config["plugins"].get("mock_maps")),
            "task_kind": "route" if args.route_task else "travel",
        }
        mock_model = make_mock_model(flags)

        async def run_mock():
            # 复用同一套 assemble/run_agent 组装链，只把云端模型调用换成脚本直接返回消息的形状。
            from harness import assemble
            from loop import agent_loop
            import json as _json

            messages = []
            async with assemble(config, output, search_client) as (registry, system):
                messages.extend([
                    {"role": "system", "content": system},
                    {"role": "user", "content": config["task"]},
                ])

                def model(current):
                    # 与真实路径一致：每轮把实际 tools 与 messages 落盘，便于对照按需发现组少给了哪些定义。
                    tools = registry.definitions()
                    with (output / "requests.jsonl").open("a", encoding="utf-8") as stream:
                        stream.write(_json.dumps({"messages": current, "tools": tools}, ensure_ascii=False) + "\n")
                    return mock_model(current)

                try:
                    return await asyncio.to_thread(
                        agent_loop, messages, model, registry.execute, config["max_calls"],
                    )
                finally:
                    (output / "messages.json").write_text(
                        _json.dumps(messages, ensure_ascii=False, indent=2), encoding="utf-8",
                    )

        try:
            answer = asyncio.run(run_mock())
        except Exception as exc:
            raise SystemExit(f"运行停止（{type(exc).__name__}）。检查本次 messages.json。") from None
    else:
        client = ChatCompletionsClient(os.environ["BOOK_API_KEY"], os.environ["BOOK_BASE_URL"])
        try:
            answer = asyncio.run(run_agent(client, os.environ["BOOK_MODEL"], config, output, search_client))
        except Exception as exc:
            # 不打印服务原始报文，避免回显请求数据。
            raise SystemExit(f"运行停止（{type(exc).__name__}）。检查配置和本次 messages.json。") from None
    (output / "answer.md").write_text(answer, encoding="utf-8")
    print(answer)
    print("\n请打开 itinerary.md，核对实际保存的行程。")


if __name__ == "__main__":
    main()
