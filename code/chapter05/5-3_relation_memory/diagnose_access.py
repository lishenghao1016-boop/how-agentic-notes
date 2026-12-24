"""Label-assisted access diagnostics; never used by the deployed selector or API run."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import tiktoken
from protocol import read, sha, write
from retrieval import rank, request_for, select, token_estimate


def assemble(history, question, edges, roots, model, encoder, budget, neighbors):
    """Same packing rules as select(), with explicitly controlled starting IDs."""
    ranking = rank(history, question)
    positions = {r["id"]: i for i, r in enumerate(history)}
    order = {r["id"]: i for i, r in enumerate(ranking)}
    by_id = {r["id"]: r for r in history}
    if len(roots) != len(set(roots)) or not set(roots) <= set(by_id) or budget <= 0 or neighbors < 0:
        raise ValueError("Invalid diagnostic inputs")
    adjacency = defaultdict(set)
    for a, b in edges:
        adjacency[a].add(b)
        adjacency[b].add(a)
    lists = {r: sorted(adjacency[r] - set(roots), key=order.__getitem__)[:neighbors] for r in roots}
    queue = [(r, "seed", None) for r in roots]
    for depth in range(neighbors):
        for root in roots:
            if depth < len(lists[root]):
                queue.append((lists[root][depth], "neighbor", root))
    queue.extend((r["id"], "ranked_fill", None) for r in ranking)
    chosen, seen, trace = [], set(), []
    if token_estimate(request_for(question, [], model), encoder) > budget:
        raise ValueError("Question alone exceeds budget")
    for identifier, reason, parent in queue:
        if identifier in seen:
            continue
        seen.add(identifier)
        if parent is not None and parent not in chosen:
            trace.append({"id": identifier, "reason": reason, "parent": parent, "accepted": False,
                          "skip": "seed_not_in_input"})
            seen.remove(identifier)
            continue
        ordered = sorted(chosen + [identifier], key=positions.__getitem__)
        size = token_estimate(request_for(question, [by_id[i] for i in ordered], model), encoder)
        accepted = size <= budget
        if accepted:
            chosen = ordered
        trace.append({"id": identifier, "reason": reason, "parent": parent, "accepted": accepted,
                      "estimated_size_if_added": size})
    return {"roots": roots, "selected_ids": chosen, "selection_trace": trace,
            "input_estimate": token_estimate(request_for(question, [by_id[i] for i in chosen], model), encoder)}


def inspect_question(history, q, edges, model, encoder):
    ranked = [r["id"] for r in rank(history, q["question"])]
    original = ranked[:2]
    gold = set(q["evidence"])
    if not gold or not gold <= set(ranked):
        raise ValueError("Evidence IDs must exist")
    # One forced source, not the entire answer. Keep the other root content-ranked.
    forced = next(i for i in ranked if i in gold)
    oracle_roots = original if gold & set(original) else [forced, next(i for i in ranked if i != forced)]
    baseline = select(history, q["question"], edges, model, encoder, budget=1024)
    rows = []
    for name, roots in (("retrieved", original), ("one_source", oracle_roots)):
        for neighbors in (2, len(history)):
            for budget in (1024, 2048):
                inp = assemble(history, q["question"], edges, roots, model, encoder, budget, neighbors)
                if name == "retrieved" and neighbors == 2 and budget == 1024:
                    if any(inp[k] != baseline[k] for k in inp):
                        raise ValueError("Diagnostic baseline differs from original selector")
                rows.append({"seed_condition": name, "neighbor_condition": "two" if neighbors == 2 else "all",
                             "budget": budget, **inp, "complete_evidence": gold <= set(inp["selected_ids"]),
                             "missing_evidence": sorted(gold - set(inp["selected_ids"]))})
    by_id = {r["id"]: r for r in history}
    necessary = [r for r in history if r["id"] in gold]
    return {"question": q, "group": q["group"], "original_roots_hit_evidence": bool(gold & set(original)),
            "original_roots": [by_id[i] for i in original], "forced_root": by_id[forced],
            "evidence_records": necessary,
            "evidence_only_input_estimate": token_estimate(request_for(q["question"], necessary, model), encoder),
            "conditions": rows}


def diagnose(folder):
    manifest = read(folder / "manifest.json")
    for name in ("dataset.json", "plan.json"):
        if sha(folder / name) != manifest[name]:
            raise ValueError("Frozen input changed")
    data, plan = read(folder / "dataset.json"), read(folder / "plan.json")
    if plan["stage"] != "links":
        raise ValueError("Expected frozen link inputs")
    oracle = sorted({tuple(sorted((a, b))) for q in data["questions"]
                     for i, a in enumerate(sorted(set(q["evidence"])))
                     for b in sorted(set(q["evidence"]))[i + 1:]})
    encoder = tiktoken.get_encoding("cl100k_base")
    rows = [inspect_question(data["history"], q, oracle, plan["model"], encoder) for q in data["questions"]]
    summary = []
    for group in ("multi", "single"):
        subset = [r for r in rows if r["group"] == group]
        for seeds in ("retrieved", "one_source"):
            for neighbors in ("two", "all"):
                for budget in (1024, 2048):
                    values = [c for r in subset for c in r["conditions"] if
                              (c["seed_condition"], c["neighbor_condition"], c["budget"]) == (seeds, neighbors, budget)]
                    summary.append({"group": group, "seeds": seeds, "neighbors": neighbors, "budget": budget,
                                    "questions": len(values), "complete_evidence": sum(v["complete_evidence"] for v in values)})
    return {"api_calls": 0, "uses_evaluation_labels": True, "dataset_sha256": sha(folder / "dataset.json"),
            "source_sha256": {p.name: sha(p) for p in (Path(__file__), Path(__file__).with_name("retrieval.py"))},
            "scope": "Post-hoc access diagnostic. All graphs are label-assisted. One-source roots are also label-assisted. Not a deployable method or answer-quality result.",
            "summary": summary, "rows": rows}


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
