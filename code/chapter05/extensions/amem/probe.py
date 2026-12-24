"""Bounded real-model check of original note generation and evolution.

Original prompts, schemas, temperature and output cap are preserved. The source
file is unchanged; a missing re import and the HTTP recording seam are explicit.
"""
import argparse
import contextlib
import json
import os
from pathlib import Path
import re
import shutil
from urllib.parse import urlsplit

from dotenv import load_dotenv
from prepare_assets import HERE
from protocol import sha, write
from transport import call


class RecordingController:
    def __init__(self, values, folder, limit=4, output_cap=1000):
        if type(output_cap) is not int or output_cap < 1:
            raise ValueError("Expected a positive output cap")
        self.values, self.folder, self.limit = values, folder, limit
        self.output_cap = output_cap
        self.calls, self.failed = [], False

    def get_completion(self, prompt, response_format, temperature=0.7):
        if self.failed or len(self.calls) >= self.limit:
            raise RuntimeError("No further calls after a failed response or exhausted limit")
        properties = response_format["json_schema"]["schema"]["properties"]
        stage = "evolution" if "should_evolve" in properties else "note_analysis"
        request = {"model": self.values["LLM_MODEL_ID"],
                   "messages": [{"role": "system", "content": "You must respond with a JSON object."},
                                {"role": "user", "content": prompt}],
                   "response_format": response_format, "temperature": temperature, "max_tokens": self.output_cap}
        folder = self.folder / f"call-{len(self.calls):03d}"
        result = call(request, self.values, folder)
        entry = {"stage": stage, "folder": folder.name, **result}
        self.calls.append(entry)
        if result["status"] != "completed":
            self.failed = True
            raise RuntimeError("Model call did not complete; inspect the saved receipt")
        content = json.loads((folder / "response.json").read_text(encoding="utf-8"))["choices"][0]["content"]
        try:
            cleaned = re.sub(r"^```json\s*|\s*```$", "", content, flags=re.MULTILINE).strip()
            value = json.loads(cleaned)
            required = response_format["json_schema"]["schema"]["required"]
            # Record schema compliance without rewriting the response or retries.
            from jsonschema import Draft202012Validator
            errors = list(Draft202012Validator(response_format["json_schema"]["schema"]).iter_errors(value))
            entry["schema_valid"] = isinstance(value, dict) and set(required) <= set(value) and not errors
        except (ValueError, TypeError):
            entry["schema_valid"] = False
        if not entry["schema_valid"]:
            self.failed = True
        return content


def state(system):
    return {"notes": [vars(n) for n in system.memories.values()],
            "retrieval_corpus": list(system.retriever.corpus),
            "evolution_count": system.evo_cnt}


def run(folder, values, output_cap=1000):
    folder = folder.resolve()
    if not folder.is_relative_to(HERE / "work"):
        raise ValueError("Use a fresh output directory below work/")
    if not all(values.values()):
        raise ValueError("Set LLM_MODEL_ID, LLM_BASE_URL and LLM_API_KEY")
    url = urlsplit(values["LLM_BASE_URL"])
    if url.scheme != "https" or not url.netloc or url.username or url.password or url.query or url.fragment:
        raise ValueError("Expected an HTTPS API base URL without credentials or query")
    inputs = json.loads((HERE / "probe_input.json").read_text(encoding="utf-8"))
    folder.mkdir(parents=True, exist_ok=False)
    sources = ("probe.py", "runtime.py", "transport.py", "protocol.py", "prepare_assets.py",
               "probe_input.json", "pyproject.toml", "uv.lock", "requirements.txt", "assets.lock.json",
               "upstream/A-mem/memory_layer.py")
    for name in sources:
        target = folder / "source" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(HERE / name, target)
    write(folder / "plan.json", {"kind": "integration_probe", "model": values["LLM_MODEL_ID"],
          "base_url": values["LLM_BASE_URL"], "maximum_model_calls": 4,
          "output_cap": output_cap, "original_output_cap": 1000,
          "retries": 0, "inputs": inputs,
          "adaptations": ["Supply missing re module at runtime; pinned upstream file unchanged.",
                          "Use recorded direct HTTP instead of SDK; original request fields preserved.",
                          "Stop after a failed response; do not continue with silent fallback metadata.",
                          f"Output cap is {output_cap}; original is 1000. Non-default is a separate protocol adaptation."],
          "source_sha256": {n: sha(HERE / n) for n in sources}})
    from runtime import load_original
    original = load_original(repair_missing_re=True)
    recorder = RecordingController(values, folder, output_cap=output_cap)
    original.OpenAIController = lambda model, api_key=None: recorder
    system = original.AgenticMemorySystem(model_name=str(HERE / "models/all-MiniLM-L6-v2"),
                                          llm_backend="openai", llm_model=values["LLM_MODEL_ID"],
                                          api_key=values["LLM_API_KEY"])
    steps = []
    with (folder / "upstream_stdout.txt").open("x", encoding="utf-8") as log, contextlib.redirect_stdout(log):
        for index, record in enumerate(inputs["records"]):
            write(folder / f"before-{index:03d}.json", state(system))
            step = {"record_id": record["id"]}
            try:
                identifier = system.add_note(record["speaker"] + ": " + record["text"], time=record["date"])
                step.update(status="completed", note_id=identifier)
            except Exception as exc:
                step.update(status="stopped", exception_type=type(exc).__name__)
            write(folder / f"after-{index:03d}.json", state(system))
            steps.append(step)
            if step["status"] != "completed" or recorder.failed:
                break
    if system.memories:
        system.retriever.save(str(folder / "retriever.pkl"), str(folder / "embeddings.npy"))
    result = {"kind": "integration_probe", "model_calls": len(recorder.calls), "calls": recorder.calls,
              "steps": steps, "notes_written": len(system.memories),
              "completed": len(steps) == len(inputs["records"]) and not recorder.failed
                           and all(s["status"] == "completed" for s in steps),
              "scope": "Two-record integration check; not full-conversation or answer-quality evidence."}
    write(folder / "result.json", result)
    write(folder / "evidence_sha256.json", {p.relative_to(folder).as_posix(): sha(p)
                                          for p in folder.rglob("*") if p.is_file()})
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--output-cap", type=int, default=1000)
    args = parser.parse_args()
    if not args.run:
        print(json.dumps({"maximum_model_calls": 4, "run_requested": False,
                          "automatic_retries": 0, "output_cap": args.output_cap}))
    else:
        load_dotenv(HERE / ".env", override=False)
        values = {k: os.getenv(k, "") for k in ("LLM_BASE_URL", "LLM_MODEL_ID", "LLM_API_KEY")}
        print(json.dumps(run(args.output, values, args.output_cap), ensure_ascii=False))
