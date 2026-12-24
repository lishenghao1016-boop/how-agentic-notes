"""Inspect one question repeat from a verified, stopped run; makes no API calls."""
import argparse
import json
from pathlib import Path
from analyze_qa import analyze
from summary import read


def describe(report, question_id, repeat):
    rows = [r for r in report["rows"]
            if r["question_id"] == question_id and r["repeat"] == repeat]
    if not rows:
        raise ValueError("Question/repeat is not in the frozen plan")
    question = next((r.get("question") for r in rows if r.get("question")), question_id)
    lines = [f"问题：{question}", f"题次：{question_id} / {repeat}",
             f"问答前分组：{rows[0]['group']}"]
    for row in rows:
        lines.append(f"\n{row['stage']}: {row['status']}")
        if "parsed_plan" in row:
            lines.append("草稿与查询：" + json.dumps(row["parsed_plan"], ensure_ascii=False))
        if "score" in row:
            lines.append("回答：" + json.dumps(row["score"].get("parsed"), ensure_ascii=False))
            lines.append(f"词项 F1（非语义正确率）：{row['score'].get('lexical_f1')}")
        usage = row.get("usage") or {}
        lines.append(f"本次返回总 token：{usage.get('total_tokens', '未知')}")
        if row.get("original_evidence_coverage"):
            coverage = row["original_evidence_coverage"]
            lines.append(f"标注来源覆盖：{len(coverage['covered_ids'])}/{len(coverage['annotated_evidence_ids'])}")
            lines.append("实际装入的原文：" + ", ".join(row["readback_ids"]))
    known = [r["usage"]["total_tokens"] for r in rows
             if isinstance((r.get("usage") or {}).get("total_tokens"), (int, float))]
    unknown = sum(r.get("http_attempted", False)
                  and not isinstance((r.get("usage") or {}).get("total_tokens"), (int, float))
                  for r in rows)
    lines += [f"\n本题次已返回总 token：{sum(known)}；{unknown} 次请求用量未知。",
              "共享草稿只计一次；未执行不计作已调用，失败不计作答案零分。",
              "引用编号与覆盖率不能证明结论正确，请继续核对来源中的对象、时间和限定条件。"]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("question_id")
    parser.add_argument("--repeat", type=int, choices=(1, 2), default=1)
    parser.add_argument("--show-records", action="store_true",
                        help="Show original records actually sent to the readback model")
    args = parser.parse_args()
    state = read(args.run / "state.json")
    if state["status"] == "running" or (args.run / ".running").exists():
        parser.error("Wait for this batch to stop before inspecting a consistent snapshot")
    report = analyze(args.run)
    print(describe(report, args.question_id, args.repeat))
    folder = args.run / f"{args.question_id}-r{args.repeat}-readback"
    if (folder / "trace.json").exists():
        print("\n查询命中与首次预算排除：")
        trace = read(folder / "trace.json")
        print(json.dumps({k: trace.get(k) for k in ("searches", "first_excluded")},
                         ensure_ascii=False, indent=2))
    if args.show_records and (folder / "request.json").exists():
        payload = json.loads(read(folder / "request.json")["messages"][1]["content"])
        print("\n以下是回读请求实际携带的原文，不是另加的评价侧资料：")
        print(json.dumps(payload["original_records"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
