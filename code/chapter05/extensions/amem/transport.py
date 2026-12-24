"""Bounded Chat Completions requests with a safe receipt before shape checks."""
import hashlib
import json
import time
import httpx
from protocol import write


def numeric_usage(value):
    if not isinstance(value, dict):
        return None
    return {k: numeric_usage(v) if isinstance(v, dict) else v for k, v in value.items()
            if isinstance(k, str) and len(k) < 64 and (isinstance(v, (int, float, dict)) or v is None)}


def public_response(data, secret):
    """Keep public answers; omit reasoning, headers, and arbitrary error bodies."""
    if not isinstance(data, dict):
        return {}, False
    def redact(value):
        if isinstance(value, str):
            return value.replace(secret, "[REDACTED]") if secret else value
        if isinstance(value, list):
            return [redact(x) for x in value]
        if isinstance(value, dict):
            return {redact(k): redact(v) for k, v in value.items() if k not in ("reasoning", "reasoning_content", "thinking")}
        return value
    public = {"model": redact(data.get("model")) if isinstance(data.get("model"), str) else None,
              "usage": redact(numeric_usage(data.get("usage"))), "choices": []}
    choices = data.get("choices")
    valid = isinstance(choices, list) and bool(choices)
    for choice in choices if isinstance(choices, list) else []:
        message = choice.get("message") if isinstance(choice, dict) else None
        if not isinstance(message, dict):
            valid = False
            continue
        content, calls = message.get("content"), message.get("tool_calls")
        if content is not None and not isinstance(content, str):
            valid = False
        if calls is not None and not isinstance(calls, list):
            valid = False
        public["choices"].append({"finish_reason": redact(choice.get("finish_reason")),
            "content": redact(content) if isinstance(content, str) else None,
            "tool_calls": redact(calls) if isinstance(calls, list) else []})
    return public, valid


def call(request, values, folder):
    folder.mkdir()
    write(folder / "request.json", request)
    def capture(req):
        write(folder / "wire_request.json", json.loads(req.content))
    started = time.perf_counter()
    try:
        with httpx.Client(timeout=httpx.Timeout(180, connect=20, write=30, pool=20),
                          event_hooks={"request": [capture]}) as client:
            response = client.post(values["LLM_BASE_URL"].rstrip("/") + "/chat/completions",
                headers={"Authorization": "Bearer " + values["LLM_API_KEY"]}, json=request)
        # Receipt survives malformed JSON and SDK-incompatible shapes. It does
        # not save the raw body, which may contain hidden reasoning or secrets.
        write(folder / "http_receipt.json", {"status_code": response.status_code,
            "body_bytes": len(response.content), "body_sha256": hashlib.sha256(response.content).hexdigest()})
        try:
            data = response.json()
        except ValueError:
            data = None
        public, valid = public_response(data, values["LLM_API_KEY"])
        write(folder / "response.json", public)
        if not 200 <= response.status_code < 300:
            result = {"status": "http_error", "http_status": response.status_code,
                      "retryable_transport": response.status_code == 429 or response.status_code >= 500}
        elif not valid:
            result = {"status": "invalid_response_shape", "retryable_transport": False}
        else:
            first = public["choices"][0]
            complete = first["finish_reason"] == "stop" and bool(first["content"]) and not first["tool_calls"]
            result = {"status": "completed" if complete else "incomplete_response",
                      "usage": public["usage"], "retryable_transport": False}
    except httpx.HTTPError as exc:
        result = {"status": "transport_error", "error_type": type(exc).__name__,
                  "retryable_transport": isinstance(exc, httpx.TransportError)}
    result["elapsed_seconds"] = time.perf_counter() - started
    write(folder / "transport_result.json", result)
    return result

