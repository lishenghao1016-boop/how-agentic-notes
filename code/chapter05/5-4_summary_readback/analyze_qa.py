"""Report matched comparisons and actual shared-call costs, including failures."""
import argparse
from collections import Counter
from pathlib import Path
from qa import STAGES, available_ids, interpret, request_for_job, verify
from reading import coverage
from review import GROUPS
from summary import read, sha, write


def analyze(run):
    config, plan, data, summaries = verify(run)
    groups = {q["id"]: q["group"] for q in read(run / "source/review.json")["questions"]}
    rows, usage_rows = [], []
    for job in plan:
        folder = run / job["id"]
        row = job | {"group": groups[job["question_id"]]}
        if not folder.exists():
            rows.append(row | {"status": "pending"})
            continue
        result = read(folder / "result.json")
        row.update(result)
        q = next(q for q in data["questions"] if q["id"] == job["question_id"])
        row.update(question=q["question"], reference_answer=q["answer"])
        try:
            request, trace = request_for_job(run, job, data, summaries, config["model"])
        except ValueError as exc:
            request, trace = None, {"status": "input_error", "reason": str(exc)}
        if read(folder / "trace.json") != trace:
            raise ValueError("Stored readback trace differs from reconstruction")
        if (folder / "request.json").exists() and read(folder / "request.json") != request:
            raise ValueError("Stored request differs from reconstruction")
        wire = folder / "wire_request.json"
        row["http_attempted"] = (folder / "transport_result.json").exists()
        if wire.exists() and read(wire) != request:
            raise ValueError("Actual wire request differs from reconstruction")
        if (folder / "transport_result.json").exists():
            transport = read(folder / "transport_result.json")
            checked = interpret(transport, folder, request, job["stage"], q["answer"])
            for key, value in checked.items():
                if result.get(key) != value:
                    raise ValueError(f"Stored score differs from public response: {job['id']}")
        if job["stage"] == "readback" and request is not None:
            row["original_evidence_coverage"] = coverage(trace["selected_ids"], q["evidence"])
            row["readback_ids"] = trace["selected_ids"]
        if (folder / "response.json").exists():
            row["response_model"] = read(folder / "response.json").get("model")
        if result.get("score", {}).get("format_valid"):
            citations = set(result["score"]["parsed"]["evidence"])
            row["cited_original_sources_for_review"] = [r for r in data["histories"][q["conversation"]] if r["id"] in citations]
            row["source_supported"] = None
            row["review_note"] = ""
            row["available_source_ids"] = sorted(available_ids(request))
        if result.get("usage") is not None:
            usage_rows.append({"id": job["id"], **result["usage"]})
        rows.append(row)
    by_id = {r["id"]: r for r in rows}
    pairs = []
    cases = []
    for q in data["questions"]:
        for repeat in range(1, config["repeats"] + 1):
            prefix = f'{q["id"]}-r{repeat}-'
            conditions = [s for s in STAGES if s != "planner"]
            cases.append({"question_id": q["id"], "repeat": repeat, "group": groups[q["id"]],
                          "all_four_valid": all(by_id[prefix + s]["status"] == "completed" for s in conditions),
                          "results": {s: {"status": by_id[prefix + s]["status"],
                                           "score": by_id[prefix + s].get("score")} for s in conditions}})
            left, right = by_id[prefix + "self_check"], by_id[prefix + "readback"]
            if left["status"] != "completed" or right["status"] != "completed":
                continue
            left_request = read(run / left["id"] / "request.json")
            right_request = read(run / right["id"] / "request.json")
            pairs.append({"question_id": q["id"], "repeat": repeat, "group": groups[q["id"]],
                          "same_request": left_request == right_request,
                          "self_check_answer": left["score"]["parsed"],
                          "readback_answer": right["score"]["parsed"],
                          "lexical_f1_delta": right["score"]["lexical_f1"] - left["score"]["lexical_f1"],
                          "new_original_ids": right["readback_ids"],
                          "source_supported": None, "review_note": ""})
    totals = {key: sum(u[key] for u in usage_rows if isinstance(u.get(key), (int, float)))
              for key in ("prompt_tokens", "completion_tokens", "total_tokens")}
    deltas = [{"id": u["id"], "total_minus_parts": u["total_tokens"] - u["prompt_tokens"] - u["completion_tokens"]}
              for u in usage_rows if all(isinstance(u.get(k), (int, float)) for k in totals)
              and u["total_tokens"] != u["prompt_tokens"] + u["completion_tokens"]]
    return {"kind": "summary_readback_qa", "model": config["model"],
            "all_stages_attempted_or_blocked": all(r["status"] != "pending" for r in rows),
            "all_answers_valid": all(r["status"] == "completed" for r in rows),
            "planned_http_upper_bound": len(plan), "http_attempts": sum(r.get("http_attempted", False) for r in rows),
            "actual_returned_usage": totals, "usage_available_calls": len(usage_rows),
            "usage_difference_records": deltas, "summary_generation_cost_included": False,
            "cost_note": "Shared planner counted once in actual totals; each deployed branch requires planner plus final. Missing usage is unknown, not zero.",
            "conditions": {stage: dict(Counter(r["status"] for r in rows if r["stage"] == stage)) for stage in STAGES},
            "question_group_counts": {group: sum(g == group for g in groups.values()) for group in GROUPS},
            "four_condition_cases": cases,
            "paired_readback_self_check": pairs, "rows": rows,
            "evidence_sha256": {p.relative_to(run).as_posix(): sha(p) for p in sorted(run.rglob("*.json"))}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Preserve earlier analysis; choose a new output")
    report = analyze(args.run)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write(args.output, report)
    print({"conditions": report["conditions"], "matched_pairs": len(report["paired_readback_self_check"]),
           "http_attempts": report["http_attempts"]})
