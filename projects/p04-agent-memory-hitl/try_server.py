"""Talk to the MCP server in-process, to see what a client sees.

uv run --package p04-agent-memory-hitl python projects/p04-agent-memory-hitl/try_server.py
"""

import asyncio
import json

from mcp import Client
from mcp_server import server


async def main() -> None:
    # Passing the server object connects in-process (no subprocess). Same protocol as stdio.
    # Entering the `async with` runs the server's lifespan, so the retriever loads here.
    async with Client(server) as client:
        tools = await client.list_tools()
        for tool in tools.tools:
            print(f"tool: {tool.name}")
            print(f"  description: {tool.description}")
            print(f"  input_schema: {json.dumps(tool.input_schema, indent=2)}")
            print(f"  output_schema: {'yes' if tool.output_schema else 'no'}")

        result = await client.call_tool(
            "search_papers", {"query": "vitamin D reduces the risk of fractures", "max_results": 3}
        )
        # Two views of the same answer: text for models, structured for code.
        print("\ncontent[0].text (first 300 chars):", result.content[0].text[:300])  # pyright: ignore[reportAttributeAccessIssue]
        print("\nstructured_content:")
        for paper in result.structured_content["papers"]:  # pyright: ignore[reportOptionalSubscript]
            print(f"  {paper['rank']}. [doc:{paper['doc_id']}] {paper['title']}")

        # Input validation happens in the server, before the function runs.
        bad = await client.call_tool("search_papers", {"query": "x", "max_results": 50})
        print("\nmax_results=50 -> is_error:", bad.is_error)
        print("  ", bad.content[0].text[:200])  # pyright: ignore[reportAttributeAccessIssue]


if __name__ == "__main__":
    asyncio.run(main())
