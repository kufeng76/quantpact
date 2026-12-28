"""Optional stdio entry point. No work is performed at import or discovery time."""
import asyncio
import logging

from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server


from . import mcp_tools
from .market import ROOT


async def _run(daily=False):
    if daily:
        from . import daily_mcp as adapter
    else:
        adapter = mcp_tools
    server = Server("quantpact", instructions=adapter.INSTRUCTIONS if daily else (
        "先调用 get_data_status，使用实际观测日 as_of 和完整 batch_digest。"
        "批次变更须重新开始。仅按有记录的样本解读，缺失不能当成零。"
    ))

    @server.list_tools()
    async def list_tools():
        return adapter.catalog(mcp_tools.daily_tool) if daily else adapter.catalog()

    # Validate in the adapter so the SDK does not echo invalid arguments.
    @server.call_tool(validate_input=False)
    async def call_tool(name: str, arguments: dict):
        if daily:
            return await adapter.call(ROOT, name, arguments, mcp_tools.daily_reply)
        return await adapter.call(ROOT, name, arguments)

    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def serve(*, daily=False):
    # The SDK may include raw protocol inputs in diagnostics.
    logging.disable(logging.CRITICAL)
    asyncio.run(_run(daily))
