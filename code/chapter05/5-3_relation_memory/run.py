"""Explicit preparation, no-call inspection, and opt-in model execution."""
import argparse
import json
import os
from pathlib import Path
from dotenv import load_dotenv
from experiment import HERE, answer_report, execute, graph_report, prepare_answers, prepare_links
from protocol import read, write


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("prepare-links", "execute", "graph", "prepare-answers", "analyze", "inspect"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("--model")
    parser.add_argument("--link-output-cap", type=int, default=8192)
    parser.add_argument("--link-run", type=Path)
    parser.add_argument("--budget", type=int, default=1024)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--allow-partial", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--question")
    args = parser.parse_args()
    if args.output and (args.output.exists() or args.output.resolve().is_relative_to(args.folder.resolve())):
        parser.error("Use a new report path outside the frozen run")
    load_dotenv(HERE / ".env", override=False)
    values = {k: os.getenv(k, "") for k in ("LLM_BASE_URL", "LLM_MODEL_ID", "LLM_API_KEY")}
    model = args.model or values["LLM_MODEL_ID"]
    if args.command == "prepare-links":
        result = prepare_links(args.folder, model, args.link_output_cap)
    elif args.command == "execute":
        result = execute(args.folder, values, args.run, args.limit)
    elif args.command == "graph":
        result = graph_report(args.folder, args.allow_partial)
    elif args.command == "prepare-answers":
        if not args.link_run:
            parser.error("--link-run required")
        result = prepare_answers(args.folder, args.link_run, model, args.budget, args.repeats)
    elif args.command == "analyze":
        result = answer_report(args.folder)
    else:
        report = answer_report(args.folder)
        if not args.question:
            parser.error("--question required")
        data = read(args.folder / "dataset.json")
        question = next(q for q in data["questions"] if q["id"] == args.question)
        inputs = [read(p) for p in sorted((args.folder / "inputs").glob(args.question + "-*.json"))]
        result = {"question": question, "inputs": inputs,
                  "answers": [r for r in report["rows"] if r["question_id"] == args.question]}
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        write(args.output, result)
        print(json.dumps({"report": str(args.output), **{k: result[k] for k in ("attempts", "completed", "pending", "valid_batches") if k in result}}))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
