"""Run four conditions with one shared planner; preserve failed attempts."""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
from dotenv import load_dotenv
from protocol import (INPUT_CAP, answer_request, diagnostic_sources, input_tokens,
                      paired_requests, parse_plan, plan_request, readback)
from reading import score_answer
from review import material, validate_review
from summary import read, sha, write
from transport import call

HERE = Path(__file__).resolve().parent
STAGES = ("summary_only", "planner", "self_check", "readback", "annotated_originals")
SOURCES = ("qa.py", "analyze_qa.py", "review.py", "protocol.py", "transport.py",
           "reading.py", "summary.py", "inspect_summary.py")
STOP_STATUSES = ("transport_error", "http_error", "invalid_response_shape")


def jobs(data, repeats=2):
    result = []
    for repeat in range(1, repeats + 1):
        for index, q in enumerate(data["questions"]):
            branches = ("self_check", "readback") if (index + repeat) % 2 else ("readback", "self_check")
            for stage in ("summary_only", "planner", *branches, "annotated_originals"):
                result.append({"id": f'{q["id"]}-r{repeat}-{stage}', "question_id": q["id"],
                               "repeat": repeat, "stage": stage})
    return result


def prepare(summary_run, review_path, output):
    review = read(review_path)
    validate_review(summary_run, review)
    _, data, summaries = material(summary_run)
    model = read(summary_run / "config.json")["model"]
    output.mkdir(parents=True, exist_ok=False)
    source = output / "source"
    source.mkdir()
    for name in (*SOURCES, "pyproject.toml", "uv.lock", "requirements.txt"):
        shutil.copy2(HERE / name, source / name)
    for name, value in (("data.json", data), ("summaries.json", summaries), ("review.json", review)):
        write(source / name, value)
    write(output / "plan.json", jobs(data))
    write(output / "config.json", {"model": model, "repeats": 2,
        "python": platform.python_version(), "packages": {p: importlib.metadata.version(p)
            for p in ("httpx", "openai", "tiktoken", "python-dotenv")},
        "source_sha256": {p.name: sha(p) for p in source.iterdir()},
        "plan_sha256": sha(output / "plan.json"), "input_estimate_cap": INPUT_CAP,
        "http_retries": 0, "summary_generation_calls_included": False})
    write(output / "state.json", {"status": "prepared", "artifacts": {}})


def verify(run):
    config = read(run / "config.json")
    for name, digest in config["source_sha256"].items():
        if sha(run / "source" / name) != digest:
            raise ValueError(f"Frozen input changed: {name}")
        if name in SOURCES and sha(HERE / name) != digest:
            raise ValueError("Code changed; use the frozen source/qa.py or source/analyze_qa.py entry")
    plan = read(run / "plan.json")
    data = read(run / "source/data.json")
    if sha(run / "plan.json") != config["plan_sha256"] or plan != jobs(data, config["repeats"]):
        raise ValueError("Frozen plan changed")
    state = read(run / "state.json")
    for relative, digest in state["artifacts"].items():
        if sha(run / relative) != digest:
            raise ValueError(f"Recorded attempt changed: {relative}")
    for job in plan:
        folder = run / job["id"]
        if folder.exists() and f'{job["id"]}/result.json' not in state["artifacts"]:
            raise ValueError(f'Uncertain attempt: {job["id"]}; inspect before continuing')
    return config, plan, data, read(run / "source/summaries.json")


def request_for_job(run, job, data, summaries, model):
    q = next(q for q in data["questions"] if q["id"] == job["question_id"])
    summary = summaries[q["conversation"]]
    history = data["histories"][q["conversation"]]
    if job["stage"] == "planner":
        return plan_request(q["question"], summary, model), {}
    if job["stage"] == "summary_only":
        return answer_request(q["question"], summary, model), {}
    if job["stage"] == "annotated_originals":
        records = diagnostic_sources(history, q["evidence"])
        return answer_request(q["question"], summary, model, records=records), {"selected_ids": [r["id"] for r in records]}
    parent = run / f'{q["id"]}-r{job["repeat"]}-planner' / "result.json"
    if not parent.exists() or read(parent)["status"] != "completed":
        return None, {"status": "blocked_by_planner"}
    plan = read(parent)["parsed_plan"]
    records, trace = readback(history, q["question"], summary, plan, model)
    return paired_requests(q["question"], summary, plan, records, model)[job["stage"]], trace


def available_ids(request):
    payload = json.loads(request["messages"][1]["content"])
    return {eid for fact in payload["summary"]["facts"] for eid in fact["evidence"]} | {
        row["id"] for row in payload.get("original_records", [])}


def interpret(result, folder, request, stage, reference):
    if result["status"] != "completed":
        return result
    text = read(folder / "response.json")["choices"][0]["content"]
    if stage == "planner":
        try:
            return result | {"parsed_plan": parse_plan(text, available_ids(request))}
        except ValueError as exc:
            return result | {"status": "invalid_plan", "validation_error": str(exc)}
    score = score_answer(text, available_ids(request), reference)
    valid = score["format_valid"] and not score.get("unavailable_citations")
    return result | {"status": "completed" if valid else "invalid_answer", "score": score}


def execute(run, values, *, caller=call, max_calls=None):
    config, plan, data, summaries = verify(run)
    state = read(run / "state.json")
    endpoint = hashlib.sha256(values["LLM_BASE_URL"].rstrip("/").encode()).hexdigest()
    if state.get("endpoint_sha256", endpoint) != endpoint or values["LLM_MODEL_ID"] != config["model"]:
        raise ValueError("Keep the original endpoint and model for this batch")
    state["endpoint_sha256"] = endpoint
    dispatched = 0
    lock = run / ".running"
    with lock.open("x"):
        pass
    try:
        state["status"] = "running"
        write(run / "state.json", state)
        for job in plan:
            folder = run / job["id"]
            if folder.exists():
                continue
            if max_calls is not None and dispatched >= max_calls:
                break
            try:
                request, trace = request_for_job(run, job, data, summaries, config["model"])
            except ValueError as exc:
                request, trace = None, {"status": "input_error", "reason": str(exc)}
            if request is None:
                folder.mkdir()
                result = trace
            elif input_tokens(request) > INPUT_CAP:
                folder.mkdir()
                write(folder / "request.json", request)
                result = {"status": "over_input_budget", "estimated_input_tokens": input_tokens(request)}
            else:
                dispatched += 1
                result = caller(request, values, folder)
                q = next(q for q in data["questions"] if q["id"] == job["question_id"])
                result = interpret(result, folder, request, job["stage"], q["answer"])
                result["estimated_input_tokens"] = input_tokens(request)
            write(folder / "trace.json", trace)
            write(folder / "result.json", result)
            state["artifacts"].update({p.relative_to(run).as_posix(): sha(p) for p in folder.glob("*.json")})
            write(run / "state.json", state)
            print(f'{job["id"]}: {result["status"]}', flush=True)
            if result["status"] in STOP_STATUSES:
                break
    finally:
        state["status"] = "attempts_finished" if all((run / j["id"] / "result.json").exists() for j in plan) else "stopped"
        write(run / "state.json", state)
        lock.unlink()
    return dispatched


if __name__ == "__main__":
    load_dotenv(HERE / ".env", override=False)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("summary_run", type=Path)
    prep.add_argument("--review", type=Path, required=True)
    prep.add_argument("--output", type=Path, required=True)
    run = sub.add_parser("execute")
    run.add_argument("run", type=Path)
    run.add_argument("--run", dest="live", action="store_true")
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.summary_run, args.review, args.output)
        print(args.output)
    else:
        config, plan, _, _ = verify(args.run)
        pending = sum(not (args.run / job["id"]).exists() for job in plan)
        print(f"Pending stages: {pending}; maximum new HTTP requests: {pending}")
        if args.live:
            values = {k: os.getenv(k) for k in ("LLM_MODEL_ID", "LLM_BASE_URL", "LLM_API_KEY")}
            if not all(values.values()):
                parser.error("Configure LLM_MODEL_ID / LLM_BASE_URL / LLM_API_KEY")
            if platform.python_version() != config["python"] or any(
                    importlib.metadata.version(p) != v for p, v in config["packages"].items()):
                parser.error("Use the frozen Python and locked package versions")
            execute(args.run, values)
