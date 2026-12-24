"""Small immutable-artifact helpers; no credentials in artifacts."""
import hashlib
import importlib.metadata
import json
import platform


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def write(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf8")
    temporary.replace(path)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def environment():
    return {"python": platform.python_version(), "packages": {
        name: importlib.metadata.version(name) for name in ("httpx", "python-dotenv", "tiktoken")}}
