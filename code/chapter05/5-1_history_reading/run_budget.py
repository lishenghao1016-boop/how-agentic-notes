"""Freeze or run the predeclared 72-request input-budget comparison."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
from dotenv import load_dotenv
from budget import BUDGETS, POLICIES, jobs
from run import HERE, read, run_batch, sha, write

SOURCES = ("budget.py", "run_budget.py", "reading.py", "run.py", "prepare.py",
           "pyproject.toml", "uv.lock", "requirements.txt")


def freeze(output, data_path, plan, model, workers, endpoint=None):
    output.mkdir(parents=True, exist_ok=False)
    source = output / "source"
    source.mkdir()
    for name in SOURCES:
        shutil.copy2(HERE / name, source / name)
    shutil.copy2(data_path, source / "data.json")
    write(output / "plan.json", plan)
    write(output / "config.json", {"experiment": "budget_reading_v1", "runner_protocol": 2,
        "model": model, "temperature": 0, "max_tokens": 4096,
        "budgets": list(BUDGETS), "conditions": [f"{p}_{b}" for b in BUDGETS for p in POLICIES],
        "repeats": 2, "workers": workers, "timeout_seconds": 180, "http_retries": 0,
        "stop_after_consecutive_service_errors": 2,
        "token_estimator": "cl100k_base over JSON-serialized messages; not provider tokens",
        "selection_rule": "whole-message priority prefix; stop at first overflow; chronological presentation",
        "python": platform.python_version(),
        "packages": {p: importlib.metadata.version(p) for p in ("openai", "httpx", "tiktoken")},
        "endpoint_sha256": hashlib.sha256(endpoint.encode()).hexdigest() if endpoint else None,
        "plan_sha256": sha(output / "plan.json"),
        "source_sha256": {p.name: sha(p) for p in source.iterdir()}})
    write(output / "state.json", {"status": "prepared", "total": len(plan), "completed": 0,
        "attempted": 0, "pending_ids": [j["id"] for j in plan], "uncertain_ids": []})


def check_resume(output, values):
    config = read(output / "config.json")
    if config.get("experiment") != "budget_reading_v1":
        raise ValueError("Use the runner that created this experiment")
    for name, digest in config["source_sha256"].items():
        if sha(output / "source" / name) != digest or (name != "data.json" and sha(HERE / name) != digest):
            raise ValueError(f"Frozen/current source mismatch: {name}")
    if sha(output / "plan.json") != config["plan_sha256"]:
        raise ValueError("Frozen plan changed")
    if config["model"] != values["LLM_MODEL_ID"]:
        raise ValueError("Use the originally planned model")
    if config["python"] != platform.python_version():
        raise ValueError("Use the original Python version")
    if any(importlib.metadata.version(p) != v for p, v in config["packages"].items()):
        raise ValueError("Use the original locked dependencies")
    endpoint_hash = hashlib.sha256(values["LLM_BASE_URL"].encode()).hexdigest()
    if config["endpoint_sha256"] and config["endpoint_sha256"] != endpoint_hash:
        raise ValueError("Use the original endpoint")
    # An offline preparation may not know an endpoint yet. Record the first one
    # in a separate immutable file, preserving the prepared configuration.
    connection = output / "connection.json"
    if connection.exists():
        if read(connection)["endpoint_sha256"] != endpoint_hash:
            raise ValueError("Endpoint changed since first dispatch")
    else:
        with connection.open("x", encoding="utf8") as handle:
            json.dump({"endpoint_sha256": endpoint_hash}, handle)
    return config, read(output / "plan.json")


def main():
    load_dotenv(HERE / ".env", override=False)
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--run", action="store_true")
    action.add_argument("--prepare", action="store_true", help="Freeze inputs without calling a model")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--workers", choices=(1, 2), type=int, default=2)
    args = parser.parse_args()
    if args.resume and (not args.run or args.output):
        parser.error("Use --run --resume DIRECTORY without --output")
    values = {k: os.getenv(k) for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL_ID")}
    if args.run and not all(values.values()):
        parser.error("Configure LLM_API_KEY / LLM_BASE_URL / LLM_MODEL_ID")
    if args.prepare and not values["LLM_MODEL_ID"]:
        parser.error("Set LLM_MODEL_ID before freezing an experiment; no API key is needed")
    if args.resume:
        config, plan = check_resume(args.resume, values)
        output, workers = args.resume, config["workers"]
    else:
        plan = list(jobs(read(HERE / "data/dev.json"), values["LLM_MODEL_ID"] or "configure-model"))
        output = args.output or HERE / "runs" / ("budget_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
        workers = args.workers
        if args.prepare or args.run:
            freeze(output, HERE / "data/dev.json", plan, values["LLM_MODEL_ID"], workers, values["LLM_BASE_URL"])
    print(json.dumps({"jobs": len(plan), "max_http_requests_total": len(plan), "budgets": BUDGETS,
                      "repeats": 2, "mode": "run" if args.run else "prepare" if args.prepare else "plan"}), flush=True)
    if args.run:
        run_batch(plan, output, values, workers)
    if args.run or args.prepare:
        print(output, flush=True)


if __name__ == "__main__":
    main()
