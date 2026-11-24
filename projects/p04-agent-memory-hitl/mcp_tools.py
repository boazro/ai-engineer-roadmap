"""A minimal MCP -> LangChain adapter: each tool the server lists becomes a LangChain tool.

langchain-mcp-adapters does this, but (as of 0.3.2) it requires mcp<2. The mapping is short
enough to write here, and it shows that nothing in the agent is MCP-specific:
    MCP tool name         -> tool.name
    MCP tool description  -> tool.description          (what the model reads)
    MCP inputSchema       -> tool.args_schema          (a JSON Schema dict is accepted as-is)
    calling the tool      -> client.call_tool(...)     (sends tools/call to the server)
"""

from typing import Any

from langchain_core.tools import BaseTool, StructuredTool
from mcp import Client
from mcp_types import TextContent, Tool


def to_langchain_tool(client: Client, tool: Tool) -> BaseTool:
    async def call(**arguments: Any) -> str:
        result = await client.call_tool(tool.name, arguments)
        text = "\n".join(c.text for c in result.content if isinstance(c, TextContent))
        if result.is_error:
            # Returned, not raised: the model sees the error and can retry with fixed arguments.
            return f"Tool error: {text}"
        return text

    return StructuredTool.from_function(
        coroutine=call,  # async only: the agent must be run with ainvoke
        name=tool.name,
        description=tool.description or "",
        args_schema=tool.input_schema,
    )


async def load_tools(client: Client) -> list[BaseTool]:
    listed = await client.list_tools()  # tools/list
    return [to_langchain_tool(client, tool) for tool in listed.tools]
