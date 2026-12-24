"""One separately recorded recovery pass for transport failures in a finished QA run."""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
from dotenv import load_dotenv
import qa
from protocol import INPUT_CAP, input_tokens, paired_requests, readback
from summary import read, sha, write
from transport import call

HERE = Path(__file__).resolve().parent
SOURCES = (*qa.SOURCES, "recover_qa.py")


def manifest(folder):
    return {p.relative_to(folder).as_posix(): sha(p) for p in sorted(folder.rglob("*.json"))}


def eligible(parent, plan):
    results = {j["id"]: read(parent / j["id"] / "result.json") for j in plan}
    retry = {key for key, value in results.items()
             if value["status"] in ("transport_error", "http_error") and value.get("retryable_transport", False)}
    return [j for j in plan if j["id"] in retry or (
        results[j["id"]]["status"] == "blocked_by_planner" and
        f'{j["question_id"]}-r{j["repeat"]}-planner' in retry)]


def prepare(parent, output):
    if output.resolve().is_relative_to(parent.resolve()):
        raise ValueError("Store recovery beside the original run, not inside it")
    config, plan, _, _ = qa.verify(parent)
    if read(parent / "state.json")["status"] != "attempts_finished" or (parent / ".running").exists():
        raise ValueError("Finish the original plan before preparing recovery")
    selected = eligible(parent, plan)
    if not selected:
        raise ValueError("No retryable service failures or blocked branches")
    output.mkdir(parents=True, exist_ok=False)
    source = output / "source"
    source.mkdir()
    for name in (*SOURCES, "pyproject.toml", "uv.lock", "requirements.txt"):
        shutil.copy2(HERE / name, source / name)
    write(output / "plan.json", selected)
    write(output / "config.json", {"parent": os.path.relpath(parent.resolve(), output.resolve()),
        "parent_sha256": manifest(parent), "plan_sha256": sha(output / "plan.json"),
        "source_sha256": {p.name: sha(p) for p in source.iterdir()},
        "model": config["model"], "python": config["python"], "packages": config["packages"],
        "endpoint_sha256": read(parent / "state.json")["endpoint_sha256"],
        "max_new_http_requests": len(selected), "quality_retries": 0, "attempts_per_stage": 1})
    write(output / "state.json", {"status": "prepared", "artifacts": {}})


def verify(run):
    config = read(run / "config.json")
    parent = (run / config["parent"]).resolve()
    if manifest(parent) != config["parent_sha256"]:
        raise ValueError("Original evidence changed")
    _, original_plan, data, summaries = qa.verify(parent)
    plan = read(run / "plan.json")
    if sha(run / "plan.json") != config["plan_sha256"] or plan != eligible(parent, original_plan):
        raise ValueError("Recovery eligibility or plan changed")
    for name, digest in config["source_sha256"].items():
        if sha(run / "source" / name) != digest or (name in SOURCES and sha(HERE / name) != digest):
            raise ValueError("Use the frozen recovery code")
    state = read(run / "state.json")
    for relative, digest in state["artifacts"].items():
        if sha(run / relative) != digest:
            raise ValueError("Recovery evidence changed")
    for job in plan:
        if (run / job["id"]).exists() and f'{job["id"]}/result.json' not in state["artifacts"]:
            raise ValueError("Uncertain recovery attempt; inspect before continuing")
    return config, parent, original_plan, plan, data, summaries


def request_for(run, parent, job, data, summaries, model):
    original = parent / job["id"]
    if (original / "request.json").exists():
        return read(original / "request.json"), read(original / "trace.json")
    q = next(q for q in data["questions"] if q["id"] == job["question_id"])
    planner_id = f'{q["id"]}-r{job["repeat"]}-planner'
    planner_path = run / planner_id / "result.json"
    if not planner_path.exists() or read(planner_path)["status"] != "completed":
        return None, {"status": "blocked_by_planner"}
    plan = read(planner_path)["parsed_plan"]
    records, trace = readback(data["histories"][q["conversation"]], q["question"],
                              summaries[q["conversation"]], plan, model)
    return paired_requests(q["question"], summaries[q["conversation"]], plan, records, model)[job["stage"]], trace


def execute(run, values, *, caller=call):
    config, parent, _, plan, data, summaries = verify(run)
    if (values["LLM_MODEL_ID"] != config["model"] or
        hashlib.sha256(values["LLM_BASE_URL"].rstrip("/").encode()).hexdigest() != config["endpoint_sha256"]):
        raise ValueError("Keep the original model and endpoint")
    if platform.python_version() != config["python"] or any(
            importlib.metadata.version(p) != v for p, v in config["packages"].items()):
        raise ValueError("Use the original Python and locked packages")
    state = read(run / "state.json")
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
            request, trace = request_for(run, parent, job, data, summaries, config["model"])
            if request is None:
                folder.mkdir()
                result = trace
            elif input_tokens(request) > INPUT_CAP:
                raise ValueError("Recovered request exceeds the original input cap")
            else:
                result = caller(request, values, folder)
                q = next(q for q in data["questions"] if q["id"] == job["question_id"])
                result = qa.interpret(result, folder, request, job["stage"], q["answer"])
                result["estimated_input_tokens"] = input_tokens(request)
            write(folder / "trace.json", trace)
            write(folder / "result.json", result)
            state["artifacts"].update({p.relative_to(run).as_posix(): sha(p) for p in folder.glob("*.json")})
            write(run / "state.json", state)
            print(f'{job["id"]}: {result["status"]}', flush=True)
            if result["status"] in qa.STOP_STATUSES:
                break
    finally:
        state["status"] = "attempts_finished" if all((run / j["id"] / "result.json").exists() for j in plan) else "stopped"
        write(run / "state.json", state)
        lock.unlink()


def report(run):
    config, parent, original_plan, plan, data, summaries = verify(run)
    if read(run / "state.json")["status"] == "running" or (run / ".running").exists():
        raise ValueError("Wait for recovery to stop")
    rows, new_usage = [], []
    recovery_ids = {j["id"] for j in plan}
    for job in original_plan:
        original = read(parent / job["id"] / "result.json")
        folder = run / job["id"]
        result = original
        source = "original"
        if folder.exists():
            request, trace = request_for(run, parent, job, data, summaries, config["model"])
            result = read(folder / "result.json")
            if read(folder / "trace.json") != trace:
                raise ValueError("Recovery trace changed")
            for name in ("request.json", "wire_request.json"):
                if (folder / name).exists() and read(folder / name) != request:
                    raise ValueError("Recovery request differs from the frozen request")
            if (folder / "transport_result.json").exists():
                q = next(q for q in data["questions"] if q["id"] == job["question_id"])
                checked = qa.interpret(read(folder / "transport_result.json"), folder, request, job["stage"], q["answer"])
                if any(result.get(k) != v for k, v in checked.items()):
                    raise ValueError("Recovery score differs from public response")
                new_usage.append(result.get("usage"))
            source = "recovery"
        rows.append(job | {"source": source, "original_status": original["status"],
                          "recovery_pending": job["id"] in recovery_ids and not folder.exists(), "result": result})
    def totals(values):
        return {k: sum(u[k] for u in values if isinstance((u or {}).get(k), (int, float)))
                for k in ("prompt_tokens", "completion_tokens", "total_tokens")}
    original_usage = [read(parent / j["id"] / "result.json").get("usage") for j in original_plan]
    return {"kind": "separately_recorded_qa_recovery", "parent": config["parent"],
        "original_attempts": sum((parent / j["id"] / "transport_result.json").exists() for j in original_plan),
        "new_http_attempts": len(new_usage), "new_usage_available_calls": sum(u is not None for u in new_usage),
        "original_returned_usage": totals(original_usage), "new_returned_usage": totals(new_usage),
        "usage_note": "Original calls are not billed again here. Missing usage is unknown. Shared planners count once per actual attempt.",
        "pending": sum(r["recovery_pending"] for r in rows), "rows": rows,
        "evidence_sha256": manifest(run)}


def main():
    load_dotenv(HERE / ".env", override=False)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("parent", type=Path)
    prep.add_argument("--output", type=Path, required=True)
    live = sub.add_parser("execute")
    live.add_argument("run", type=Path)
    live.add_argument("--run", dest="live", action="store_true")
    analysis = sub.add_parser("analyze")
    analysis.add_argument("run", type=Path)
    analysis.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.parent, args.output)
        print(args.output)
    elif args.command == "analyze":
        result = report(args.run)
        with args.output.open("x", encoding="utf8") as handle:
            json.dump(result, handle, ensure_ascii=False, indent=2)
        print({k: result[k] for k in ("new_http_attempts", "pending", "new_returned_usage")})
    else:
        _, _, _, plan, _, _ = verify(args.run)
        print({"pending": sum(not (args.run / j["id"]).exists() for j in plan)})
        if args.live:
            values = {k: os.getenv(k) for k in ("LLM_MODEL_ID", "LLM_BASE_URL", "LLM_API_KEY")}
            if not all(values.values()):
                parser.error("Configure model, endpoint and API key")
            execute(args.run, values)


if __name__ == "__main__":
    main()
