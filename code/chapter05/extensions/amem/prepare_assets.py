"""Fetch pinned upstream files and embedding weights; no model API calls."""
import argparse
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent


def digest(path, algorithm):
    size = path.stat().st_size
    result = hashlib.sha256() if algorithm == "sha256" else hashlib.sha1()
    if algorithm == "git_blob_sha1":
        result.update(f"blob {size}\0".encode())
    elif algorithm != "sha256":
        raise ValueError("Unsupported checksum algorithm")
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def prepare(download=False):
    manifest = json.loads((HERE / "assets.lock.json").read_text(encoding="utf-8"))
    verified = []
    for item in manifest["files"]:
        path = (HERE / item["path"]).resolve()
        if not path.is_relative_to(HERE):
            raise ValueError("Asset path leaves experiment directory")
        if not path.exists():
            if not download:
                raise FileNotFoundError(f"Missing {item['path']}; use --download")
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_name(path.name + ".part")
            # Never overwrite a previous interrupted download without inspection.
            with part.open("xb") as target:
                with urlopen(item["url"], timeout=60) as response:
                    for block in iter(lambda: response.read(1024 * 1024), b""):
                        target.write(block)
            if digest(part, item["algorithm"]) != item["digest"]:
                raise ValueError(f"Downloaded checksum mismatch: {item['path']}")
            part.rename(path)
        if digest(path, item["algorithm"]) != item["digest"]:
            raise ValueError(f"Asset changed: {item['path']}")
        verified.append({"path": item["path"], "sha256": digest(path, "sha256")})
    return {"api_calls": 0, "verified_files": verified}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    result = prepare(args.download)
    print(json.dumps({"api_calls": 0, "verified_files": len(result["verified_files"])}))
