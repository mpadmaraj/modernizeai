"""
Git Worktree Manager for parallel agent execution.

Manages Git worktrees to enable multiple agents to work on
different branches simultaneously without file conflicts.
"""

import asyncio
import contextlib
import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class WorktreeInfo:
    """Information about a git worktree."""

    path: Path
    branch: str
    commit: str
    is_main: bool = False


class WorktreeManager:
    """
    Manages Git worktrees for parallel development.

    Each developer agent gets its own worktree on a separate branch,
    allowing parallel work without conflicts.

    Usage:
        manager = WorktreeManager(repo_root)
        worktree = await manager.create_worktree("feature/task-123")
        # ... agent works in worktree.path ...
        await manager.merge_branch("feature/task-123")
        await manager.remove_worktree(worktree.path)
    """

    WORKTREE_DIR = ".worktrees"

    def __init__(
        self,
        repo_root: Path,
        base_branch: str = "main",
    ) -> None:
        """
        Initialize the worktree manager.

        Args:
            repo_root: Path to the git repository root
            base_branch: Base branch to create worktrees from
        """
        self.repo_root = Path(repo_root)
        self.base_branch = base_branch
        self._worktree_base = self.repo_root / self.WORKTREE_DIR

    async def initialize(self) -> None:
        """Initialize the worktree directory."""
        self._worktree_base.mkdir(parents=True, exist_ok=True)

    async def list_worktrees(self) -> list[WorktreeInfo]:
        """
        List all existing worktrees.

        Returns:
            List of WorktreeInfo objects
        """
        result = await self._run_git(["worktree", "list", "--porcelain"])

        worktrees = []
        current: dict = {}

        for line in result.stdout.split("\n"):
            if line.startswith("worktree "):
                current["path"] = Path(line[9:])
            elif line.startswith("branch "):
                current["branch"] = line[7:].replace("refs/heads/", "")
            elif line.startswith("HEAD "):
                current["commit"] = line[5:]
            elif line == "" and current:
                worktrees.append(WorktreeInfo(
                    path=current.get("path", Path(".")),
                    branch=current.get("branch", ""),
                    commit=current.get("commit", ""),
                    is_main=current.get("path") == self.repo_root,
                ))
                current = {}

        return worktrees

    async def create_worktree(
        self,
        branch_name: str,
        task_id: str | None = None,
    ) -> WorktreeInfo:
        """
        Create a new worktree for a branch.

        If the branch doesn't exist, it will be created from base_branch.

        Args:
            branch_name: Name for the branch
            task_id: Optional task ID for naming the worktree directory

        Returns:
            WorktreeInfo for the created worktree
        """
        # Determine worktree path
        worktree_name = task_id or branch_name.replace("/", "-")
        worktree_path = self._worktree_base / worktree_name

        # Check if branch exists
        branch_exists = await self._branch_exists(branch_name)

        if branch_exists:
            # Add worktree for existing branch
            await self._run_git([
                "worktree", "add",
                str(worktree_path),
                branch_name,
            ])
        else:
            # Create new branch and worktree
            await self._run_git([
                "worktree", "add",
                "-b", branch_name,
                str(worktree_path),
                self.base_branch,
            ])

        # Get commit info
        result = await self._run_git(
            ["rev-parse", "HEAD"],
            cwd=worktree_path,
        )

        logger.info(f"Created worktree at {worktree_path} on branch {branch_name}")

        return WorktreeInfo(
            path=worktree_path,
            branch=branch_name,
            commit=result.stdout.strip(),
        )

    async def remove_worktree(
        self,
        worktree_path: Path,
        force: bool = False,
    ) -> bool:
        """
        Remove a worktree.

        Args:
            worktree_path: Path to the worktree
            force: Force removal even if there are uncommitted changes

        Returns:
            True if successful
        """
        try:
            cmd = ["worktree", "remove"]
            if force:
                cmd.append("--force")
            cmd.append(str(worktree_path))

            await self._run_git(cmd)
            logger.info(f"Removed worktree at {worktree_path}")
            return True
        except subprocess.CalledProcessError:
            return False

    async def merge_branch(
        self,
        branch_name: str,
        target_branch: str | None = None,
        delete_after: bool = False,
    ) -> bool:
        """
        Merge a branch into the target branch.

        Args:
            branch_name: Branch to merge
            target_branch: Target branch (defaults to base_branch)
            delete_after: Delete the branch after merging

        Returns:
            True if merge was successful
        """
        target = target_branch or self.base_branch

        try:
            # Checkout target branch
            await self._run_git(["checkout", target])

            # Merge the branch
            await self._run_git(["merge", "--no-ff", branch_name])

            logger.info(f"Merged {branch_name} into {target}")

            # Delete branch if requested
            if delete_after:
                await self._run_git(["branch", "-d", branch_name])
                logger.info(f"Deleted branch {branch_name}")

            return True

        except subprocess.CalledProcessError as e:
            logger.error(f"Merge failed: {e}")

            # Abort merge on failure
            with contextlib.suppress(subprocess.CalledProcessError):
                await self._run_git(["merge", "--abort"])

            return False

    async def commit_changes(
        self,
        worktree_path: Path,
        message: str,
        add_all: bool = True,
    ) -> str | None:
        """
        Commit changes in a worktree.

        Args:
            worktree_path: Path to the worktree
            message: Commit message
            add_all: Whether to add all changes

        Returns:
            Commit hash if successful, None otherwise
        """
        try:
            if add_all:
                await self._run_git(["add", "-A"], cwd=worktree_path)

            await self._run_git(
                ["commit", "-m", message],
                cwd=worktree_path,
            )

            result = await self._run_git(
                ["rev-parse", "HEAD"],
                cwd=worktree_path,
            )

            return result.stdout.strip()

        except subprocess.CalledProcessError:
            return None

    async def has_uncommitted_changes(self, worktree_path: Path) -> bool:
        """Check if a worktree has uncommitted changes."""
        try:
            result = await self._run_git(
                ["status", "--porcelain"],
                cwd=worktree_path,
            )
            return bool(result.stdout.strip())
        except subprocess.CalledProcessError:
            return False

    async def get_current_branch(self, worktree_path: Path) -> str | None:
        """Get the current branch of a worktree."""
        try:
            result = await self._run_git(
                ["rev-parse", "--abbrev-ref", "HEAD"],
                cwd=worktree_path,
            )
            return result.stdout.strip()
        except subprocess.CalledProcessError:
            return None

    async def _branch_exists(self, branch_name: str) -> bool:
        """Check if a branch exists."""
        try:
            await self._run_git(["rev-parse", "--verify", branch_name])
            return True
        except subprocess.CalledProcessError:
            return False

    async def _run_git(
        self,
        args: list[str],
        cwd: Path | None = None,
    ) -> subprocess.CompletedProcess:
        """
        Run a git command.

        Args:
            args: Git command arguments
            cwd: Working directory (defaults to repo_root)

        Returns:
            CompletedProcess result
        """
        cmd = ["git"] + args
        work_dir = cwd or self.repo_root

        process = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=str(work_dir),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        stdout, stderr = await process.communicate()

        if process.returncode != 0:
            raise subprocess.CalledProcessError(
                process.returncode,
                cmd,
                stdout.decode(),
                stderr.decode(),
            )

        return subprocess.CompletedProcess(
            cmd,
            process.returncode,
            stdout.decode(),
            stderr.decode(),
        )

    async def cleanup_all_worktrees(self) -> int:
        """
        Remove all managed worktrees.

        Returns:
            Number of worktrees removed
        """
        worktrees = await self.list_worktrees()
        removed = 0

        for wt in worktrees:
            if not wt.is_main and wt.path.is_relative_to(self._worktree_base):
                if await self.remove_worktree(wt.path, force=True):
                    removed += 1

        logger.info(f"Cleaned up {removed} worktrees")
        return removed
