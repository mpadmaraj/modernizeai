"""
Base Agent class for the Agentic Modernization Framework.

Provides common functionality for all agents including:
- Tool calling interface
- State access
- LLM interaction
- Logging and tracing
"""

import logging
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, TypeVar

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel

from modernize.config import ModernizationConfig
from modernize.mcp import MCPHost, ToolResult
from modernize.state.schema import AgentInfo, ModernizationState, StateUpdate

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class BaseAgent(ABC):
    """
    Abstract base class for all agents.

    Each agent type (Architect, Developer, Validator) extends this class
    and implements specific behavior for their domain.
    """

    def __init__(
        self,
        agent_id: str,
        mcp_host: MCPHost | None = None,
        config: ModernizationConfig | None = None,
    ) -> None:
        """
        Initialize the agent.

        Args:
            agent_id: Unique identifier for this agent instance
            mcp_host: MCP host for tool access
            config: Modernization configuration
        """
        self.agent_id = agent_id
        self.mcp_host = mcp_host
        self.config = config or ModernizationConfig()

        self._llm = None
        self._messages: list[BaseMessage] = []
        self._started_at: datetime | None = None
        self._tokens_used = 0
        self._tool_calls = 0

    @property
    @abstractmethod
    def agent_type(self) -> str:
        """Return the agent type identifier."""
        ...

    @property
    @abstractmethod
    def system_prompt(self) -> str:
        """Return the system prompt for this agent."""
        ...

    @property
    def llm(self):
        """Get or create the LLM instance."""
        if self._llm is None:
            self._llm = self._create_llm()
        return self._llm

    def _create_llm(self):
        """Create the LLM based on configuration."""
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=self.config.llm.model,
            temperature=self.config.llm.temperature,
            max_tokens=self.config.llm.max_tokens,
            api_key=self.config.llm.api_key,
        )

    def get_agent_info(self) -> AgentInfo:
        """Get current agent info for state tracking."""
        return AgentInfo(
            id=self.agent_id,
            agent_type=self.agent_type,
            status="active",
            started_at=self._started_at,
            tokens_used=self._tokens_used,
        )

    async def call_tool(
        self,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> ToolResult:
        """
        Call a tool via the MCP host.

        Args:
            tool_name: Name of the tool to call
            arguments: Tool arguments

        Returns:
            ToolResult with success/failure and output
        """
        if not self.mcp_host:
            return ToolResult.error_result("No MCP host configured")

        logger.info(f"[{self.agent_id}] Calling tool: {tool_name}")
        self._tool_calls += 1

        result = await self.mcp_host.call_tool(tool_name, arguments)

        if result.success:
            logger.debug(f"[{self.agent_id}] Tool {tool_name} succeeded")
        else:
            logger.warning(f"[{self.agent_id}] Tool {tool_name} failed: {result.error}")

        return result

    async def read_file(self, path: str) -> str | None:
        """Convenience method to read a file."""
        result = await self.call_tool("read_file", {"path": path})
        if result.success:
            return result.output.get("content")
        return None

    async def write_file(self, path: str, content: str) -> bool:
        """Convenience method to write a file."""
        result = await self.call_tool("write_file", {
            "path": path,
            "content": content,
        })
        return result.success

    async def search_files(self, directory: str, pattern: str) -> list[str]:
        """Convenience method to search for files."""
        result = await self.call_tool("search_files", {
            "directory": directory,
            "pattern": pattern,
        })
        if result.success:
            return result.output.get("matches", [])
        return []

    async def grep_search(
        self,
        directory: str,
        query: str,
        file_pattern: str | None = None,
    ) -> list[dict[str, Any]]:
        """Convenience method for grep search."""
        result = await self.call_tool("grep_search", {
            "directory": directory,
            "query": query,
            "file_pattern": file_pattern,
        })
        if result.success:
            return result.output.get("matches", [])
        return []

    async def invoke_llm(
        self,
        prompt: str,
        context: str | None = None,
    ) -> str:
        """
        Invoke the LLM with a prompt.

        Args:
            prompt: User prompt
            context: Optional additional context

        Returns:
            LLM response text
        """
        messages = [SystemMessage(content=self.system_prompt)]

        if context:
            messages.append(HumanMessage(content=f"Context:\n{context}"))

        messages.append(HumanMessage(content=prompt))

        response = await self.llm.ainvoke(messages)

        # Track tokens (approximate)
        self._tokens_used += len(prompt.split()) + len(response.content.split())

        return response.content

    async def invoke_llm_structured(
        self,
        prompt: str,
        output_schema: type[T],
        context: str | None = None,
    ) -> T:
        """
        Invoke the LLM and parse response into a structured object.

        Args:
            prompt: User prompt
            output_schema: Pydantic model for output
            context: Optional additional context

        Returns:
            Parsed response as the specified type
        """
        # Add schema instructions to prompt
        schema_prompt = f"""
{prompt}

Please respond with a JSON object matching this schema:
{output_schema.model_json_schema()}
"""

        response = await self.invoke_llm(schema_prompt, context)

        # Parse JSON from response
        import json
        import re

        # Extract JSON from markdown code blocks if present
        json_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", response)
        json_str = json_match.group(1) if json_match else response

        data = json.loads(json_str)
        return output_schema(**data)

    def add_message(self, message: BaseMessage) -> None:
        """Add a message to the conversation history."""
        self._messages.append(message)

    def get_messages(self) -> list[BaseMessage]:
        """Get the conversation history."""
        return list(self._messages)

    def clear_messages(self) -> None:
        """Clear the conversation history."""
        self._messages.clear()

    @abstractmethod
    async def run(self, state: ModernizationState) -> StateUpdate:
        """
        Run the agent's main logic.

        Args:
            state: Current modernization state

        Returns:
            State updates to apply
        """
        ...

    async def start(self) -> None:
        """Initialize the agent for a new session."""
        self._started_at = datetime.now()
        self._tokens_used = 0
        self._tool_calls = 0
        self._messages.clear()

        logger.info(f"[{self.agent_id}] Agent started")

    async def stop(self) -> None:
        """Clean up the agent session."""
        duration = None
        if self._started_at:
            duration = (datetime.now() - self._started_at).total_seconds()

        logger.info(
            f"[{self.agent_id}] Agent stopped. "
            f"Duration: {duration:.1f}s, "
            f"Tokens: {self._tokens_used}, "
            f"Tool calls: {self._tool_calls}"
        )

    async def __aenter__(self) -> "BaseAgent":
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.stop()
