"""Phase 0 smoke test: the MCP server module imports and the ping tool works."""


def test_ping_tool_registered():
    from daw_mcp.server import mcp

    # FastMCP stores registered tools; confirm `ping` is one of them.
    import asyncio

    tools = asyncio.run(mcp.list_tools())
    names = {t.name for t in tools}
    assert "ping" in names


def test_ping_returns_pong():
    from daw_mcp.server import ping

    assert ping() == "pong from daw-mcp"
