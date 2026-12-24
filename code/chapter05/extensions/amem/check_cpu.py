"""Check the unchanged upstream embedding retriever in two CPU processes.

This is an environment and persistence check, not an A-MEM evaluation.
"""
import argparse
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

from prepare_assets import HERE, digest, prepare

DOCUMENTS = [
    "The museum closes at six in the evening.",
    "Alice adopted a dog called Maple last summer.",
    "The conference submission deadline is October fifteenth.",
]
QUERIES = ["What is Alice's pet called?", "When must the conference paper be submitted?"]


def load_retriever():
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    path = HERE / "upstream/A-mem/memory_layer.py"
    spec = importlib.util.spec_from_file_location("amem_original", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    retriever = module.SimpleEmbeddingRetriever(str(HERE / "models/all-MiniLM-L6-v2"))
    if retriever.model.device.type != "cpu":
        raise RuntimeError("Expected a CPU model")
    return retriever


def write(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def check(output, reload_only=False):
    output = output.resolve()
    if not output.is_relative_to(HERE / "work"):
        raise ValueError("Use a fresh directory below this experiment's work/")
    assets = prepare()
    if not reload_only:
        output.mkdir(parents=True, exist_ok=False)
    retriever = load_retriever()
    state, vectors = output / "retriever.pkl", output / "embeddings.npy"
    if reload_only:
        # These are files created by this check; never accept third-party pickle files.
        parent = json.loads((output / "before.json").read_text(encoding="utf-8"))
        for path in (state, vectors):
            if digest(path, "sha256") != parent["cache_sha256"][path.name]:
                raise ValueError("Cache changed before restart")
        retriever.load(str(state), str(vectors))
    else:
        retriever.add_documents(DOCUMENTS[:2])
        retriever.add_documents(DOCUMENTS[2:])
        retriever.save(str(state), str(vectors))
    import numpy as np
    if retriever.corpus != DOCUMENTS or not np.isfinite(retriever.embeddings).all():
        raise ValueError("Corpus or embeddings invalid")
    result = {
        "api_calls": 0, "python": sys.version,
        "device": str(retriever.model.device),
        "embedding_shape": list(retriever.embeddings.shape),
        "documents": DOCUMENTS,
        "rankings": [{"query": q, "indices": retriever.search(q, k=3).tolist()} for q in QUERIES],
        "cache_sha256": {p.name: digest(p, "sha256") for p in (state, vectors)},
        "assets": assets,
        "dependencies": {name: importlib.metadata.version(name) for name in
                         ("torch", "sentence-transformers", "transformers", "numpy", "scikit-learn")},
        "scope": "Synthetic installation/persistence check only. No note generation, evolution, or answer evaluation.",
    }
    write(output / ("after.json" if reload_only else "before.json"), result)
    if not reload_only:
        subprocess.run([sys.executable, "-X", "utf8", str(Path(__file__).resolve()),
                        "--output", str(output), "--reload"], check=True, timeout=180)
        after = json.loads((output / "after.json").read_text(encoding="utf-8"))
        for key in ("rankings", "embedding_shape", "documents", "cache_sha256", "assets"):
            if result[key] != after[key]:
                raise ValueError(f"Restart mismatch: {key}")
        write(output / "verified.json", {"api_calls": 0, "restart_matches": True,
              "before_sha256": digest(output / "before.json", "sha256"),
              "after_sha256": digest(output / "after.json", "sha256")})
        print(json.dumps({"api_calls": 0, "restart_matches": True, "output": str(output)}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reload", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    check(args.output, args.reload)
