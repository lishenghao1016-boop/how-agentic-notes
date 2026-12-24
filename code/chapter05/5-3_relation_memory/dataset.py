"""Keep a complete development conversation; labels never enter link building."""
import hashlib
import json
from pathlib import Path
import urllib.request

COMMIT = "3eb6f2c585f5e1699204e3c3bdf7adc5c28cb376"
SOURCE_SHA = "79fa87e90f04081343b8c8debecb80a9a6842b76a7aa537dc9fdf651ea698ff4"
URL = f"https://raw.githubusercontent.com/snap-research/locomo/{COMMIT}/data/locomo10.json"


def extract(source):
    sample = source[6]  # Existing development split. Never inspect held-out 8/9.
    history = []
    conversation = sample["conversation"]
    keys = sorted((k for k, v in conversation.items() if k.startswith("session_") and isinstance(v, list)),
                  key=lambda k: int(k.split("_")[1]))
    for key in keys:
        for turn in conversation[key]:
            row = {"id": turn["dia_id"], "speaker": turn["speaker"],
                   "date": conversation[key + "_date_time"], "text": turn["text"]}
            if turn.get("blip_caption"):
                row["caption"] = turn["blip_caption"]
            history.append(row)
    ids = {r["id"] for r in history}
    if len(ids) != len(history):
        raise ValueError("Duplicate message ID")
    questions, excluded, singles = [], [], 0
    for index, q in enumerate(sample["qa"]):
        evidence = q.get("evidence", [])
        multi = q["category"] == 1 and len(set(evidence)) >= 2
        single = q["category"] == 4 and len(set(evidence)) == 1 and singles < 8
        if not (multi or single):
            continue
        if not set(evidence) <= ids:
            excluded.append({"qa_index": index, "missing_evidence_ids": sorted(set(evidence) - ids)})
            continue
        if single:
            singles += 1
        questions.append({"id": f'{sample["sample_id"]}-q{index}', "qa_index": index,
                          **q, "group": "multi" if multi else "single"})
    return {"source_url": URL, "source_sha256": SOURCE_SHA, "source_index": 6,
            "sample_id": sample["sample_id"], "split": "development",
            "selection": "All category-1 questions with >=2 available evidence IDs; first 8 category-4 questions with one ID, in source order.",
            "history": history, "questions": questions, "excluded_unresolved_evidence": excluded}


def load_source():
    path = Path(__file__).resolve().parent.parent / "data/raw/locomo10.json"
    payload = path.read_bytes() if path.exists() else urllib.request.urlopen(URL, timeout=120).read()
    if hashlib.sha256(payload).hexdigest() != SOURCE_SHA:
        raise ValueError("Source checksum differs from fixed public version")
    return extract(json.loads(payload))
