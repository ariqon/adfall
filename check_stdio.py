"""Run a real stdio client and server in the current Python environment."""

import asyncio
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check():
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("mcp_server.py"))],
        env={**os.environ, "ADFALL_TRANSPORT": "stdio"},
    )
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as client:
            info = await client.initialize()
            assert info.serverInfo.name == "adfall"
            assert len((await client.list_tools()).tools) == 9
            stats = await client.call_tool("database_stats", {})
            assert not stats.isError and stats.structuredContent["total_cases"] == 2671
            case = await client.call_tool("get_ad_case", {"malnummer": "AD 2026:77", "section": "domslut"})
            assert not case.isError and case.structuredContent["original_heading"] == "DOMSLUT"
            last = await client.call_tool("get_forarbete", {"doc_id": "prop/1986/87:100", "offset": 27_781_820})
            assert not last.isError and len(last.structuredContent["fulltext"]) == 1
            print("Adfall passed stdio checks.")


if __name__ == "__main__":
    asyncio.run(check())
