"""Continue a frozen summary attempt in a new directory; preserve its parent."""
import argparse
from datetime import datetime, timezone
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
from dotenv import load_dotenv
from inspect_summary import load_frozen, resolve_attempt
from summary import HERE, read, sha, write
from transport import call


def recovery_plan(parent, retry_transport=False):
    config = read(parent / "config.json")
    for name, digest in config["source_sha256"].items():
        if sha(parent / "source" / name) != digest:
            raise ValueError(f"Frozen source changed: {name}")
    frozen = load_frozen("recovery_summary", parent / "source/summary.py")
    frozen.render = load_frozen("recovery_reading", parent / "source/reading.py").render
    data = read(parent / "source/data.json")
    pending, retry = [], []
    for cid, history in data["histories"].items():
        attempt_run, folder = resolve_attempt(parent, cid)
        job = {"conversation": cid, "request": frozen.request_for(history, config["model"])}
        if folder is None:
            pending.append(job | {"reason": "never_started"})
            continue
        if read(folder / "request.json") != job["request"]:
            raise ValueError(f"Parent request changed: {cid}")
        result = read(folder / "result.json")
        eligible = result.get("retryable_transport") or (result["status"] == "api_error" and
            result.get("error_type") in ("APITimeoutError", "APIConnectionError", "RateLimitError", "InternalServerError"))
        if retry_transport and eligible:
            retry.append(job | {"reason": "explicit_transport_retry", "previous_attempt_run": attempt_run.name,
                                "previous_result_sha256": sha(folder / "result.json")})
    return config, data, frozen, pending + retry


def main():
    load_dotenv(HERE / ".env", override=False)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent", type=Path)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--retry-transport-errors", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    config, data, frozen, plan = recovery_plan(args.parent, args.retry_transport_errors)
    print(json.dumps({"jobs": [{"conversation": j["conversation"], "reason": j["reason"]} for j in plan],
                      "max_http_requests": len(plan)}, ensure_ascii=False), flush=True)
    if not args.run or not plan:
        return
    values = {k: os.getenv(k) for k in ("LLM_MODEL_ID", "LLM_API_KEY", "LLM_BASE_URL")}
    if not all(values.values()) or values["LLM_MODEL_ID"] != config["model"]:
        parser.error("Configure credentials and the original model ID")
    if platform.python_version() != config["python"] or any(importlib.metadata.version(p) != v for p, v in config["packages"].items()):
        parser.error("Use the original Python and locked package versions")
    output = args.output or HERE / "runs" / ("recovery_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    output.mkdir(parents=True, exist_ok=False)
    shutil.copytree(args.parent / "source", output / "source")
    recovery_source = output / "recovery_source"
    recovery_source.mkdir()
    for name in ("resume_summary.py", "transport.py", "inspect_summary.py"):
        shutil.copy2(HERE / name, recovery_source / name)
    # Original summary instructions and validator stay frozen. Only scheduling
    # and transport recording change; both versions remain available.
    write(output / "config.json", config | {"parent_run": args.parent.name,
        "parent_config_sha256": sha(args.parent / "config.json"), "recovery": True,
        "http_retries": 0, "connect_timeout_seconds": 20, "read_timeout_seconds": 180,
        "recovery_source_sha256": {p.name: sha(p) for p in recovery_source.iterdir()}})
    write(output / "plan.json", plan)
    results = {}
    write(output / "state.json", {"status": "running", "requires_source_review": True})
    try:
        for job in plan:
            cid = job["conversation"]
            folder = output / cid
            result = call(job["request"], values, folder)
            if result["status"] == "completed":
                text = read(folder / "response.json")["choices"][0]["content"]
                result = result | frozen.validate(text, data["histories"][cid])
            write(folder / "result.json", result)
            results[cid] = result["status"]
            print(json.dumps({"conversation": cid, "status": result["status"]}), flush=True)
            if result["status"] in ("transport_error", "http_error", "invalid_response_shape"):
                break
    finally:
        write(output / "state.json", {"status": "attempts_finished" if len(results) == len(plan) else "stopped",
            "attempted": list(results), "pending": [j["conversation"] for j in plan if not (output / j["conversation"]).exists()],
            "requires_source_review": True})
    print(output, flush=True)


if __name__ == "__main__":
    main()
