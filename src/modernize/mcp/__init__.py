"""MCP (Model Context Protocol) module for tool interoperability."""

from modernize.mcp.host import MCPHost
from modernize.mcp.protocol import (
    MCPServer,
    Resource,
    Tool,
    ToolResult,
)

__all__ = [
    "MCPHost",
    "Tool",
    "ToolResult",
    "Resource",
    "MCPServer",
]
