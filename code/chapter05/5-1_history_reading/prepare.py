"""Prepare two development histories; never select questions by observed results."""
import hashlib
import json
from pathlib import Path
import urllib.request

HERE = Path(__file__).resolve().parent
COMMIT = "3eb6f2c585f5e1699204e3c3bdf7adc5c28cb376"
SOURCE_SHA = "79fa87e90f04081343b8c8debecb80a9a6842b76a7aa537dc9fdf651ea698ff4"
URL = f"https://raw.githubusercontent.com/snap-research/locomo/{COMMIT}/data/locomo10.json"
# First category 1/2/4 question in the existing smoke subset, not a new search.
SELECTED = {6: [45, 32, 120], 7: [19, 21, 115]}


def flatten(conversation):
    rows = []
    keys = sorted((k for k, v in conversation.items() if k.startswith("session_") and isinstance(v, list)),
                  key=lambda k: int(k.split("_")[1]))
    for key in keys:
        for turn in conversation[key]:
            row = {"id": turn["dia_id"], "speaker": turn["speaker"],
                   "date": conversation[key + "_date_time"], "text": turn["text"]}
            if turn.get("blip_caption"):
                row["caption"] = turn["blip_caption"]
            rows.append(row)
    assert len({r["id"] for r in rows}) == len(rows)
    return rows


def main():
    target = HERE / "data/dev.json"
    if target.exists():
        raise FileExistsError("Prepared data exists; preserve it and inspect its manifest")
    raw = HERE.parent / "data/raw/locomo10.json"
    payload = raw.read_bytes() if raw.exists() else urllib.request.urlopen(URL, timeout=120).read()
    if hashlib.sha256(payload).hexdigest() != SOURCE_SHA:
        raise ValueError("Source checksum mismatch")
    source = json.loads(payload)
    histories, questions = {}, []
    for index, qa_indices in SELECTED.items():
        sample = source[index]
        turns = flatten(sample["conversation"])
        sample_id = sample["sample_id"]
        histories[sample_id] = turns
        ids = {row["id"] for row in turns}
        for qa_index in qa_indices:
            qa = sample["qa"][qa_index]
            assert qa["category"] in (1, 2, 4) and qa["evidence"]
            assert set(qa["evidence"]) <= ids
            questions.append({"id": f"{sample_id}-q{qa_index}", "conversation": sample_id,
                              "source_index": index, "qa_index": qa_index, **qa})
    result = {"source_url": URL, "source_sha256": SOURCE_SHA, "split": "development",
              "selection": "first category 1/2/4 item in existing smoke subset; original QA indices fixed",
              "histories": histories, "questions": questions}
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
    print(json.dumps({"turns": {k: len(v) for k, v in histories.items()}, "questions": [q["id"] for q in questions]}))


if __name__ == "__main__":
    main()
