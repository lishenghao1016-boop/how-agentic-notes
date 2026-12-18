"""故意丢掉一次保存后的反馈，再通过相同工具回读实际状态。"""
import argparse
import json
from pathlib import Path
import sys
import tempfile

APP = Path(__file__).resolve().parents[1] / "travel_assistant"
sys.path.insert(0, str(APP))
from experience_report import write_report
from registry import ToolRegistry
from plan_tools import register_plan_tools


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("result.json"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        registry = ToolRegistry()
        register_plan_tools(registry, Path(directory))
        description, schema, save = registry.tools["save_plan"]

        def lose_first_reply(**arguments):
            # 保存真实发生；异常只模拟反馈在返回途中丢失，不模拟网络服务。
            result = save(**arguments)
            registry.tools["save_plan"] = (description, schema, save)
            raise TimeoutError("实验注入：保存结果没有返回")

        registry.tools["save_plan"] = (description, schema, lose_first_reply)

        def invoke(tool_name, **arguments):
            return json.loads(registry.execute({"function": {"name": tool_name, "arguments": json.dumps(arguments)}}))

        arguments = {"name": "itinerary.md", "text": "第二天 16:00 前返程。", "expected_version": "missing"}
        unknown = invoke("save_plan", **arguments)
        assert not unknown["ok"]
        retried = invoke("save_plan", **arguments)
        assert retried["error"] == "version_conflict"
        observed = invoke("read_plan", name="itinerary.md")
        assert observed["exists"] and observed["text"] == arguments["text"]
        report = {"first_feedback": unknown, "blind_retry": retried, "readback": observed,
                  "desired_state_reached": observed["text"] == arguments["text"], "events": registry.events}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write_report(args.output.parent, '保存没有反馈，文件是否已经改变？', [{"title": "第一次收到的反馈", "text": unknown["error"], "note": "工具已经实际保存文件，这里故意丢掉返回结果。", "details": {"blind_retry": retried}}, {"title": "回读得到的实际文件", "text": observed["text"], "details": report}])
    (args.output.parent / "itinerary.md").write_text(observed["text"], encoding="utf-8")
    print("打开结果页：", args.output.parent / "experience.html")
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("第一次反馈失败，但文件已经保存。原参数重试发生版本冲突，回读确认目标状态已经达到。")
    print("结果：", args.output.resolve())


if __name__ == "__main__":
    main()
