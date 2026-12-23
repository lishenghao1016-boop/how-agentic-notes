"""第一章的读取和搜索函数。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent

def read_document(name):
    if not isinstance(name, str) or not name.strip():
        raise ValueError("name 必须是非空的相对文件路径")
    relative = Path(name)
    base = (ROOT / "documents").resolve()
    path = (base / relative).resolve()
    if relative.is_absolute() or relative.drive or not path.is_relative_to(base):
        raise ValueError("只允许读取资料目录内的文件")
    if not path.is_file():
        raise ValueError("文件不存在或路径不是文件")
    return {
        "ok": True,
        "name": path.relative_to(base).as_posix(),
        "text": path.read_text(encoding="utf-8"),
    }

def search_web(client, query):
    if not isinstance(query, str) or not query.strip() or len(query) > 200:
        raise ValueError("query 必须为 1 到 200 个字符的非空文本")
    response = client.search(
        query=query, search_depth="basic", max_results=3,
        include_answer=False, include_raw_content=False, timeout=30,
    )
    return {
        "ok": True,
        "query": query,
        "results": [
            {"title": item["title"], "url": item["url"], "content": item["content"][:1500]}
            for item in response["results"]
        ],
    }
