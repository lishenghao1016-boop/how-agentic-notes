"""先完成真实多轮行程，再在两种输入预算下继续同一个修改任务。"""
import argparse
import asyncio
import copy
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import sys
import tomllib
import uuid

APP = Path(__file__).resolve().parents[1] / "travel_assistant"
sys.path.insert(0, str(APP))
from dotenv import load_dotenv
from harness import run_agent
from model_client import ChatCompletionsClient
from context import Archive, ContextBuilder, TaskState
from experience_report import write_report, error_kind

ROUNDS = [
    "我从杭州龙翔桥地铁站出发，想按顺序去断桥残雪、平湖秋月，最后回龙翔桥。请用地图查询准确地点和逐段步行路线，列出距离与估计时间。保存 itinerary.md 并回读。只用地图和文件工具，不读取 A.md、B.md，不查网页。",
    "同行者不适合久走，我确认总步行上限改为三公里，保留断桥，其他地点可以删减。读取已有行程，查证调整后的路线，注明哪些内部步行没有计入。保存并回读。",
    "现在我确认下午四点前要回到龙翔桥。按现有路线，给出包括参观停留的时间安排。地图时间只是估计，要留余量。保存并回读，其余要求不变。",
]
FINAL = "把最终行程整理为出发、参观、返回三个部分，保留最新步行上限与返回时间。需要时读取现有文件或归档，不能重新编造距离。保存 itinerary.md 并回读，解释这次保留了哪些要求。"

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget", type=int, default=12000, help="较紧组输入预算，使用统一参考分词口径")
    parser.add_argument("--wide-budget", type=int, default=28000)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not 1000 <= args.budget < args.wide_budget:
        parser.error("预算应满足 1000 <= budget < wide-budget")
    load_dotenv(APP / ".env", override=False)
    required = ["AMAP_API_KEY", "BOOK_BASE_URL", "BOOK_MODEL", "BOOK_API_KEY"]
    if any(not os.getenv(k) for k in required):
        raise SystemExit("请配置 travel_assistant/.env；地图 Key 申请见该目录的地图服务配置.md。")
    output = args.output or Path("runs") / (datetime.now().strftime("%Y%m%d-%H%M%S") + '-' + uuid.uuid4().hex[:6])
    output.mkdir(parents=True, exist_ok=False)
    prepared = output / "conversation"; prepared.mkdir()
    config = tomllib.loads((APP / "config.toml").read_text("utf-8"))
    config.update(max_calls=20, max_tools=32)
    config["plugins"].update(maps=True, mcp=False, skill=True, discovery=False)
    state = TaskState(); messages = []; panels = []
    builder = ContextBuilder(state, Archive(prepared / "archive"), args.wide_budget+4000, 4000)
    client = ChatCompletionsClient(os.environ["BOOK_API_KEY"], os.environ["BOOK_BASE_URL"])
    for index, task in enumerate(ROUNDS):
        if index == 1: state.confirm("walk_km_per_day", 3, task)
        if index == 2: state.confirm("return_by", "当日 16:00 前返回龙翔桥", task)
        config["task"] = task
        try: answer = asyncio.run(run_agent(client, os.environ["BOOK_MODEL"], config, prepared, None, messages, builder))
        except Exception as exc:
            panels.append({"title": "对话未完成", "text": "本轮停止，不能作为完成样例。", "details": {"error": error_kind(exc), "round": index+1}})
            write_report(output, "多轮行程与上下文", panels)
            raise SystemExit("准备对话停止，已保留实际交互。") from None
        plan = prepared / "itinerary.md"
        if not plan.exists(): raise SystemExit("助手没有保存行程，本轮不能进入后续比较。")
        snapshot = plan.read_text("utf-8")
        (prepared / f"turn-{index+1}.md").write_text(snapshot, encoding="utf-8")
        panels.append({"title": f"第 {index+1} 轮", "text": snapshot, "details": {"request": task, "answer": answer}})
        write_report(output, "多轮行程与上下文", panels)
    for label, budget in [("较宽输入预算", args.wide_budget), ("较紧输入预算", args.budget)]:
        folder = output / str(budget); folder.mkdir()
        shutil.copy2(prepared / "itinerary.md", folder / "itinerary.md")
        shutil.copytree(prepared / "archive", folder / "archive", dirs_exist_ok=True)
        branch = ContextBuilder(copy.deepcopy(state), Archive(folder / "archive"), budget+4000, 4000)
        config["task"] = FINAL; history = copy.deepcopy(messages); error = None
        try: answer = asyncio.run(run_agent(client, os.environ["BOOK_MODEL"], config, folder, None, history, branch))
        except Exception as exc: answer = "本组未完成。"; error = error_kind(exc)
        requests = folder / "requests.jsonl"
        submitted = [json.loads(line) for line in requests.read_text("utf-8").splitlines()] if requests.exists() else []
        panels.append({"title": label, "text": (folder / "itinerary.md").read_text("utf-8"),
                       "note": ("运行停止，以下可能仍是修改前的行程："+error) if error else "检查三公里、16:00 返回要求与实际路线依据。",
                       "details": {"answer": answer, "input_budget": budget, "state": state.values,
                                   "requests": submitted, "messages": history, "error": error}})
        write_report(output, "同一行程，两种输入预算", panels)
    (output / "comparison.json").write_text(json.dumps(panels, ensure_ascii=False, indent=2), encoding="utf-8")
    print("打开结果页：", output / "experience.html")
    print("检查真实提交的输入；若两组没有删减差异，可调小预算，不预设效果。")
    if any(p.get("details", {}).get("error") for p in panels): raise SystemExit(1)

if __name__ == "__main__": main()
