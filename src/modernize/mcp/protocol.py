"""
MCP Protocol definitions for the Agentic Modernization Framework.

Defines the core types and interfaces for the Model Context Protocol,
enabling standardized tool interoperability between agents and external systems.
"""

from abc import ABC, abstractmethod
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class ToolParameterType(str, Enum):
    """Supported parameter types for tools."""

    STRING = "string"
    INTEGER = "integer"
    NUMBER = "number"
    BOOLEAN = "boolean"
    ARRAY = "array"
    OBJECT = "object"


class ToolParameter(BaseModel):
    """Definition of a tool parameter."""

    name: str = Field(..., description="Parameter name")
    type: ToolParameterType = Field(default=ToolParameterType.STRING)
    description: str = Field(default="")
    required: bool = Field(default=False)
    default: Any | None = None
    enum: list[str] | None = None


class Tool(BaseModel):
    """
    Definition of an MCP tool.

    Tools are actions that agents can invoke to interact with external systems.
    """

    name: str = Field(..., description="Unique tool name")
    description: str = Field(..., description="What the tool does")

    parameters: list[ToolParameter] = Field(default_factory=list)

    # Metadata
    category: str = Field(default="general")
    requires_approval: bool = Field(
        default=False,
        description="Whether this tool requires human approval before execution",
    )
    timeout_seconds: int = Field(default=300, ge=1)

    # JSON Schema for parameters (auto-generated)
    def to_json_schema(self) -> dict[str, Any]:
        """Convert to JSON Schema format for LLM function calling."""
        properties = {}
        required = []

        for param in self.parameters:
            prop: dict[str, Any] = {
                "type": param.type.value,
                "description": param.description,
            }
            if param.enum:
                prop["enum"] = param.enum
            if param.default is not None:
                prop["default"] = param.default

            properties[param.name] = prop

            if param.required:
                required.append(param.name)

        return {
            "type": "object",
            "properties": properties,
            "required": required,
        }


class ToolResult(BaseModel):
    """Result of a tool invocation."""

    success: bool = Field(..., description="Whether the tool succeeded")
    output: Any = Field(default=None, description="Tool output data")
    error: str | None = Field(default=None, description="Error message if failed")

    # Metadata
    tool_name: str = Field(default="")
    duration_ms: int = Field(default=0, ge=0)

    @classmethod
    def success_result(cls, output: Any, tool_name: str = "") -> "ToolResult":
        """Create a successful result."""
        return cls(success=True, output=output, tool_name=tool_name)

    @classmethod
    def error_result(cls, error: str, tool_name: str = "") -> "ToolResult":
        """Create an error result."""
        return cls(success=False, error=error, tool_name=tool_name)


class ResourceType(str, Enum):
    """Types of MCP resources."""

    FILE = "file"
    URL = "url"
    DATABASE = "database"
    API = "api"


class Resource(BaseModel):
    """
    Definition of an MCP resource.

    Resources are data sources that agents can read from.
    """

    uri: str = Field(..., description="Unique resource identifier")
    name: str = Field(..., description="Human-readable name")
    description: str = Field(default="")
    type: ResourceType = Field(default=ResourceType.FILE)

    mime_type: str | None = None
    size_bytes: int | None = None


class MCPServer(ABC):
    """
    Abstract base class for MCP servers.

    MCP servers provide tools and resources to the agent system.
    Each server handles a specific domain (filesystem, LSP, SonarQube, etc.).
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Unique server name."""
        ...

    @property
    @abstractmethod
    def description(self) -> str:
        """Server description."""
        ...

    @abstractmethod
    async def list_tools(self) -> list[Tool]:
        """
        List all available tools from this server.

        Returns:
            List of Tool definitions
        """
        ...

    @abstractmethod
    async def call_tool(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        """
        Invoke a tool with the given arguments.

        Args:
            name: Tool name
            arguments: Tool arguments

        Returns:
            ToolResult with success/failure and output
        """
        ...

    async def list_resources(self) -> list[Resource]:
        """
        List available resources from this server.

        Default implementation returns empty list.

        Returns:
            List of Resource definitions
        """
        return []

    async def read_resource(self, uri: str) -> Any:
        """
        Read a resource by URI.

        Default implementation raises NotImplementedError.

        Args:
            uri: Resource URI

        Returns:
            Resource content
        """
        raise NotImplementedError(f"Server {self.name} does not support reading resources")

    async def initialize(self) -> None:
        """
        Initialize the server.

        Called when the server is first connected.
        Override to perform setup tasks.
        """
        pass

    async def shutdown(self) -> None:
        """
        Shutdown the server gracefully.

        Called when the host is shutting down.
        Override to perform cleanup tasks.
        """
        pass


class MCPMessage(BaseModel):
    """Base class for MCP protocol messages."""

    jsonrpc: str = Field(default="2.0")
    id: int | None = None


class MCPRequest(MCPMessage):
    """MCP JSON-RPC request message."""

    method: str
    params: dict[str, Any] | None = None


class MCPResponse(MCPMessage):
    """MCP JSON-RPC response message."""

    result: Any | None = None
    error: dict[str, Any] | None = None


class MCPNotification(BaseModel):
    """MCP JSON-RPC notification (no response expected)."""

    jsonrpc: str = Field(default="2.0")
    method: str
    params: dict[str, Any] | None = None
