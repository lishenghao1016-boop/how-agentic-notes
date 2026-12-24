"""Run the fixed six-question, three-condition, two-repeat reading experiment."""
import argparse
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import time
import httpx
from openai import OpenAI
import tiktoken
from reading import CONDITIONS, coverage, messages, score_answer, select

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from chat_response import TextResponse, ResponseError
RESPONSE_SOURCE = HERE.parents[1] / "chat_response.py"


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def write(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf8")
    temporary.replace(path)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def jobs(data, model, *, reading=None, stream=False):
    encoder = tiktoken.get_encoding("cl100k_base")
    choose = reading.select if reading else select
    build_messages = reading.messages if reading else messages
    check_coverage = reading.coverage if reading else coverage
    for repeat in (1, 2):
        for q in data["questions"]:
            for condition in CONDITIONS:
                selected, ranking = choose(data["histories"][q["conversation"]], q["question"], condition)
                ids = [row["id"] for row in selected]
                body = {"model": model, "temperature": 0, "max_tokens": 4096, "tool_choice": "none",
                        "messages": build_messages(q["question"], selected)}
                if stream:
                    body.update(stream=True, stream_options={"include_usage": True})
                yield {"id": f'{q["id"]}_{condition}_{repeat}', "question_id": q["id"],
                       "condition": condition, "repeat": repeat, "selected_ids": ids, "ranking": ranking,
                       "coverage": check_coverage(ids, q["evidence"]), "reference": q["answer"],
                       "input_token_estimate": len(encoder.encode(json.dumps(body["messages"], ensure_ascii=False))),
                       "request": body}


class ResponseShapeError(ValueError):
    """The service returned JSON outside the public Chat Completions shape."""


def save_receipt(response, folder):
    write(folder / "http_receipt.json", {"status_code": response.status_code,
        "content_type": response.headers.get("content-type", ""),
        "body_bytes": len(response.content), "body_sha256": hashlib.sha256(response.content).hexdigest()})


def capture_public(response, folder, secret):
    decoder = TextResponse(response.headers.get("content-type", ""))
    digest, received = hashlib.sha256(), 0
    try:
        for chunk in response.iter_bytes():
            digest.update(chunk)
            received += len(chunk)
            decoder.feed(chunk)
            if decoder.done:
                break
        data = decoder.finish()
    except Exception:
        write(folder / "response.json", public_response(decoder.public(), secret))
        raise
    finally:
        write(folder / "http_receipt.json", {"status_code": response.status_code,
            "content_type": response.headers.get("content-type", ""),
            "body_bytes": received, "body_sha256": digest.hexdigest(),
            "protocol": decoder.protocol, "stream_done": decoder.done,
            "stream_events": decoder.events})
        response.close()
    public = public_response(data, secret)
    write(folder / "response.json", public)
    return public


def public_response(data, secret):
    if not isinstance(data, dict) or not isinstance(data.get("choices"), list):
        raise ResponseShapeError("Expected an object with a choices array")
    def redact(value):
        if isinstance(value, str):
            return value.replace(secret, "[REDACTED]") if secret else value
        if isinstance(value, list):
            return [redact(v) for v in value]
        if isinstance(value, dict):
            return {k: redact(v) for k, v in value.items() if k not in ("reasoning", "reasoning_content", "thinking")}
        return value
    def numeric(value):
        if not isinstance(value, dict):
            return None
        return {k: numeric(v) if isinstance(v, dict) else v for k, v in value.items()
                if isinstance(k, str) and isinstance(v, (int, float, dict)) and not isinstance(v, bool)}
    usage = data.get("usage")
    if not isinstance(usage, dict):
        usage = None
    public = {"model": redact(data.get("model")) if isinstance(data.get("model"), str) else None,
              "usage": numeric(usage), "choices": []}
    for choice in data["choices"]:
        message = choice.get("message") if isinstance(choice, dict) else None
        if not isinstance(message, dict):
            raise ResponseShapeError("Expected a message object")
        content, calls = message.get("content"), message.get("tool_calls") or []
        if (content is not None and not isinstance(content, str)) or not isinstance(calls, list):
            raise ResponseShapeError("Invalid public content or tool calls")
        public["choices"].append({"finish_reason": redact(choice.get("finish_reason")),
                                  "content": redact(content), "tool_calls": redact(calls)})
    return public


def execute(job, output, values):
    folder = output / job["id"]
    folder.mkdir()
    write(folder / "job.json", job)
    if job["input_token_estimate"] > 60000:
        result = {"status": "input_estimate_exceeds_cap", "input_token_estimate": job["input_token_estimate"]}
        write(folder / "result.json", result)
        return {"id": job["id"], **result}
    def capture(request):
        write(folder / "wire_request.json", json.loads(request.content))
    started = time.perf_counter()
    phase = "request"
    try:
        with httpx.Client(timeout=180, event_hooks={"request": [capture]}) as http:
            with OpenAI(api_key=values["LLM_API_KEY"], base_url=values["LLM_BASE_URL"],
                        max_retries=0, timeout=180, http_client=http) as client:
                raw = client.chat.completions.with_raw_response.create(**job["request"])
                phase = "response_validation"
                public = capture_public(raw.http_response, folder, values["LLM_API_KEY"])
        choice = public["choices"][0] if public["choices"] else {}
        complete = choice.get("finish_reason") == "stop" and not choice.get("tool_calls") and bool(choice.get("content"))
        result = {"status": "completed" if complete else "incomplete_response",
                  "usage": public["usage"], "finish_reason": choice.get("finish_reason"),
                  "answer": choice.get("content"),
                  "assessment": score_answer(choice.get("content") or "", job["selected_ids"], job["reference"]) if complete else None}
    except Exception as exc:
        response = getattr(exc, "response", None)
        if response is not None:
            save_receipt(response, folder)
        result = {"status": exc.code if isinstance(exc, ResponseError) else "api_error", "error_type": type(exc).__name__,
                  "cause_type": type(exc.__cause__).__name__ if exc.__cause__ else None,
                  "http_status": getattr(exc, "status_code", None), "phase": phase}
    if (folder / "response.json").exists() and "usage" not in result:
        result["usage"] = read(folder / "response.json").get("usage")
    result["elapsed_seconds"] = time.perf_counter() - started
    write(folder / "result.json", result)
    return {"id": job["id"], **result}


def service_failure(result):
    return result["status"] in {"api_error", "invalid_response", "empty_response", "incomplete_response", "upstream_error", "response_too_large"}


def existing_results(plan, output):
    """Only never-started jobs may resume. An uncertain attempt is not retried."""
    results = []
    for job in plan:
        folder = output / job["id"]
        if not folder.exists():
            continue
        if not (folder / "result.json").exists():
            raise ValueError(f"Uncertain attempt: {job['id']}; inspect its files before any new request")
        if read(folder / "job.json") != job:
            raise ValueError(f"Saved request differs from plan: {job['id']}")
        results.append({"id": job["id"], **read(folder / "result.json")})
    return results


def run_batch(plan, output, values, workers, *, execute_job=execute):
    # An exclusive marker prevents two processes from dispatching the same run.
    # After a forced process kill it is deliberately left for manual inspection.
    lock = output / ".running"
    with lock.open("x", encoding="utf8") as handle:
        handle.write(str(os.getpid()))
    results = []
    state = "interrupted"
    initialized = False
    try:
        results = existing_results(plan, output)
        initialized = True
        done_ids = {r["id"] for r in results}
        pending = iter(j for j in plan if j["id"] not in done_ids)
        failure_streak = 0
        stopped = False
        write(output / "state.json", {"status": "running", "total": len(plan), "attempted": len(results)})
        with ThreadPoolExecutor(max_workers=workers) as pool:
            inflight = {}
            def fill():
                while not stopped and len(inflight) < workers:
                    job = next(pending, None)
                    if job is None:
                        break
                    inflight[pool.submit(execute_job, job, output, values)] = job["id"]
            fill()
            while inflight:
                ready, _ = wait(inflight, return_when=FIRST_COMPLETED)
                for future in sorted(ready, key=lambda f: inflight[f]):
                    result = future.result()
                    del inflight[future]
                    results.append(result)
                    failure_streak = failure_streak + 1 if service_failure(result) else 0
                    # Latch the stop decision: a late success cannot reopen it.
                    stopped = stopped or failure_streak >= 2
                    write(output / "progress.json", results)
                    print(json.dumps({"finished": len(results), "id": result["id"],
                                      "status": result["status"]}), flush=True)
                fill()
        state = ("completed" if all(r["status"] == "completed" for r in results) else "completed_with_errors") if len(results) == len(plan) else "stopped_after_service_errors"
    finally:
        if initialized:
            # Re-read disk so a completed in-flight job survives a coordinator error.
            recorded = []
            uncertain = []
            pending_ids = []
            for job in plan:
                folder = output / job["id"]
                if (folder / "result.json").exists():
                    recorded.append({"id": job["id"], **read(folder / "result.json")})
                elif folder.exists():
                    uncertain.append(job["id"])
                else:
                    pending_ids.append(job["id"])
            write(output / "progress.json", recorded)
            write(output / "state.json", {"status": state, "total": len(plan),
                "completed": sum(r["status"] == "completed" for r in recorded),
                "attempted": len(recorded), "pending_ids": pending_ids, "uncertain_ids": uncertain})
        lock.unlink()
    return results


def main():
    from dotenv import load_dotenv
    load_dotenv(HERE / ".env", override=False)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--resume", type=Path, help="Continue only never-started jobs from a frozen run")
    parser.add_argument("--workers", type=int, default=2, choices=(1, 2))
    args = parser.parse_args()
    if args.resume and (not args.run or args.output):
        parser.error("Use --run --resume RUN_DIRECTORY without --output")
    data = read(args.resume / "source/data.json" if args.resume else HERE / "data/dev.json")
    values = {k: os.getenv(k) for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL_ID")}
    stream = os.getenv("LLM_STREAM", "1")
    if stream not in ("0", "1"):
        parser.error("LLM_STREAM must be 0 or 1")
    plan = list(jobs(data, values["LLM_MODEL_ID"] or "configure-model", stream=stream == "1"))
    print(json.dumps({"jobs": len(plan), "max_http_requests": len(plan),
                      "maximum_estimated_input": max(j["input_token_estimate"] for j in plan),
                      "conditions": {c: {"complete_coverage": sum(j["coverage"]["complete"] for j in plan if j["condition"] == c),
                                           "requests": sum(j["condition"] == c for j in plan)} for c in CONDITIONS}}, ensure_ascii=False), flush=True)
    if not args.run:
        return
    if not all(values.values()):
        parser.error("Configure LLM_API_KEY / LLM_BASE_URL / LLM_MODEL_ID")
    if args.resume:
        output = args.resume
        config = read(output / "config.json")
        if config.get("runner_protocol") != 4:
            parser.error("This older run has no resumable frozen plan; preserve it")
        for name, digest in config["source_sha256"].items():
            if sha(output / "source" / name) != digest:
                parser.error(f"Frozen source changed: {name}")
            if name != "data.json" and sha(RESPONSE_SOURCE if name == "chat_response.py" else HERE / name) != digest:
                parser.error(f"Current source differs from this run: {name}")
        if config["plan_sha256"] != sha(output / "plan.json"):
            parser.error("Frozen plan changed")
        if config["model"] != values["LLM_MODEL_ID"] or config["endpoint_sha256"] != hashlib.sha256(values["LLM_BASE_URL"].encode()).hexdigest():
            parser.error("Use the same model and endpoint to resume")
        for package, version in config["packages"].items():
            if importlib.metadata.version(package) != version:
                parser.error(f"Package version changed: {package}")
        if config["python"] != platform.python_version():
            parser.error("Use the same Python version to resume")
        results = run_batch(read(output / "plan.json"), output, values, config["workers"])
        print(output, flush=True)
        if len(results) != len(plan) or any(r["status"] != "completed" for r in results):
            raise SystemExit(1)
        return
    output = args.output or HERE / "runs" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output.mkdir(parents=True, exist_ok=False)
    source = output / "source"
    source.mkdir()
    for name in ("run.py", "reading.py", "prepare.py", "pyproject.toml", "uv.lock", "requirements.txt"):
        shutil.copy2(HERE / name, source / name)
    shutil.copy2(HERE / "data/dev.json", source / "data.json")
    shutil.copy2(RESPONSE_SOURCE, source / "chat_response.py")
    write(output / "plan.json", plan)
    write(output / "config.json", {"model": values["LLM_MODEL_ID"], "temperature": 0, "max_tokens": 4096,
        "runner_protocol": 4, "stream": stream == "1", "plan_sha256": sha(output / "plan.json"),
        "endpoint_sha256": hashlib.sha256(values["LLM_BASE_URL"].encode()).hexdigest(),
        "stop_after_consecutive_service_errors": 2,
        "k": 16, "repeats": 2, "workers": args.workers, "http_retries": 0, "timeout_seconds": 180,
        "retrieval_fields": ["date", "speaker", "text", "caption"],
        "estimated_input_cap": 60000, "token_estimator": "cl100k_base; not the provider tokenizer",
        "python": platform.python_version(), "packages": {p: importlib.metadata.version(p) for p in ("openai", "httpx", "tiktoken")},
        "source_sha256": {p.name: sha(p) for p in source.iterdir()}})
    results = run_batch(plan, output, values, args.workers)
    print(output, flush=True)
    if len(results) != len(plan) or any(r["status"] != "completed" for r in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
