"""第 3 章实验 3-2 的桂林本地模拟版（个人实验新增）。

官方版需要真实模型与高德 Key。本机无 Key 时用本地模拟模型代替「下一步调什么」
的决策，但以下环节全部走真实代码：
- ContextBuilder 组装每轮输入（系统规则 + 已确认约束 + 当前轮必选，旧轮次从近到远补入）；
- 长工具正文经 compact 归档、短预览进入输入，能用 read_archive 按标识回读原文；
- 模拟地图 MCP 按坐标返回示意路段（带 mock 标记，不冒充真实距离）；
- read_plan/save_plan 版本链与保存后回读。

与官方版的差别只在两处：① ROUNDS 换成桂林市区顺序（桂林站→象鼻山→东西巷）；
② 每轮「模型」换成 mock_model.make_context_model，它只读当前轮视图与已确认
约束消息，不读完整历史，与真实模型的可见范围保持一致。
"""
import argparse
import asyncio
import copy
from datetime import datetime
import json
from pathlib import Path
import shutil
import sys
import tomllib
import uuid

APP = Path(__file__).resolve().parents[1] / "travel_assistant"
sys.path.insert(0, str(APP))

from context import Archive, ContextBuilder, TaskState
from experience_report import write_report, error_kind
from harness import assemble
from loop import agent_loop
from mock_model import make_context_model

ROUNDS = [
    "我从桂林站出发，想按顺序去象鼻山景区、东西巷。请用地图查询准确地点和逐段步行路线，列出距离与估计时间。保存 itinerary.md 并回读。只用地图和文件工具，不读取 A.md、B.md，不查网页。",
    "同行者不适合久走，我确认总步行上限改为三公里，保留象鼻山，其他地点可以删减。读取已有行程，查证调整后的路线，注明哪些内部步行没有计入。保存并回读。",
    "现在我确认下午四点前要回到桂林站取行李。按现有路线，给出包括参观停留的时间安排。地图时间只是估计，要留余量。保存并回读，其余要求不变。",
]
FINAL = "把最终行程整理为出发、参观、返回三个部分，保留最新步行上限与返回时间。需要时读取现有文件或归档，不能重新编造距离。保存 itinerary.md 并回读，解释这次保留了哪些要求。"


def _seed_long_history(messages, state, builder, output):
    """在共同起点前补一段真实可归档的长历史。

    官方版靠多轮真实地图返回自然积累长度。模拟版的地图返回较短，
    直接对比两种预算时旧轮次可能都装得下、看不出压缩差异。
    这里用一次真实的长工具正文（拼装多段模拟地图原文）写入历史，
    再走真实 compact 路径归档，目的是让「较紧预算下旧正文变预览」
    这个现象在小规模上就能观察到，而不是靠把预算调到极端值硬凑。
    """
    long_text = "\n".join(
        f"桂林市区路段核查记录第 {i} 段：桂林站至象鼻山景区步行 1150 米约 940 秒；"
        f"象鼻山至东西巷步行 1250 米约 1020 秒；象鼻山至桂林博物馆 1850 米约 1480 秒。"
        f"以上为模拟地图示意值，不含参观、排队与景区内部步行，第 {i} 段记录用于测试归档与回读链路。"
        for i in range(12))
    messages.extend([
        {"role": "user", "content": "先查桂林市区几条步行路线的原始记录并保存，后续修改时再核对。"},
        {"role": "assistant", "content": None, "tool_calls": [{
            "id": "seed-read-1", "type": "function", "function": {
                "name": "maps_direction_walking",
                "arguments": json.dumps({"origin": "110.2900,25.2700", "destination": "110.2920,25.2730"}),
            }}]},
        {"role": "tool", "tool_call_id": "seed-read-1", "content": long_text},
        {"role": "assistant", "content": "路段原始记录已取得，后续按归档标识回查。"},
    ])


async def _run_round(config, output, messages, builder, model_fn):
    async with assemble(config, output, None) as (registry, system):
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
            return model_fn(view)

        try:
            return await asyncio.to_thread(
                agent_loop, messages, model, registry.execute, config["max_calls"],
            )
        finally:
            (output / "messages.json").write_text(
                json.dumps(messages, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget", type=int, default=6000, help="较紧组输入预算（参考分词口径）；设太小会直接停止提交")
    parser.add_argument("--wide-budget", type=int, default=20000)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not 2000 <= args.budget < args.wide_budget:
        parser.error("预算应满足 2000 <= budget < wide-budget")

    output = args.output or Path("runs") / ("mock-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6])
    output.mkdir(parents=True, exist_ok=False)
    prepared = output / "conversation"
    prepared.mkdir()
    config = tomllib.loads((APP / "config.toml").read_text("utf-8"))
    config.update(max_calls=20, max_tools=32)
    config["plugins"].update(maps=False, mock_maps=True, mcp=False, skill=False, discovery=False)

    state = TaskState()
    messages = []
    panels = []
    builder = ContextBuilder(state, Archive(prepared / "archive"), args.wide_budget + 4000, 4000)
    model_fn = make_context_model()

    _seed_long_history(messages, state, builder, prepared)

    for index, task in enumerate(ROUNDS):
        if index == 1:
            state.confirm("walk_km_per_day", 3, task)
        if index == 2:
            state.confirm("return_by", "当日 16:00 前返回桂林站取行李", task)
        config["task"] = task
        try:
            answer = asyncio.run(_run_round(config, prepared, messages, builder, model_fn))
        except Exception as exc:
            panels.append({"title": "对话未完成", "text": "本轮停止，不能作为完成样例。",
                           "details": {"error": error_kind(exc), "round": index + 1}})
            write_report(output, "桂林多轮行程与上下文（本地模拟版）", panels)
            raise SystemExit("准备对话停止，已保留实际交互。") from None
        plan = prepared / "itinerary.md"
        if not plan.exists():
            raise SystemExit("助手没有保存行程，本轮不能进入后续比较。")
        snapshot = plan.read_text("utf-8")
        (prepared / f"turn-{index + 1}.md").write_text(snapshot, encoding="utf-8")
        panels.append({"title": f"第 {index + 1} 轮", "text": snapshot,
                       "details": {"request": task, "answer": answer}})
        write_report(output, "桂林多轮行程与上下文（本地模拟版）", panels)

    for label, budget in [("较宽输入预算", args.wide_budget), ("较紧输入预算", args.budget)]:
        folder = output / str(budget)
        folder.mkdir()
        shutil.copy2(prepared / "itinerary.md", folder / "itinerary.md")
        shutil.copytree(prepared / "archive", folder / "archive", dirs_exist_ok=True)
        branch = ContextBuilder(copy.deepcopy(state), Archive(folder / "archive"), budget + 4000, 4000)
        config["task"] = FINAL
        history = copy.deepcopy(messages)
        error = None
        try:
            answer = asyncio.run(_run_round(config, folder, history, branch, make_context_model()))
        except Exception as exc:
            answer = "本组未完成。"
            error = error_kind(exc)
        requests = folder / "requests.jsonl"
        submitted = [json.loads(line) for line in requests.read_text("utf-8").splitlines()] if requests.exists() else []
        panels.append({"title": label, "text": (folder / "itinerary.md").read_text("utf-8"),
                       "note": ("运行停止，以下可能仍是修改前的行程：" + error) if error else "检查三公里、16:00 返回要求与实际路线依据。",
                       "details": {"answer": answer, "input_budget": budget, "state": state.values,
                                   "requests": submitted, "messages": history, "error": error}})
        write_report(output, "同一行程，两种输入预算（本地模拟版）", panels)

    (output / "comparison.json").write_text(json.dumps(panels, ensure_ascii=False, indent=2), encoding="utf-8")
    print("打开结果页：", output / "experience.html")
    print("检查真实提交的输入；若两组没有删减差异，可调小预算，不预设效果。")
    if any(p.get("details", {}).get("error") for p in panels):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
