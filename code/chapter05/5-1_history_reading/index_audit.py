"""Compare the frozen old index with the corrected field selection, with no API."""
import argparse
import importlib.util
from pathlib import Path
from reading import coverage, select
from run import HERE, read, sha, write


def compare(run):
    config = read(run / "config.json")
    source = run / "source/reading.py"
    assert sha(source) == config["source_sha256"]["reading.py"]
    spec = importlib.util.spec_from_file_location("old_reading", source)
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    data = read(run / "source/data.json")
    rows = []
    for q in data["questions"]:
        history = data["histories"][q["conversation"]]
        before, old_rank = old.select(history, q["question"], "retrieved")
        after, new_rank = select(history, q["question"], "retrieved")
        old_ids, new_ids = [r["id"] for r in before], [r["id"] for r in after]
        rows.append({"question_id": q["id"], "before_ids": old_ids, "after_ids": new_ids,
                     "before_ranking": old_rank, "after_ranking": new_rank,
                     "removed": sorted(set(old_ids) - set(new_ids)), "added": sorted(set(new_ids) - set(old_ids)),
                     "before_coverage": coverage(old_ids, q["evidence"]), "after_coverage": coverage(new_ids, q["evidence"])})
    return {"model_calls": 0, "old_selector_sha256": sha(source), "new_selector_sha256": sha(HERE / "reading.py"),
            "data_sha256": sha(run / "source/data.json"), "results": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Preserve prior evidence; choose a new output")
    result = compare(args.run)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write(args.output, result)
    print({"changed_questions": sum(bool(r["added"] or r["removed"]) for r in result["results"]),
           "complete_before": sum(r["before_coverage"]["complete"] for r in result["results"]),
           "complete_after": sum(r["after_coverage"]["complete"] for r in result["results"])})
