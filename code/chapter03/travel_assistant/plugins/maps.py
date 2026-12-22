"""通过官方 MCP 服务查询地点与步行路线；沿用原登记表与循环。"""
import asyncio
import os
from contextlib import asynccontextmanager
from datetime import timedelta
from urllib.parse import quote

# 只接入当前任务需要的只读工具。定义仍从服务端取得。
TOOLS = {"maps_text_search", "maps_geo", "maps_direction_walking", "maps_search_detail"}


def register_remote(registry, session, definitions):
    loop = asyncio.get_running_loop()
    def handler(name):
        def invoke(**arguments):
            future = asyncio.run_coroutine_threadsafe(session.call_tool(name, arguments), loop)
            try:
                result = future.result(timeout=65)
            except TimeoutError:
                future.cancel()
                return {"ok": False, "error": "地图查询超时，请稍后再试。"}
            if result.isError:
                return {"ok": False, "error": "地图服务未完成查询，请检查地点和服务权限。"}
            # 协议成功不代表路线有效；保留业务状态供模型核对。
            return {"ok": True, "source": "高德地图 MCP",
                    "data": result.structuredContent if result.structuredContent is not None else
                    [item.text for item in result.content if item.type == "text"]}
        return invoke
    found = {tool.name for tool in definitions}
    if not TOOLS <= found:
        raise RuntimeError("地图服务工具清单已变化，请核对接入文档。")
    for tool in definitions:
        if tool.name in TOOLS:
            registry.add(tool.name, tool.description or tool.name, tool.inputSchema, handler(tool.name))


@asynccontextmanager
async def map_service(registry):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client
    key = os.getenv("AMAP_API_KEY", "").strip()
    if not key:
        raise ValueError("请在 .env 中填写 AMAP_API_KEY，申请方式见地图服务配置.md。")
    # URL 含凭据，不能写入运行记录或打印异常原文。
    url = "https://mcp.amap.com/mcp?key=" + quote(key, safe="")
    async with streamablehttp_client(url) as (reader, writer, _):
        async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=60)) as session:
            await session.initialize()
            definitions = []
            cursor = None
            while True:
                page = await session.list_tools(cursor=cursor)
                definitions.extend(page.tools)
                cursor = page.nextCursor
                if not cursor:
                    break
            register_remote(registry, session, definitions)
            yield
