"""在独立进程中提供第一章的资料读取函数。"""
from pathlib import Path
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mcp.server.fastmcp import FastMCP
from travel_tools import read_document as read_local_document

server = FastMCP("旅行资料")


@server.tool()
def read_document(name: str) -> dict[str, Any]:
    """按相对路径读取旅行资料目录中的 UTF-8 文件。"""
    return read_local_document(name)

if __name__ == "__main__":
    server.run(transport="stdio")
