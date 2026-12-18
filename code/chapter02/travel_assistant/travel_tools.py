"""第一章的读取和搜索函数。

第 2 章改动：搜索不再依赖 Tavily 密钥，改用免 Key 的 ddgs（与第 1 章个人版一致）。
search_web 的签名保持 (client, query)：client 传 None 时走 ddgs；传了 Tavily 客户端时仍走原路径。
注意：这里的 client 参数只用于区分两种来源，ddgs 路径会忽略它。
"""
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


def _search_ddgs(cleaned):
    """免 Key 搜索：依次尝试 yahoo/yandex/auto，只保留直链 URL，最多 3 条。"""
    from ddgs import DDGS

    raw_results = []
    for backend in ("yahoo", "yandex", "auto"):
        try:
            candidates = DDGS(timeout=20).text(
                query=cleaned, max_results=5, backend=backend
            )
        except Exception:
            continue
        direct = [
            item
            for item in (candidates or [])
            if str(item.get("href", "")).startswith(("http://", "https://"))
        ]
        if direct:
            raw_results = direct[:3]
            break
    if not raw_results:
        raise RuntimeError("未检索到可用网页结果")
    return {
        "ok": True,
        "query": cleaned,
        "results": [
            {
                "title": item.get("title", ""),
                "url": item.get("href", ""),
                "content": (item.get("body") or "")[:1500],
            }
            for item in raw_results
        ],
    }


def search_web(client, query):
    if not isinstance(query, str) or not query.strip() or len(query) > 200:
        raise ValueError("query 必须为 1 到 200 个字符的非空文本")
    cleaned = query.strip()
    if client is None:
        return _search_ddgs(cleaned)
    response = client.search(
        query=cleaned, search_depth="basic", max_results=3,
        include_answer=False, include_raw_content=False, timeout=30,
    )
    return {
        "ok": True,
        "query": cleaned,
        "results": [
            {"title": item["title"], "url": item["url"], "content": item["content"][:1500]}
            for item in response["results"]
        ],
    }
