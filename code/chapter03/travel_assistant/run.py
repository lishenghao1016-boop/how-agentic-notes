"""继续对话、更新明确约束，并查看每轮真正提交的上下文。

个人实验改动（同第 1、2 章）：官方入口新增 --mock 本地模拟模型开关，走同一套
ContextBuilder 组装后的 view 做决策；--mock-maps 接本地模拟地图 MCP；
搜索默认免 Key ddgs。真实模型模式与官方完全一致。
"""
import argparse
import asyncio
from datetime import datetime
import os
import json
import math
import re
from pathlib import Path
import tomllib
import uuid

from dotenv import load_dotenv

from harness import run_agent
from context import Archive, ContextBuilder, TaskState
from model_client import ChatCompletionsClient

ROOT = Path(__file__).resolve().parent


def user_update(text, state):
    command, _, value = text.partition(" ")
    fields = {"/walk": ("walk_km_per_day", "每日步行上限"),
              "/budget": ("budget_yuan", "总预算"),
              "/return": ("return_by", "第三天返回桂林市区取行李的截止时间")}
    if command not in fields:
        if text.startswith("/"):
            raise ValueError("可用命令：/walk 数值、/budget 数值、/return HH:MM、/quit")
        return text
    field, label = fields[command]
    if command == "/return":
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
            raise ValueError("时间请填写 HH:MM，例如 16:00")
        confirmed = "第三天 " + value + " 前返回桂林市区取行李"
    else:
        confirmed = float(value)
        if not math.isfinite(confirmed) or confirmed <= 0:
            raise ValueError("请填写大于 0 的数值")
    state.confirm(field, confirmed, text)
    return f"我确认将{label}改为 {value}，其余要求不变。请读取当前行程，修改后保存并回读。"


async def _run_mock_turn(config, output, search_client, messages, builder):
    """本地模拟模型的一轮：与真实 run_agent 共用 assemble 与 ContextBuilder。

    差别只在模型回调：真实路径走 ChatCompletionsClient，本路径把组装后的
    view 交给 mock_model 的写死脚本。脚本仍只读 view（当前轮 + 已确认约束
    消息），不读完整历史，保证「预算收紧时旧轮退出输入」这条链真实成立。
    """
    from harness import assemble
    from loop import agent_loop
    from mock_model import make_context_model, make_mock_model

    flags = {
        "skill": bool(config["plugins"]["skill"]),
        "discovery": bool(config["plugins"].get("discovery")),
        "maps": bool(config["plugins"].get("maps") or config["plugins"].get("mock_maps")),
        "task_kind": "travel",
    }
    # 首轮用第二章的旅行决策脚本；后续轮（已有历史）改用只看当前轮视图的
    # 上下文决策，这样 /walk 续改时会真的重写行程，而不是重复首轮答案。
    mock_model = make_context_model() if messages else make_mock_model(flags)
    async with assemble(config, output, search_client) as (registry, system):
        builder.archive.register(registry)
        if not messages:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": config["task"]})

        def model(current):
            tools = registry.definitions()
            view, diagnostics = builder.build(current, tools)
            with (output / "requests.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps({"messages": view, "tools": tools,
                                         "diagnostics": diagnostics}, ensure_ascii=False) + "\n")
            return mock_model(view)

        try:
            return await asyncio.to_thread(
                agent_loop, messages, model, registry.execute, config["max_calls"],
            )
        finally:
            (output / "messages.json").write_text(
                json.dumps(messages, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--maps", action="store_true", help="通过高德 MCP 查询地点和步行路线（需 AMAP_API_KEY）")
    parser.add_argument("--mock-maps", action="store_true", help="通过本地模拟地图 MCP 查路线（示意数据，免 Key）")
    parser.add_argument("--mock", action="store_true", help="本地模拟模型（免模型 Key，工具与组装真实执行）")
    parser.add_argument("--mcp", action="store_true", help="通过 MCP 读取旅行资料")
    parser.add_argument("--discovery", action="store_true", help="先提供工具目录，再按需加载定义")
    parser.add_argument("--skill", action="store_true", help="启用按需加载行程指南")
    parser.add_argument("--task", help="替换 config.toml 中的任务")
    parser.add_argument("--once", action="store_true", help="完成首轮后退出")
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
    config["task"] = args.task or config["task"]
    load_dotenv(ROOT / ".env", override=False)
    if args.mock:
        print("已启用本地模拟模型模式（--mock）：决策脚本只读组装后的 view，工具与组装器真实执行。")
    else:
        required = ("BOOK_BASE_URL", "BOOK_API_KEY", "BOOK_MODEL")
        missing = [key for key in required if not os.getenv(key)]
        if missing:
            raise SystemExit("请在本目录 .env 中配置：" + ", ".join(missing) + "；或加 --mock 用本地模拟模型免 Key 运行。")
    if config["plugins"]["mcp"] or args.maps or config["plugins"]["mock_maps"]:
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
    client = None
    if not args.mock:
        client = ChatCompletionsClient(os.environ["BOOK_API_KEY"], os.environ["BOOK_BASE_URL"])
    state = TaskState()
    if not args.task:
        for field, value in config.get("constraints", {}).items():
            state.confirm(field, value, "config.toml：默认任务已确认约束")
    (output / "state.json").write_text(json.dumps(state.values, ensure_ascii=False, indent=2), encoding="utf-8")
    archive = Archive(output / "archive")
    builder = ContextBuilder(state, archive, **config["context"])
    messages = []
    while True:
        try:
            if args.mock:
                answer = asyncio.run(_run_mock_turn(config, output, search_client, messages, builder))
            else:
                answer = asyncio.run(run_agent(client, os.environ["BOOK_MODEL"], config,
                                               output, search_client, messages, builder))
        except Exception as exc:
            raise SystemExit(f"运行停止（{type(exc).__name__}）。检查预算、配置和本次 messages.json。") from None
        (output / "answer.md").write_text(answer, encoding="utf-8")
        print(answer)
        print("\n行程：", output / "itinerary.md")
        if args.once:
            break
        print("继续提问，或明确更新：/walk 5、/budget 1200、/return 16:00；/quit 退出。")
        while True:
            try:
                text = input("你：").strip()
            except (EOFError, KeyboardInterrupt):
                return
            if text == "/quit":
                return
            if not text:
                continue
            try:
                config["task"] = user_update(text, state)
            except ValueError as exc:
                print(exc)
                continue
            (output / "state.json").write_text(json.dumps(state.values, ensure_ascii=False, indent=2), encoding="utf-8")
            break


if __name__ == "__main__":
    main()
