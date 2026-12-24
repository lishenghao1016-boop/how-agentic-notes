"""Inspect frozen inputs only, including while generation is active. No API calls."""
import argparse
import json
from pathlib import Path
import tiktoken
from protocol import read, sha, write
from retrieval import rank, select


def diagnose(folder):
    manifest = read(folder / "manifest.json")
    # These artifacts are immutable; do not read attempts or live progress.
    inputs = [folder / "inputs" / (t["input"] + ".json") for t in read(folder / "plan.json")["tasks"]]
    for path in [folder / "dataset.json", folder / "plan.json", *inputs]:
        if sha(path) != manifest[path.relative_to(folder).as_posix()]:
            raise ValueError("Frozen input changed")
    data, plan = read(folder / "dataset.json"), read(folder / "plan.json")
    if plan["stage"] != "links":
        raise ValueError("Expected a link input plan")
    edges = sorted({tuple(sorted((task["source"], candidate))) for path in inputs
                    for task in read(path)["tasks"] for candidate in task["candidates"]})
    # No randomized graph is used in this diagnostic. Construct only the oracle.
    oracle = sorted({tuple(sorted((a, b))) for q in data["questions"]
                     for i, a in enumerate(sorted(set(q["evidence"])))
                     for b in sorted(set(q["evidence"]))[i + 1:]})
    encoder, rows = tiktoken.get_encoding("cl100k_base"), []
    for q in data["questions"]:
        roots = [r["id"] for r in rank(data["history"], q["question"])[:2]]
        reachable = set(roots)
        for a, b in edges:
            if a in roots:
                reachable.add(b)
            if b in roots:
                reachable.add(a)
        for budget in (512, 1024):
            choices = {}
            for name, graph in (("content", []), ("all_candidates", edges), ("oracle", oracle)):
                inp = select(data["history"], q["question"], graph, plan["model"], encoder, budget)
                choices[name] = {"selected_ids": inp["selected_ids"], "input_estimate": inp["input_estimate"],
                                 "complete_evidence": set(q["evidence"]) <= set(inp["selected_ids"])}
            rows.append({"question": q["id"], "group": q["group"], "budget": budget, "roots": roots,
                         "gold_ids": q["evidence"], "gold_missing_from_candidate_neighborhood": sorted(set(q["evidence"]) - reachable),
                         "conditions": choices})
    summary = {}
    for group in ("multi", "single"):
        for budget in (512, 1024):
            subset = [r for r in rows if r["group"] == group and r["budget"] == budget]
            summary[f"{group}-{budget}"] = {"questions": len(subset), **{name: sum(r["conditions"][name]["complete_evidence"] for r in subset)
                                             for name in ("content", "all_candidates", "oracle")}}
    return {"api_calls": 0, "dataset_sha256": sha(folder / "dataset.json"),
            "source_sha256": {p.name: sha(p) for p in (Path(__file__), Path(__file__).with_name("retrieval.py"))},
            "candidate_edges": len(edges), "summary": summary, "rows": rows,
            "interpretation": "All-candidate graph is a lexical/local proposal diagnostic, not model-generated relations. Oracle uses evaluation labels. Neither result is answer accuracy."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or args.output.resolve().is_relative_to(args.folder.resolve()):
        parser.error("Use a new report outside the frozen run")
    result = diagnose(args.folder)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write(args.output, result)
    print(json.dumps(result["summary"], ensure_ascii=False, indent=2))
