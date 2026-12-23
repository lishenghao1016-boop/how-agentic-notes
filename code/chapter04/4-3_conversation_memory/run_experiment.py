"""复用完整助手，运行对话记忆实验。"""
from pathlib import Path
import sys

APP = Path(__file__).resolve().parents[1] / "travel_assistant"
sys.path.insert(0, str(APP))
from experience import main

if __name__ == "__main__":
    # 沿用实验 4-1 的融合与重排；仍可显式换回其他方法比较。
    if not any(arg == "--retrieval" or arg.startswith("--retrieval=") for arg in sys.argv):
        sys.argv.extend(["--retrieval", "rerank"])
    sys.argv.insert(1, "memory")
    main()
