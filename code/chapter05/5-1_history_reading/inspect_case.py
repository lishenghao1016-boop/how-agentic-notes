"""Read one question's frozen inputs and public answers without model calls."""
import argparse
import json
from pathlib import Path

from analyze import analyze
from run import read


def describe(data, report, question_id, repeat=1, all_selected=False):
    question = next((q for q in data["questions"] if q["id"] == question_id), None)
    if question is None:
        raise ValueError("Unknown question; choose an ID from source/data.json")
    history = data["histories"][question["conversation"]]
    indexed = {m["id"]: m for m in history}
    rows = [r for r in report["results"] if r["question_id"] == question_id and r["repeat"] == repeat]
    if not rows:
        raise ValueError("No planned rows for this question and repetition")
    groups = []
    for row in rows:
        assessment = row.get("assessment") or {}
        parsed = assessment.get("parsed") if assessment.get("format_valid") else None
        citations = parsed["evidence"] if parsed else []
        ids = set(question["evidence"]) | set(citations)
        if all_selected:
            ids.update(row["selected_ids"])
        ordered = [m["id"] for m in history if m["id"] in ids]
        sources = [{"message": indexed[id], "present_in_actual_input": id in row["selected_ids"],
                    "annotated_source": id in question["evidence"], "cited_by_answer": id in citations}
                   for id in ordered]
        groups.append({"condition": row["condition"], "status": row["status"],
            "selected_message_count": len(row["selected_ids"]), "input_estimate": row["input_token_estimate"],
            "coverage": row["coverage"], "public_answer": row.get("answer"),
            "frozen_assessment": assessment or None, "usage": row.get("usage"),
            "error_type": row.get("error_type"), "cause_type": row.get("cause_type"),
            "unknown_source_ids": sorted(ids - set(indexed)), "sources": sources})
    return {"question_id": question_id, "question": question["question"], "repeat": repeat,
        "original_reference": question["answer"], "annotated_evidence": question["evidence"],
        "note": "References are for review only, not new model input. Annotated sources may be incomplete or ambiguous; preserve original scores.",
        "conditions": groups}


def inspect(folder, question_id, repeat=1, all_selected=False):
    if (folder / ".running").exists():
        raise ValueError("Wait for the active run to stop before inspecting a verified snapshot")
    report = analyze(folder, allow_partial=True)
    return describe(read(folder / "source/data.json"), report, question_id, repeat, all_selected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("question_id")
    parser.add_argument("--repeat", type=int, default=1, choices=(1, 2))
    parser.add_argument("--all-selected", action="store_true", help="Also show all actually selected messages; full history is long")
    args = parser.parse_args()
    print(json.dumps(inspect(args.folder, args.question_id, args.repeat, args.all_selected), ensure_ascii=False, indent=2))
