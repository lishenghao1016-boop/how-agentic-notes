"""MCP 会话留在异步线程；同步行动循环通过桥接函数调用工具。"""
import asyncio
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
import sys


@asynccontextmanager
async def document_service(registry):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    parameters = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("documents_server.py"))],
    )
    async with stdio_client(parameters) as (reader, writer):
        async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=30)) as session:
            await session.initialize()
            tools = await session.list_tools()
            definition = next(t for t in tools.tools if t.name == "read_document")
            loop = asyncio.get_running_loop()

            def read_remote(**arguments):
                # 主循环在工作线程中执行，不阻塞 MCP 所在的事件循环。
                future = asyncio.run_coroutine_threadsafe(
                    session.call_tool("read_document", arguments), loop,
                )
                try:
                    result = future.result(timeout=35)
                except TimeoutError:
                    future.cancel()
                    raise
                if result.isError:
                    return {"ok": False, "error": "MCP 资料读取失败，请检查文件名。"}
                if result.structuredContent is not None:
                    return result.structuredContent
                return {"ok": True, "content": [
                    item.text for item in result.content if item.type == "text"
                ]}

            registry.add(definition.name, definition.description or "读取旅行资料",
                         definition.inputSchema, read_remote)
            yield


@asynccontextmanager
async def mock_map_service(registry):
    """本地模拟地图 MCP 服务（个人实验新增）。

    与真实高德 maps.py 共用同一组工具名（maps_text_search 等），区别仅在服务端进程：
    这里走本机 stdio 子进程 map_mock_server.py，数据是示意值；真实服务走远程 HTTP
    并需要 AMAP_API_KEY。宿主侧登记方式完全相同，方便对比两条链路。
    """
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    parameters = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("map_mock_server.py"))],
    )
    async with stdio_client(parameters) as (reader, writer):
        async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=30)) as session:
            await session.initialize()
            tools = await session.list_tools()
            loop = asyncio.get_running_loop()

            def make_handler(tool_name):
                def invoke(**arguments):
                    future = asyncio.run_coroutine_threadsafe(
                        session.call_tool(tool_name, arguments), loop,
                    )
                    try:
                        result = future.result(timeout=35)
                    except TimeoutError:
                        future.cancel()
                        return {"ok": False, "error": "模拟地图查询超时，请稍后再试。"}
                    if result.isError:
                        return {"ok": False, "error": "模拟地图服务未完成查询，请检查地点参数。"}
                    if result.structuredContent is not None:
                        return result.structuredContent
                    return {"ok": True, "mock": True, "content": [
                        item.text for item in result.content if item.type == "text"
                    ]}

                return invoke

            for tool in tools.tools:
                registry.add(tool.name, tool.description or tool.name,
                             tool.inputSchema, make_handler(tool.name))
            yield
