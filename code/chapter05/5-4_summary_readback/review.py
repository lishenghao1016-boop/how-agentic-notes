"""Freeze human source judgments and question groups before any QA call."""
import argparse
from pathlib import Path
from inspect_summary import inspect, resolve_attempt
from summary import read, sha, write

GROUPS = ("summary_sufficient", "needs_original", "ambiguous")


def material(run):
    report = inspect(run)
    if any(r["status"] != "ready_for_source_review" for r in report["records"]):
        raise ValueError("Every history needs a usable, unedited summary before QA preparation")
    data = read(run / "source/data.json")
    summaries = {}
    for row in report["records"]:
        _, folder = resolve_attempt(run, row["conversation"])
        summaries[row["conversation"]] = read(folder / "result.json")["summary"]
    return report, data, summaries


def template(run):
    report, data, _ = material(run)
    return {"summary_config_sha256": sha(run / "config.json"),
            "data_sha256": sha(run / "source/data.json"), "reviewer": "", "reviewed_at": "",
            "facts": [{"conversation": r["conversation"], "summary_sha256": r["summary_sha256"],
                       "items": r["facts"]} for r in report["records"]],
            "questions": [{"id": q["id"], "question": q["question"], "group": None,
                           "note": ""} for q in data["questions"]]}


def validate_review(run, review):
    expected = template(run)
    for field in ("summary_config_sha256", "data_sha256"):
        if review.get(field) != expected[field]:
            raise ValueError("Review belongs to different source material")
    if not all(isinstance(review.get(k), str) and review[k].strip()
               for k in ("reviewer", "reviewed_at")):
        raise ValueError("Record reviewer and review time")
    if len(review.get("facts", [])) != len(expected["facts"]):
        raise ValueError("Review every summary fact")
    for actual, original in zip(review["facts"], expected["facts"]):
        if (actual.get("conversation"), actual.get("summary_sha256")) != (
                original["conversation"], original["summary_sha256"]):
            raise ValueError("Review fact provenance changed")
        if len(actual.get("items", [])) != len(original["items"]):
            raise ValueError("Do not add or remove summary facts")
        for fact, source in zip(actual["items"], original["items"]):
            if any(fact.get(k) != source[k] for k in ("text", "source_records")):
                raise ValueError("Do not edit model facts or original sources in the review")
            if type(fact.get("supported")) is not bool or not fact.get("review_note", "").strip():
                raise ValueError("Each fact needs a supported judgment and source-based note")
    if len(review.get("questions", [])) != len(expected["questions"]):
        raise ValueError("Review every fixed question")
    for actual, original in zip(review["questions"], expected["questions"]):
        if any(actual.get(k) != original[k] for k in ("id", "question")):
            raise ValueError("Do not change or reorder the fixed questions")
        if actual.get("group") not in GROUPS or not actual.get("note", "").strip():
            raise ValueError("Each question needs a group and pre-answer justification")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Preserve earlier review; choose a new output")
    value = template(args.run)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write(args.output, value)
    print(args.output)
