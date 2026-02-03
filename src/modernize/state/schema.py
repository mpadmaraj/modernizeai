"""
State schema for the Agentic Modernization Framework.

Defines the global state structure used by LangGraph for managing
the modernization workflow across multiple agents.
"""

from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Annotated, Any

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field


class TaskStatus(str, Enum):
    """Status of a migration task."""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    VALIDATING = "validating"
    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"
    SKIPPED = "skipped"


class TaskPriority(str, Enum):
    """Priority level for migration tasks."""

    CRITICAL = "critical"  # Core infrastructure
    HIGH = "high"          # Shared libraries
    MEDIUM = "medium"      # Business services
    LOW = "low"            # UI/Frontend


class MigrationTask(BaseModel):
    """A single migration task for a module."""

    id: str = Field(..., description="Unique task identifier")
    module_name: str = Field(..., description="Name of the module to migrate")
    module_path: Path = Field(..., description="Path to the module in the codebase")

    status: TaskStatus = Field(default=TaskStatus.PENDING)
    priority: TaskPriority = Field(default=TaskPriority.MEDIUM)
    phase: int = Field(default=1, ge=1, description="Migration phase number")

    dependencies: list[str] = Field(
        default_factory=list,
        description="Task IDs that must complete before this task",
    )

    assigned_agent: str | None = Field(
        default=None,
        description="ID of the agent assigned to this task",
    )
    worktree_path: Path | None = Field(
        default=None,
        description="Git worktree path for this task",
    )
    branch_name: str | None = Field(
        default=None,
        description="Git branch name for this task",
    )

    description: str = Field(default="", description="Task description")
    target_architecture: str | None = Field(
        default=None,
        description="Target architecture for this module",
    )

    started_at: datetime | None = None
    completed_at: datetime | None = None
    error_message: str | None = None
    retry_count: int = Field(default=0, ge=0)
    max_retries: int = Field(default=3, ge=0)

    # Validation results
    tests_passed: bool = False
    sonar_passed: bool = False
    owasp_passed: bool = False

    # Metrics
    lines_of_code: int = 0
    test_coverage: float = 0.0
    complexity_score: float = 0.0


class AgentInfo(BaseModel):
    """Information about an active agent."""

    id: str = Field(..., description="Unique agent identifier")
    agent_type: str = Field(
        ...,
        description="Type of agent: architect, developer, validator",
    )

    status: str = Field(default="idle")
    current_task_id: str | None = None
    worktree_path: Path | None = None

    started_at: datetime | None = None
    completed_tasks: int = Field(default=0, ge=0)
    failed_tasks: int = Field(default=0, ge=0)

    # Token usage tracking
    tokens_used: int = Field(default=0, ge=0)
    estimated_cost: float = Field(default=0.0, ge=0.0)


class TechStackInfo(BaseModel):
    """Detected technology stack information."""

    primary_language: str = Field(default="unknown")
    language_version: str | None = None

    frameworks: list[str] = Field(default_factory=list)
    build_tools: list[str] = Field(default_factory=list)
    databases: list[str] = Field(default_factory=list)

    architecture_patterns: list[str] = Field(default_factory=list)
    test_frameworks: list[str] = Field(default_factory=list)

    manifest_files: list[Path] = Field(default_factory=list)


class AnalysisResult(BaseModel):
    """Result of the architect's analysis."""

    tech_stack: TechStackInfo = Field(default_factory=TechStackInfo)
    total_modules: int = 0
    total_files: int = 0
    total_lines: int = 0

    health_score: float = Field(default=0.0, ge=0.0, le=100.0)
    risk_assessment: str = ""

    report: str = Field(default="", description="Full analysis report in Markdown")
    diagrams: dict[str, str] = Field(
        default_factory=dict,
        description="Mermaid diagram name -> content",
    )


class ModernizationState(BaseModel):
    """
    Global state for the modernization workflow.

    This is the shared memory for all agents in the LangGraph workflow.
    """

    # Project paths
    project_root: Path
    docs_root: Path | None = None
    output_dir: Path = Field(default=Path(".modernize"))

    # Discovery results
    tech_stack: TechStackInfo = Field(default_factory=TechStackInfo)
    dependency_graph_data: dict[str, Any] = Field(
        default_factory=dict,
        description="Serialized NetworkX graph data",
    )
    analysis_result: AnalysisResult | None = None

    # Migration plan
    migration_tasks: list[MigrationTask] = Field(default_factory=list)
    current_phase: int = Field(default=0, ge=0)
    total_phases: int = Field(default=0, ge=0)

    # Progress tracking
    completed_modules: list[str] = Field(default_factory=list)
    failed_modules: list[str] = Field(default_factory=list)
    skipped_modules: list[str] = Field(default_factory=list)

    # Agent management
    active_agents: dict[str, AgentInfo] = Field(default_factory=dict)
    max_parallel_agents: int = Field(default=2, ge=1, le=8)

    # Chat history (with LangGraph message accumulation)
    messages: Annotated[list[BaseMessage], add_messages] = Field(default_factory=list)

    # Human-in-the-loop
    awaiting_approval: bool = False
    approval_prompt: str = ""
    user_feedback: str | None = None

    # Workflow control
    workflow_started_at: datetime | None = None
    workflow_completed_at: datetime | None = None
    current_step: str = Field(default="init")
    should_stop: bool = False

    # Error handling
    last_error: str | None = None
    error_count: int = Field(default=0, ge=0)

    # Metrics
    total_tokens_used: int = Field(default=0, ge=0)
    estimated_total_cost: float = Field(default=0.0, ge=0.0)

    class Config:
        arbitrary_types_allowed = True


def create_initial_state(
    project_root: Path,
    docs_root: Path | None = None,
    output_dir: Path | None = None,
    max_parallel_agents: int = 2,
) -> ModernizationState:
    """
    Create an initial state for a new modernization workflow.

    Args:
        project_root: Path to the legacy codebase
        docs_root: Optional path to documentation
        output_dir: Optional output directory for reports
        max_parallel_agents: Maximum parallel developer agents

    Returns:
        Initialized ModernizationState
    """
    return ModernizationState(
        project_root=Path(project_root),
        docs_root=Path(docs_root) if docs_root else None,
        output_dir=Path(output_dir) if output_dir else Path(project_root) / ".modernize",
        max_parallel_agents=max_parallel_agents,
        workflow_started_at=datetime.now(),
    )


# Type alias for LangGraph state updates
StateUpdate = dict[str, Any]
