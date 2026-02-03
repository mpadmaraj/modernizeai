"""
MCP Host for managing connections to tool servers.

The MCP Host acts as the central hub for agent-tool communication,
managing multiple MCP servers and routing tool calls.
"""

import asyncio
import logging
from typing import Any

from modernize.mcp.protocol import MCPServer, Resource, Tool, ToolResult

logger = logging.getLogger(__name__)


class MCPHost:
    """
    Central host for MCP server connections.

    Features:
    - Dynamic server registration
    - Tool discovery and routing
    - Resource aggregation
    - Connection lifecycle management
    """

    def __init__(self) -> None:
        self._servers: dict[str, MCPServer] = {}
        self._tool_registry: dict[str, str] = {}  # tool_name -> server_name
        self._initialized = False

    @property
    def server_count(self) -> int:
        """Number of registered servers."""
        return len(self._servers)

    @property
    def tool_count(self) -> int:
        """Number of available tools."""
        return len(self._tool_registry)

    async def register_server(self, server: MCPServer) -> None:
        """
        Register an MCP server with the host.

        Args:
            server: MCPServer instance to register

        Raises:
            ValueError: If a server with the same name is already registered
        """
        if server.name in self._servers:
            raise ValueError(f"Server '{server.name}' is already registered")

        logger.info(f"Registering MCP server: {server.name}")

        # Initialize the server
        await server.initialize()

        # Register the server
        self._servers[server.name] = server

        # Discover and register tools
        tools = await server.list_tools()
        for tool in tools:
            if tool.name in self._tool_registry:
                logger.warning(
                    f"Tool '{tool.name}' from {server.name} conflicts with "
                    f"existing tool from {self._tool_registry[tool.name]}"
                )
            else:
                self._tool_registry[tool.name] = server.name
                logger.debug(f"Registered tool: {tool.name} from {server.name}")

        logger.info(
            f"Server {server.name} registered with {len(tools)} tools"
        )

    async def unregister_server(self, name: str) -> None:
        """
        Unregister an MCP server.

        Args:
            name: Server name to unregister
        """
        if name not in self._servers:
            logger.warning(f"Server '{name}' is not registered")
            return

        server = self._servers[name]

        # Remove tools
        tools_to_remove = [
            tool for tool, srv in self._tool_registry.items()
            if srv == name
        ]
        for tool in tools_to_remove:
            del self._tool_registry[tool]

        # Shutdown and remove server
        await server.shutdown()
        del self._servers[name]

        logger.info(f"Unregistered server: {name}")

    async def list_all_tools(self) -> list[Tool]:
        """
        List all available tools from all servers.

        Returns:
            Aggregated list of Tool definitions
        """
        all_tools: list[Tool] = []

        for server in self._servers.values():
            tools = await server.list_tools()
            all_tools.extend(tools)

        return all_tools

    async def list_tools_by_category(self, category: str) -> list[Tool]:
        """
        List tools filtered by category.

        Args:
            category: Category to filter by

        Returns:
            List of matching tools
        """
        all_tools = await self.list_all_tools()
        return [t for t in all_tools if t.category == category]

    async def get_tool(self, name: str) -> Tool | None:
        """
        Get a specific tool by name.

        Args:
            name: Tool name

        Returns:
            Tool definition if found, None otherwise
        """
        server_name = self._tool_registry.get(name)
        if not server_name:
            return None

        server = self._servers[server_name]
        tools = await server.list_tools()

        for tool in tools:
            if tool.name == name:
                return tool

        return None

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
    ) -> ToolResult:
        """
        Invoke a tool by name.

        Args:
            name: Tool name
            arguments: Tool arguments

        Returns:
            ToolResult with success/failure and output
        """
        server_name = self._tool_registry.get(name)

        if not server_name:
            return ToolResult.error_result(
                f"Tool '{name}' not found",
                tool_name=name,
            )

        server = self._servers[server_name]

        try:
            logger.debug(f"Calling tool {name} on server {server_name}")
            result = await server.call_tool(name, arguments)
            result.tool_name = name
            return result
        except Exception as e:
            logger.error(f"Tool call failed: {name} - {e}")
            return ToolResult.error_result(str(e), tool_name=name)

    async def list_all_resources(self) -> list[Resource]:
        """
        List all available resources from all servers.

        Returns:
            Aggregated list of Resource definitions
        """
        all_resources: list[Resource] = []

        for server in self._servers.values():
            resources = await server.list_resources()
            all_resources.extend(resources)

        return all_resources

    async def read_resource(self, uri: str) -> Any:
        """
        Read a resource by URI.

        Finds the appropriate server and delegates the read.

        Args:
            uri: Resource URI

        Returns:
            Resource content

        Raises:
            ValueError: If no server can handle the URI
        """
        # Try each server until one can handle the URI
        for server in self._servers.values():
            resources = await server.list_resources()
            for resource in resources:
                if resource.uri == uri:
                    return await server.read_resource(uri)

        raise ValueError(f"No server can handle resource URI: {uri}")

    def get_server(self, name: str) -> MCPServer | None:
        """
        Get a registered server by name.

        Args:
            name: Server name

        Returns:
            MCPServer if found, None otherwise
        """
        return self._servers.get(name)

    async def initialize_all(self) -> None:
        """Initialize all registered servers."""
        if self._initialized:
            return

        for server in self._servers.values():
            await server.initialize()

        self._initialized = True

    async def shutdown_all(self) -> None:
        """Shutdown all registered servers gracefully."""
        for name, server in list(self._servers.items()):
            try:
                await server.shutdown()
                logger.info(f"Server {name} shut down successfully")
            except Exception as e:
                logger.error(f"Error shutting down server {name}: {e}")

        self._servers.clear()
        self._tool_registry.clear()
        self._initialized = False

    def get_tools_for_llm(self) -> list[dict[str, Any]]:
        """
        Get tool definitions in LLM function-calling format.

        Returns:
            List of tool definitions compatible with OpenAI/Anthropic format
        """
        tools = asyncio.get_event_loop().run_until_complete(self.list_all_tools())

        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.to_json_schema(),
                },
            }
            for tool in tools
        ]

    async def __aenter__(self) -> "MCPHost":
        """Async context manager entry."""
        await self.initialize_all()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Async context manager exit."""
        await self.shutdown_all()
