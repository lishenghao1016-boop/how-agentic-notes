"""Reconstruct every selected input and report coverage separately from answers."""
import argparse
import json
import math
import importlib.util
from pathlib import Path
from statistics import mean
from reading import CONDITIONS, score_answer
from run import HERE, jobs, read, sha, write


def analyze(run, *, allow_partial=False):
    config = read(run / "config.json")
    for name, digest in config["source_sha256"].items():
        assert sha(run / "source" / name) == digest, name
    spec = importlib.util.spec_from_file_location("frozen_reading", run / "source/reading.py")
    frozen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(frozen)
    data = read(run / "source/data.json")
    if config.get("experiment") == "budget_reading_v1":
        budget_spec = importlib.util.spec_from_file_location("frozen_budget", run / "source/budget.py")
        frozen_budget = importlib.util.module_from_spec(budget_spec)
        budget_spec.loader.exec_module(frozen_budget)
        plan = list(frozen_budget.jobs(data, config["model"], reading=frozen))
        conditions = tuple(config["conditions"])
        budgets = config["budgets"]
        assert budgets == list(frozen_budget.BUDGETS)
        assert conditions == tuple(f"{p}_{b}" for b in frozen_budget.BUDGETS for p in frozen_budget.POLICIES)
    else:
        plan = list(jobs(data, config["model"], reading=frozen, stream=config.get("stream", False)))
        conditions = CONDITIONS
        budgets = [None]
    if config.get("runner_protocol") in (2, 3, 4):
        assert sha(run / "plan.json") == config["plan_sha256"], "Frozen plan changed"
        assert read(run / "plan.json") == plan, "Plan does not match frozen data and selector"
    rows = []
    for job in plan:
        folder = run / job["id"]
        if not (folder / "result.json").exists():
            assert allow_partial, f"Missing result: {job['id']}; use --allow-partial for an incomplete run"
            rows.append({k: v for k, v in job.items() if k != "request"} |
                        {"status": "uncertain_attempt" if folder.exists() else "pending"})
            continue
        saved_job = read(folder / "job.json")
        # Floating-point addition over query terms can differ at the last bit
        # across Python hash seeds. Selection, order and the wire body must
        # still match exactly; tolerate only tiny differences in BM25 scores.
        assert {k: v for k, v in saved_job.items() if k != "ranking"} == {k: v for k, v in job.items() if k != "ranking"}
        assert len(saved_job["ranking"]) == len(job["ranking"])
        for actual, reconstructed in zip(saved_job["ranking"], job["ranking"]):
            assert actual["id"] == reconstructed["id"]
            if reconstructed["score"] is None:
                assert actual["score"] is None
            else:
                assert math.isclose(actual["score"], reconstructed["score"], rel_tol=0, abs_tol=1e-12)
        job["ranking"] = saved_job["ranking"]
        result = read(folder / "result.json")
        if (folder / "wire_request.json").exists():
            assert read(folder / "wire_request.json") == job["request"], job["id"]
        else:
            assert result["status"] in ("input_estimate_exceeds_cap", "api_error")
        if result["status"] == "completed":
            assert result["assessment"] == frozen.score_answer(result["answer"], job["selected_ids"], job["reference"])
        if (folder / "response.json").exists():
            response = read(folder / "response.json")
            assert response["usage"] == result["usage"]
            if result["status"] == "completed":
                assert response["choices"][0]["content"] == result["answer"]
        rows.append({k: v for k, v in job.items() if k != "request"} | result)
    state = read(run / "state.json")
    if not allow_partial:
        assert state["status"] == "completed" and state["attempted"] == len(plan)
    else:
        assert state["status"] != "running", "Wait for the runner to stop before analyzing"
        attempted = sum(r["status"] not in ("pending", "uncertain_attempt") for r in rows)
        assert state["attempted"] == attempted
        if "pending_ids" in state:
            assert state["pending_ids"] == [r["id"] for r in rows if r["status"] == "pending"]
            assert state["uncertain_ids"] == [r["id"] for r in rows if r["status"] == "uncertain_attempt"]
    summaries = {}
    matched = []
    def match_key(row):
        pair = (row["question_id"], row["repeat"])
        return pair + (row["budget"],) if "budget" in row else pair
    for q in data["questions"]:
        for repeat in (1, 2):
            for ceiling in budgets:
                group = [r for r in rows if r["question_id"] == q["id"] and r["repeat"] == repeat and r.get("budget") == ceiling]
                required = 2 if ceiling is not None else 3
                if len(group) == required and all(r["status"] == "completed" and r["assessment"]["format_valid"] for r in group):
                    matched.append(match_key(group[0]))
    for condition in conditions:
        group = [r for r in rows if r["condition"] == condition]
        unique = [r for r in group if r["repeat"] == 1]
        completed = [r for r in group if r["status"] == "completed"]
        parsed = [r for r in completed if r["assessment"]["format_valid"]]
        usage_rows = [r for r in group if r.get("usage")]
        matched_rows = [r for r in parsed if match_key(r) in matched]
        summaries[condition] = {"unique_questions": len(unique), "requests": len(group),
            "recorded_results": sum(r["status"] not in ("pending", "uncertain_attempt") for r in group),
            "pending": sum(r["status"] == "pending" for r in group),
            "uncertain_attempts": sum(r["status"] == "uncertain_attempt" for r in group),
            "complete_evidence_questions": sum(r["coverage"]["complete"] for r in unique),
            "mean_evidence_recall": mean(r["coverage"]["recall"] for r in unique),
            "completed": len(completed), "parsed": len(parsed),
            "abstentions": sum(r["assessment"]["abstained"] for r in parsed),
            "unavailable_citation_responses": sum(bool(r["assessment"]["unavailable_citations"]) for r in parsed),
            "mean_lexical_f1": mean(r["assessment"]["lexical_f1"] for r in parsed) if parsed else None,
            "matched_lexical_f1": mean(r["assessment"]["lexical_f1"] for r in matched_rows) if matched_rows else None,
            "mean_estimated_input_tokens": mean(r["input_token_estimate"] for r in group),
            "mean_returned_input_tokens": mean(r["usage"]["prompt_tokens"] for r in usage_rows if r["usage"].get("prompt_tokens") is not None) if any(r["usage"].get("prompt_tokens") is not None for r in usage_rows) else None,
            "usage": {key: sum(r["usage"].get(key, 0) for r in usage_rows)
                      for key in ("prompt_tokens", "completion_tokens", "total_tokens")}}
    return {"config": config, "run_state": state, "matched_question_repeats": matched,
            "data_source": {k: v for k, v in data.items() if k != "histories"},
            "summaries": summaries, "results": rows, "analysis_sha256": sha(Path(__file__)),
            "evidence_sha256": {p.relative_to(run).as_posix(): sha(p) for p in sorted(run.rglob("*.json"))}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--allow-partial", action="store_true", help="Report pending jobs separately from failures")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Preserve earlier analysis; choose a new output")
    result = analyze(args.run, allow_partial=args.allow_partial)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write(args.output, result)
    print(json.dumps(result["summaries"], ensure_ascii=False, indent=2))
