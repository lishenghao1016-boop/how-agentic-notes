"""复用完整助手，运行有依据的回答实验。"""
from pathlib import Path
import sys

APP = Path(__file__).resolve().parents[1] / "travel_assistant"
sys.path.insert(0, str(APP))
from experience import main

if __name__ == "__main__":
    sys.argv.insert(1, "rag")
    main()
