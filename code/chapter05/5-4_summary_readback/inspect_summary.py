"""Export each generated fact beside its cited source; never auto-approve truth."""
import argparse
import importlib.util
import json
from pathlib import Path
from summary import read, sha, write


def load_frozen(name, path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def resolve_attempt(run, conversation, seen=None):
    """Follow a verified lineage so inherited attempts never become new jobs."""
    seen = set() if seen is None else seen
    resolved = run.resolve()
    if resolved in seen:
        raise ValueError("Cycle in summary attempt lineage")
    seen.add(resolved)
    folder = run / conversation
    if folder.exists():
        if not (folder / "result.json").exists():
            raise ValueError(f"Uncertain attempt: {conversation}; do not resend automatically")
        return run, folder
    config = read(run / "config.json")
    parent_name = config.get("parent_run")
    if parent_name:
        if Path(parent_name).name != parent_name or parent_name in (".", ".."):
            raise ValueError("Parent must be a sibling run name")
        parent = run.parent / parent_name
        if sha(parent / "config.json") != config["parent_config_sha256"]:
            raise ValueError("Parent configuration changed")
        return resolve_attempt(parent, conversation, seen)
    return run, None


def inspect(run):
    config=read(run/"config.json")
    for name,digest in config["source_sha256"].items():
        if sha(run/"source"/name)!=digest:
            raise ValueError(f"Frozen source changed: {name}")
    for name,digest in config.get("recovery_source_sha256",{}).items():
        if sha(run/"recovery_source"/name)!=digest:
            raise ValueError(f"Recovery source changed: {name}")
    frozen=load_frozen("frozen_summary",run/"source/summary.py")
    frozen_reading=load_frozen("frozen_reading",run/"source/reading.py")
    frozen.render=frozen_reading.render
    data=read(run/"source/data.json")
    records=[]
    for cid,history in data["histories"].items():
        attempt_run,folder=resolve_attempt(run,cid)
        if folder is None:
            records.append({"conversation":cid,"status":"pending"})
            continue
        result=read(folder/"result.json")
        expected=frozen.request_for(history,config["model"])
        if read(folder/"request.json")!=expected:
            raise ValueError("Summary request differs from history-only reconstruction")
        if (folder/"wire_request.json").exists() and read(folder/"wire_request.json")!=expected:
            raise ValueError("Actual SDK request differs from the reconstructed input")
        record={"conversation":cid,"status":result["status"],"usage":result.get("usage"),
            "attempt_run":attempt_run.name,
            "attempt_evidence_sha256":{p.name:sha(p) for p in sorted(folder.glob("*.json"))}}
        if result["status"]=="ready_for_source_review":
            response=read(folder/"response.json")
            choice=response["choices"][0]
            if choice["finish_reason"]!="stop" or choice["tool_calls"]:
                raise ValueError("Incomplete response cannot become a summary")
            checked=frozen.validate(choice["content"],history)
            if checked["summary"]!=result["summary"]:
                raise ValueError("Summary differs from the stored response")
            by_id={r["id"]:r for r in history}
            record.update(summary_sha256=sha(folder/"result.json"),estimated_tokens=result["estimated_tokens"],
                facts=[{"text":f["text"],"source_records":[by_id[eid] for eid in f["evidence"]],
                        "supported":None,"review_note":""} for f in result["summary"]["facts"]])
        records.append(record)
    return {"kind":"source_review_inputs","review_status":"pending",
        "model_calls":0,"records":records,"inspection_sha256":sha(Path(__file__)),
        "evidence_sha256":{p.relative_to(run).as_posix():sha(p) for p in sorted(run.rglob("*.json"))}}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    parser.add_argument("--output",required=True,type=Path)
    args=parser.parse_args()
    if args.output.exists():
        parser.error("Preserve earlier review; choose a new output")
    report=inspect(args.run)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    write(args.output,report)
    print(json.dumps([{k:v for k,v in row.items() if k!="facts"} | {"facts":len(row.get("facts",[]))}
                      for row in report["records"]],ensure_ascii=False,indent=2))
