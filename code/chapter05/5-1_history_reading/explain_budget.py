"""Inspect source ranks after selection; annotations are diagnostic only."""
import argparse
import json
from pathlib import Path
from budget import BUDGETS, select_budget
from reading import select
from run import HERE, read, sha, write


def explain(data, question_id, ceiling):
    q = next((q for q in data["questions"] if q["id"] == question_id), None)
    if q is None:
        raise ValueError(f"Unknown development question: {question_id}")
    history = data["histories"][q["conversation"]]
    # Selection ends before annotations are read. Never use these diagnostics
    # to insert gold records into a normal model request.
    selected, details = select_budget(history, q["question"], "retrieved", ceiling)
    _, ranking = select(history, q["question"], "retrieved", k=len(history))
    ranked = {r["id"]: {"rank": i + 1, "score": r["score"]} for i, r in enumerate(ranking)}
    by_id = {r["id"]: r for r in history}
    ids = {r["id"] for r in selected}
    return {"question_id": q["id"], "question": q["question"], "budget": ceiling,
        "selected_ids": [r["id"] for r in selected], **details,
        "annotated_sources": [{**by_id[eid], **ranked[eid], "selected": eid in ids} for eid in q["evidence"]]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question_id", nargs="?")
    parser.add_argument("--budget", type=int, choices=BUDGETS, default=2048)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.output and args.output.exists():
        parser.error("Choose a new output to preserve earlier diagnostics")
    data = read(HERE / "data/dev.json")
    ids = [args.question_id] if args.question_id else [q["id"] for q in data["questions"]]
    report = {"kind":"post_selection_source_review", "model_calls":0,
        "data_sha256":sha(HERE / "data/dev.json"),
        "source_sha256":{name:sha(HERE / name) for name in ("explain_budget.py","budget.py","reading.py")},
        "records":[explain(data, qid, args.budget) for qid in ids]}
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        write(args.output, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
