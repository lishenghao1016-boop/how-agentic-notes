"""在同一旅行助手中查询真实路线，比较技能或工具加载方式。

个人实验改动：真实模式（高德 --maps + 真实模型）与官方一致；新增 --mock 本地模拟模式
（模拟模型 + 本地模拟地图 MCP 服务，示意数据），无需任何 Key 即可跑通同一条链路。
真实模式的任务仍是杭州龙翔桥路线；模拟模式把地点换成已收录的桂林三点（见 map_mock_server）。
"""
import argparse
import asyncio
from datetime import datetime
import json
import os
from pathlib import Path
import tomllib
import uuid
from dotenv import load_dotenv
from harness import assemble, run_agent
from model_client import ChatCompletionsClient
from experience_report import write_report, error_kind

ROOT = Path(__file__).resolve().parent
TASK = ("查询杭州龙翔桥地铁站、断桥残雪、平湖秋月的准确地点，按这个顺序查询两段步行路线。"
        "列出各段起终点、距离、预计时间和总距离，标明数据来源。保存 itinerary.md 并回读。"
        "只使用地图与文件工具，不查网页，不需要读取 A.md、B.md。")
CHECK_TASK = TASK + " 本次步行上限为三公里；保留龙翔桥出发和断桥，若超限可以删去最后一站，重新核对并保留改前改后对照。"
MOCK_TASK = ("查询桂林站、象鼻山景区、东西巷的准确地点，按这个顺序查询两段步行路线。"
             "列出各段起终点、距离、预计时间和总距离，标明数据来源。保存 itinerary.md 并回读。"
             "本次步行上限为三公里；保留桂林站出发和象鼻山，若超限可以删去最后一站，重新核对并保留改前改后对照。"
             "只使用地图与文件工具，不查网页，不需要读取 A.md、B.md。")

async def check():
    config = tomllib.loads((ROOT / "config.toml").read_text("utf-8"))
    config["plugins"].update(maps=True, mcp=False, skill=False, discovery=False, mock_maps=False)
    async with assemble(config, ROOT) as (registry, _):
        print("已连接地图服务，发现工具：", ', '.join(n for n in registry.tools if n.startswith("maps_")))
        # 实际查一个公共地点；连接成功不等于业务查询成功。
        call = {"function": {"name": "maps_text_search", "arguments": json.dumps({"keywords": "龙翔桥", "city": "杭州"})}}
        result = json.loads(await asyncio.to_thread(registry.execute, call))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if not result.get("ok"): raise RuntimeError("地点查询未成功")

async def mock_check():
    """只连本地模拟地图服务查一个地点，不调用模型（--mock --check）。"""
    config = tomllib.loads((ROOT / "config.toml").read_text("utf-8"))
    config["plugins"].update(maps=False, mcp=False, skill=False, discovery=False, mock_maps=True)
    async with assemble(config, ROOT) as (registry, _):
        print("已连接模拟地图服务，发现工具：", ', '.join(n for n in registry.tools if n.startswith("maps_")))
        call = {"function": {"name": "maps_text_search", "arguments": json.dumps({"keywords": "象鼻山", "city": "桂林"})}}
        result = json.loads(await asyncio.to_thread(registry.execute, call))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if not result.get("ok"): raise RuntimeError("模拟地点查询未成功")

async def run_mock_variant(config, folder, skill, discovery):
    from loop import agent_loop
    from mock_model import make_mock_model

    flags = {"skill": skill, "discovery": discovery, "maps": True, "task_kind": "route"}
    mock_model = make_mock_model(flags)
    messages = []
    async with assemble(config, folder, None) as (registry, system):
        messages.extend([
            {"role": "system", "content": system},
            {"role": "user", "content": config["task"]},
        ])

        def model(current):
            tools = registry.definitions()
            with (folder / "requests.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps({"messages": current, "tools": tools}, ensure_ascii=False) + "\n")
            return mock_model(current)

        try:
            return await asyncio.to_thread(
                agent_loop, messages, model, registry.execute, config["max_calls"],
            )
        finally:
            (folder / "messages.json").write_text(
                json.dumps(messages, ensure_ascii=False, indent=2), encoding="utf-8",
            )

def main(mode="route"):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="只连接地图并查一个地点，不调用模型")
    parser.add_argument("--mock", action="store_true", help="本地模拟模式：模拟模型 + 模拟地图 MCP（示意数据，免 Key）")
    parser.add_argument("--task", default=None)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    load_dotenv(ROOT / ".env", override=False)
    task = args.task or (MOCK_TASK if args.mock else (TASK if mode == "route" else CHECK_TASK))
    if args.check:
        if args.mock:
            try: asyncio.run(mock_check())
            except Exception as exc: raise SystemExit(f"模拟地图连接或查询失败（{type(exc).__name__}）。") from None
            return
        if not os.getenv("AMAP_API_KEY"):
            raise SystemExit("请配置 AMAP_API_KEY，见 travel_assistant/地图服务配置.md；或加 --mock 用本地模拟地图。")
        try: asyncio.run(check())
        except Exception: raise SystemExit("地图连接或查询失败，请按地图服务配置.md 检查 Key、权限和网络。") from None
        return
    if args.mock:
        print("已启用本地模拟模式（--mock）：模拟模型 + 本地模拟地图 MCP，数值为示意数据。")
    else:
        if not os.getenv("AMAP_API_KEY"):
            raise SystemExit("请配置 AMAP_API_KEY，见 travel_assistant/地图服务配置.md；或加 --mock 用本地模拟地图免 Key 运行。")
        if any(not os.getenv(k) for k in ["BOOK_BASE_URL", "BOOK_MODEL", "BOOK_API_KEY"]):
            raise SystemExit("请在 travel_assistant/.env 配置模型连接。")
    output = args.output or ROOT / "runs" / (datetime.now().strftime("%Y%m%d-%H%M%S") + '-' + uuid.uuid4().hex[:6])
    output.mkdir(parents=True, exist_ok=False)
    client = None
    if not args.mock:
        client = ChatCompletionsClient(os.environ["BOOK_API_KEY"], os.environ["BOOK_BASE_URL"])
    variants = [("地图查询", False, False)] if mode == "route" else (
        [("未加载技能", False, False), ("按需加载技能", True, False)] if mode == "skill" else
        [("全部工具定义", True, False), ("按需发现工具", True, True)])
    panels = []
    for label, skill, discovery in variants:
        folder = output / str(len(panels)+1); folder.mkdir()
        config = tomllib.loads((ROOT / "config.toml").read_text("utf-8"))
        config.update(task=task, max_calls=20, max_tools=32)
        if args.mock:
            config["plugins"].update(maps=False, mock_maps=True, mcp=False, skill=skill, discovery=discovery)
        else:
            config["plugins"].update(maps=True, mock_maps=False, mcp=False, skill=skill, discovery=discovery)
        error = None
        try:
            if args.mock:
                answer = asyncio.run(run_mock_variant(config, folder, skill, discovery))
            else:
                answer = asyncio.run(run_agent(client, os.environ["BOOK_MODEL"], config, folder, None))
        except Exception as exc:
            answer = "本组未完成，不能作为成功结果。"; error = error_kind(exc)
        (folder / "answer.md").write_text(answer, encoding="utf-8")
        history_file = folder / "messages.json"
        history = json.loads(history_file.read_text(encoding="utf-8")) if history_file.exists() else []
        plan = folder / "itinerary.md"
        panels.append({"title": label, "text": plan.read_text(encoding="utf-8") if plan.exists() else answer,
                       "note": "本组停止：" + error if error else "请核对实际路线、距离及约束；完成回复不等于核验通过。",
                       "details": {"answer": answer, "history": history, "usage": [json.loads(line) for line in (folder / "usage.jsonl").read_text(encoding="utf-8").splitlines()] if (folder / "usage.jsonl").exists() else [], "error": error}})
        write_report(output, "旅行路线与行程检查", panels)
    print("打开结果页：", output / "experience.html")
    if any(p["details"]["error"] for p in panels): raise SystemExit(1)
