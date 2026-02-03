"""
LangGraph workflow definition for the Agentic Modernization Framework.

Defines the state machine for the modernization process with nodes for:
- Architect (discovery and planning)
- Human review
- Dispatcher (parallel task assignment)
- Developer (code generation)
- Validator (quality assurance)
- Merge (integration)
"""

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph

from modernize.agents import ArchitectAgent, DeveloperAgent, ValidatorAgent
from modernize.config import ModernizationConfig, get_environment_settings
from modernize.orchestration.dispatcher import TaskDispatcher
from modernize.orchestration.worktree import WorktreeManager
from modernize.state.persistence import save_checkpoint
from modernize.state.schema import ModernizationState, TaskStatus, create_initial_state


@dataclass
class ModernizationResult:
    """Result of a modernization workflow run."""

    success: bool
    modules_migrated: int = 0
    modules_failed: int = 0
    error_message: str | None = None
    report_path: Path | None = None


# Node type definitions
NodeOutput = dict[str, Any]


async def architect_node(state: ModernizationState) -> NodeOutput:
    """
    Architect node: Discovery and planning phase.

    Runs the Architect Agent to analyze the codebase and create a migration plan.
    """
    agent = ArchitectAgent()

    try:
        result = await agent.run(state)
        return result
    except Exception as e:
        return {
            "last_error": str(e),
            "error_count": state.error_count + 1,
            "current_step": "architect_failed",
        }


async def human_review_node(state: ModernizationState) -> NodeOutput:
    """
    Human review node: Wait for user approval.

    This is an interrupt point where the workflow pauses for human input.
    """
    # Save checkpoint before waiting
    save_checkpoint(state)

    # Mark as awaiting approval
    return {
        "awaiting_approval": True,
        "current_step": "awaiting_human_review",
    }


async def dispatcher_node(state: ModernizationState) -> NodeOutput:
    """
    Dispatcher node: Assign tasks to developer agents.

    Uses LangGraph's Send mechanism for parallel execution.
    """
    dispatcher = TaskDispatcher(
        max_parallel=state.max_parallel_agents,
    )

    # Find tasks ready for execution
    ready_tasks = dispatcher.get_ready_tasks(state.migration_tasks)

    if not ready_tasks:
        return {"current_step": "no_ready_tasks"}

    # Assign agents to tasks
    assignments = dispatcher.assign_tasks(ready_tasks, state.active_agents)

    # Update task status
    for task in state.migration_tasks:
        if task.id in assignments:
            task.status = TaskStatus.IN_PROGRESS
            task.assigned_agent = assignments[task.id]

    return {
        "migration_tasks": state.migration_tasks,
        "current_step": "tasks_dispatched",
    }


async def developer_node(state: ModernizationState) -> NodeOutput:
    """
    Developer node: Execute modernization on assigned tasks.

    Runs developer agents in parallel on their assigned tasks.
    """
    # Get assigned tasks
    in_progress_tasks = [
        t for t in state.migration_tasks
        if t.status == TaskStatus.IN_PROGRESS
    ]

    if not in_progress_tasks:
        return {"current_step": "no_tasks_in_progress"}

    # Create developer agents for each task
    async def process_task(task):
        agent = DeveloperAgent(
            agent_id=task.assigned_agent or "developer-1",
            worktree_path=task.worktree_path,
        )
        try:
            return await agent.process_task(task, state)
        except Exception:
            return False

    # Run in parallel
    results = await asyncio.gather(
        *[process_task(task) for task in in_progress_tasks],
        return_exceptions=True,
    )

    # Update task statuses
    for task, result in zip(in_progress_tasks, results, strict=False):
        if isinstance(result, Exception):
            task.status = TaskStatus.FAILED
            task.error_message = str(result)
        elif result:
            task.status = TaskStatus.VALIDATING
        else:
            task.status = TaskStatus.FAILED

    return {
        "migration_tasks": state.migration_tasks,
        "current_step": "development_complete",
    }


async def validator_node(state: ModernizationState) -> NodeOutput:
    """
    Validator node: Run quality assurance on completed tasks.
    """
    agent = ValidatorAgent()

    try:
        result = await agent.run(state)
        return result
    except Exception as e:
        return {
            "last_error": str(e),
            "error_count": state.error_count + 1,
            "current_step": "validation_failed",
        }


async def merge_node(state: ModernizationState) -> NodeOutput:
    """
    Merge node: Integrate completed work into main branch.
    """
    worktree_manager = WorktreeManager(state.project_root)

    # Find completed tasks ready to merge
    completed_tasks = [
        t for t in state.migration_tasks
        if t.status == TaskStatus.COMPLETED and t.branch_name
    ]

    merged = []
    for task in completed_tasks:
        try:
            # Merge branch into main
            success = await worktree_manager.merge_branch(
                task.branch_name,
                delete_after=True,
            )
            if success:
                merged.append(task.module_name)
        except Exception:
            pass

    # Update completed modules
    new_completed = state.completed_modules + merged

    return {
        "completed_modules": new_completed,
        "current_step": "merge_complete",
    }


def should_continue_to_dispatcher(
    state: ModernizationState,
) -> Literal["dispatcher", "end"]:
    """Decide whether to continue dispatching or end."""
    # Check if there are pending or in-progress tasks
    pending = [
        t for t in state.migration_tasks
        if t.status in (TaskStatus.PENDING, TaskStatus.IN_PROGRESS, TaskStatus.VALIDATING)
    ]

    if pending:
        return "dispatcher"

    return "end"


def should_retry_or_merge(
    state: ModernizationState,
) -> Literal["developer", "validator", "merge", "end"]:
    """Decide next step after validation."""
    # Check for failed tasks that can retry
    failed_retryable = [
        t for t in state.migration_tasks
        if t.status == TaskStatus.FAILED and t.retry_count < t.max_retries
    ]

    if failed_retryable:
        # Reset to pending for retry
        for task in failed_retryable:
            task.status = TaskStatus.PENDING
        return "developer"

    # Check for tasks that passed validation
    completed = [
        t for t in state.migration_tasks
        if t.status == TaskStatus.COMPLETED
    ]

    if completed:
        return "merge"

    # Check if there are still pending tasks
    pending = [
        t for t in state.migration_tasks
        if t.status == TaskStatus.PENDING
    ]

    if pending:
        return "developer"

    return "end"


def create_modernization_graph() -> StateGraph:
    """
    Create the LangGraph state machine for modernization.

    Graph structure:

    START -> architect -> human_review -> dispatcher
                                              |
                                              v
                         +----------- developer <---------+
                         |               |                |
                         v               v                |
                       merge <------ validator -----------+
                         |               |
                         v               v
                        END            (retry)
    """
    # Create graph with state schema
    graph = StateGraph(ModernizationState)

    # Add nodes
    graph.add_node("architect", architect_node)
    graph.add_node("human_review", human_review_node)
    graph.add_node("dispatcher", dispatcher_node)
    graph.add_node("developer", developer_node)
    graph.add_node("validator", validator_node)
    graph.add_node("merge", merge_node)

    # Set entry point
    graph.set_entry_point("architect")

    # Add edges
    graph.add_edge("architect", "human_review")

    # Human review is an interrupt - after approval, go to dispatcher
    graph.add_edge("human_review", "dispatcher")

    # Dispatcher leads to developer
    graph.add_edge("dispatcher", "developer")

    # Developer leads to validator
    graph.add_edge("developer", "validator")

    # Validator has conditional edges
    graph.add_conditional_edges(
        "validator",
        should_retry_or_merge,
        {
            "developer": "developer",
            "merge": "merge",
            "end": END,
        },
    )

    # Merge loops back to dispatcher or ends
    graph.add_conditional_edges(
        "merge",
        should_continue_to_dispatcher,
        {
            "dispatcher": "dispatcher",
            "end": END,
        },
    )

    return graph


def run_modernization_workflow(
    project_root: Path,
    docs_root: Path | None = None,
    config: ModernizationConfig | None = None,
) -> ModernizationResult:
    """
    Run the complete modernization workflow.

    This is the main entry point called by the CLI.
    """
    # Load configuration
    if config is None:
        config = ModernizationConfig()

    # Load environment settings
    get_environment_settings()

    # Create initial state
    state = create_initial_state(
        project_root=project_root,
        docs_root=docs_root,
        max_parallel_agents=config.parallel_agents,
    )

    # Create and compile graph
    graph = create_modernization_graph()

    # Use memory checkpointer for state persistence
    checkpointer = MemorySaver()

    compiled = graph.compile(
        checkpointer=checkpointer,
        interrupt_before=["human_review"],  # Interrupt for approval
    )

    # Run the workflow
    try:
        # Initial state as dict
        initial_state = state.model_dump()

        # Run until first interrupt (human review)
        config_dict = {"configurable": {"thread_id": "modernization-1"}}

        result_state = None
        for event in compiled.stream(initial_state, config_dict):
            result_state = event

        if result_state is None:
            return ModernizationResult(
                success=False,
                error_message="Workflow did not produce any output",
            )

        # Get final state
        final_state = list(result_state.values())[0] if result_state else {}

        # Count results
        completed = len(final_state.get("completed_modules", []))
        failed = len(final_state.get("failed_modules", []))

        return ModernizationResult(
            success=failed == 0,
            modules_migrated=completed,
            modules_failed=failed,
            report_path=Path(project_root) / ".modernize" / "report.md",
        )

    except Exception as e:
        return ModernizationResult(
            success=False,
            error_message=str(e),
        )


async def run_modernization_workflow_async(
    project_root: Path,
    docs_root: Path | None = None,
    config: ModernizationConfig | None = None,
) -> ModernizationResult:
    """Async version of the workflow runner."""
    return run_modernization_workflow(project_root, docs_root, config)
