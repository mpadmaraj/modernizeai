"""
State persistence for the Agentic Modernization Framework.

Provides checkpoint functionality for resumable workflows,
allowing the modernization process to be stopped and resumed.
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from modernize.state.schema import ModernizationState

# Default checkpoint directory
DEFAULT_CHECKPOINT_DIR = Path.home() / ".modernize" / "checkpoints"


class Checkpoint(BaseModel):
    """Checkpoint data for a modernization workflow."""

    id: str = Field(..., description="Unique checkpoint identifier")
    project_root: Path

    started_at: datetime
    saved_at: datetime

    current_phase: str
    current_step: str
    progress_percent: float = Field(default=0.0, ge=0.0, le=100.0)

    completed_modules: list[str] = Field(default_factory=list)
    failed_modules: list[str] = Field(default_factory=list)

    active_agents: list[str] = Field(default_factory=list)

    # Serialized state
    state_data: dict[str, Any] = Field(default_factory=dict)

    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat(),
            Path: lambda v: str(v),
        }


def get_checkpoint_path(project_root: Path) -> Path:
    """
    Get the checkpoint file path for a project.

    Args:
        project_root: Path to the project root

    Returns:
        Path to the checkpoint file
    """
    # Use project name as checkpoint identifier
    project_name = project_root.name
    checkpoint_dir = DEFAULT_CHECKPOINT_DIR
    checkpoint_dir.mkdir(parents=True, exist_ok=True)

    return checkpoint_dir / f"{project_name}.checkpoint.json"


def save_checkpoint(
    state: ModernizationState,
    checkpoint_dir: Path | None = None,
) -> Path:
    """
    Save a checkpoint of the current workflow state.

    Args:
        state: Current modernization state
        checkpoint_dir: Optional custom checkpoint directory

    Returns:
        Path to the saved checkpoint file
    """
    checkpoint_path = get_checkpoint_path(state.project_root)
    if checkpoint_dir:
        checkpoint_dir.mkdir(parents=True, exist_ok=True)
        checkpoint_path = checkpoint_dir / checkpoint_path.name

    # Calculate progress
    total_tasks = len(state.migration_tasks)
    completed = len(state.completed_modules)
    progress = (completed / total_tasks * 100) if total_tasks > 0 else 0.0

    # Create checkpoint
    checkpoint = Checkpoint(
        id=f"{state.project_root.name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
        project_root=state.project_root,
        started_at=state.workflow_started_at or datetime.now(),
        saved_at=datetime.now(),
        current_phase=f"Phase {state.current_phase}/{state.total_phases}",
        current_step=state.current_step,
        progress_percent=progress,
        completed_modules=state.completed_modules,
        failed_modules=state.failed_modules,
        active_agents=list(state.active_agents.keys()),
        state_data=_serialize_state(state),
    )

    # Save to file
    with open(checkpoint_path, "w", encoding="utf-8") as f:
        json.dump(checkpoint.model_dump(mode="json"), f, indent=2, default=str)

    return checkpoint_path


def load_checkpoint(
    project_root: Path | None = None,
    checkpoint_path: Path | None = None,
) -> Checkpoint | None:
    """
    Load a checkpoint from disk.

    Args:
        project_root: Path to the project (to find checkpoint)
        checkpoint_path: Direct path to checkpoint file

    Returns:
        Checkpoint if found, None otherwise
    """
    if checkpoint_path is None:
        if project_root is None:
            # Try to find most recent checkpoint
            if not DEFAULT_CHECKPOINT_DIR.exists():
                return None

            checkpoints = list(DEFAULT_CHECKPOINT_DIR.glob("*.checkpoint.json"))
            if not checkpoints:
                return None

            # Get most recent
            checkpoint_path = max(checkpoints, key=lambda p: p.stat().st_mtime)
        else:
            checkpoint_path = get_checkpoint_path(project_root)

    if not checkpoint_path.exists():
        return None

    with open(checkpoint_path, encoding="utf-8") as f:
        data = json.load(f)

    return Checkpoint(**data)


def restore_state(checkpoint: Checkpoint) -> ModernizationState:
    """
    Restore a ModernizationState from a checkpoint.

    Args:
        checkpoint: Checkpoint to restore from

    Returns:
        Restored ModernizationState
    """
    return _deserialize_state(checkpoint.state_data)


def delete_checkpoint(project_root: Path) -> bool:
    """
    Delete a checkpoint for a project.

    Args:
        project_root: Path to the project

    Returns:
        True if deleted, False if not found
    """
    checkpoint_path = get_checkpoint_path(project_root)

    if checkpoint_path.exists():
        checkpoint_path.unlink()
        return True

    return False


def list_checkpoints() -> list[Checkpoint]:
    """
    List all available checkpoints.

    Returns:
        List of Checkpoint objects
    """
    if not DEFAULT_CHECKPOINT_DIR.exists():
        return []

    checkpoints = []
    for path in DEFAULT_CHECKPOINT_DIR.glob("*.checkpoint.json"):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            checkpoints.append(Checkpoint(**data))
        except Exception:
            # Skip invalid checkpoints
            continue

    # Sort by saved_at descending
    checkpoints.sort(key=lambda c: c.saved_at, reverse=True)

    return checkpoints


def _serialize_state(state: ModernizationState) -> dict[str, Any]:
    """Serialize state to a JSON-compatible dictionary."""
    data = state.model_dump(mode="json", exclude={"messages"})

    # Handle Path objects
    for key in ["project_root", "docs_root", "output_dir"]:
        if data.get(key):
            data[key] = str(data[key])

    # Handle nested paths in tasks
    for task in data.get("migration_tasks", []):
        for path_key in ["module_path", "worktree_path"]:
            if task.get(path_key):
                task[path_key] = str(task[path_key])

    return data


def _deserialize_state(data: dict[str, Any]) -> ModernizationState:
    """Deserialize state from a dictionary."""
    # Convert path strings back to Path objects
    for key in ["project_root", "docs_root", "output_dir"]:
        if data.get(key):
            data[key] = Path(data[key])

    # Handle nested paths
    for task in data.get("migration_tasks", []):
        for path_key in ["module_path", "worktree_path"]:
            if task.get(path_key):
                task[path_key] = Path(task[path_key])

    # Remove messages since they can't be easily serialized
    data.pop("messages", None)

    return ModernizationState(**data)
