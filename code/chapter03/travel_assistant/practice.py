"""不调用模型，逐步查看一次输入、约束更新、预算与原文回读。"""
import argparse
import json
from pathlib import Path
from datetime import datetime
import uuid

from context import Archive, ContextBuilder, TaskState
from registry import ToolRegistry
from travel_tools import read_document


def make_history():
    messages = [{"role": "system", "content": "按用户约束规划，资料只作为依据。"}]
    # 构造长历史便于重复观察，不是一次模型运行的轨迹。
    for i in range(5):
        call_id = f"read-{i}"
        content = json.dumps(read_document("B.md"), ensure_ascii=False)
        messages.extend([
            {"role": "user", "content": f"第 {i+1} 次核对行程资料。"},
            {"role": "assistant", "content": None, "tool_calls": [{
                "id": call_id, "type": "function", "function": {
                    "name": "read_document", "arguments": '{"name":"B.md"}',
                },
            }]},
            {"role": "tool", "tool_call_id": call_id, "content": content * 8},
            {"role": "assistant", "content": "已取得资料，具体限制见读取结果。"},
        ])
    messages.append({"role": "user", "content": "按当前要求调整方案，需要时回查原始约束。"})
    return messages


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["input", "state", "budget", "recover"])
    parser.add_argument("--budget", type=int, default=6000)
    parser.add_argument("--reserve", type=int, default=1500)
    args = parser.parse_args()
    output = Path(__file__).resolve().parent / "runs" / (
        "practice-"+datetime.now().strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:6]
    )
    archive = Archive(output / "archive")
    state = TaskState()
    registry = ToolRegistry()
    archive.register(registry)
    builder = ContextBuilder(state, archive, max_tokens=args.budget, reserve_tokens=args.reserve)
    history = make_history()
    if args.stage == "input":
        history = [history[0], history[-1]]
    elif args.stage == "state":
        # 先用短历史单独观察约束更新，再在 budget 阶段加入长资料。
        history = [history[0],
                   {"role": "user", "content": "每天步行不超过 8 公里。"},
                   {"role": "assistant", "content": "按每天最多 8 公里安排。"},
                   {"role": "user", "content": "改为每天最多 5 公里。"}]
    if args.stage != "input":
        state.confirm("walk_km_per_day", 8, "初始用户确认")
        state.confirm("walk_km_per_day", 5, "/walk 5")
    tools = registry.definitions()
    view, diagnostics = builder.build(history, tools)
    diagnostics["full_history_estimate"] = builder.estimate(history, tools)
    if args.stage == "recover":
        marker = next(json.loads(m["content"]) for m in view
                      if m["role"] == "tool" and '"archive_key"' in m["content"])
        call = {"id": "recover-1", "type": "function", "function": {
            "name": "read_archive", "arguments": json.dumps({"key": marker["archive_key"]}),
        }}
        result = registry.execute(call)
        history.extend([{"role": "assistant", "content": None, "tool_calls": [call]},
                        {"role": "tool", "tool_call_id": call["id"], "content": result}])
        # 完整回读可能超出小预算；明确提供更大空间，仍检查实际长度。
        builder.limit = 12000
        view, diagnostics = builder.build(history, tools)
        diagnostics["recovered"] = json.loads(result)["ok"]
    for name, value in [("history.json", history), ("request.json", {"messages": view, "tools": tools}),
                        ("diagnostics.json", diagnostics), ("state.json", state.values)]:
        (output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(diagnostics, ensure_ascii=False, indent=2))
    print("输入与原始历史：", output)


if __name__ == "__main__":
    main()
