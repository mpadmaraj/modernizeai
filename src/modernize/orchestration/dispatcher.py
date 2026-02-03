"""
Task Dispatcher for parallel agent assignment.

Manages the assignment of migration tasks to developer agents,
considering dependencies and available agents.
"""


from modernize.state.schema import AgentInfo, MigrationTask, TaskStatus


class TaskDispatcher:
    """
    Dispatcher for assigning tasks to agents.

    Responsibilities:
    - Track available agents
    - Identify ready tasks (dependencies satisfied)
    - Assign tasks optimally
    - Handle agent failures
    """

    def __init__(
        self,
        max_parallel: int = 2,
    ) -> None:
        """
        Initialize the dispatcher.

        Args:
            max_parallel: Maximum number of parallel agents
        """
        self.max_parallel = max_parallel
        self._active_assignments: dict[str, str] = {}  # task_id -> agent_id

    def get_ready_tasks(
        self,
        tasks: list[MigrationTask],
    ) -> list[MigrationTask]:
        """
        Get tasks that are ready to be worked on.

        A task is ready if:
        - Status is PENDING
        - All dependencies are COMPLETED

        Args:
            tasks: All migration tasks

        Returns:
            List of ready tasks, sorted by priority
        """
        # Build set of completed task IDs
        completed_ids = {
            t.id for t in tasks
            if t.status == TaskStatus.COMPLETED
        }

        ready = []
        for task in tasks:
            if task.status != TaskStatus.PENDING:
                continue

            # Check if all dependencies are complete
            deps_satisfied = all(
                dep_id in completed_ids
                for dep_id in task.dependencies
            )

            if deps_satisfied:
                ready.append(task)

        # Sort by priority (critical first)
        priority_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        ready.sort(key=lambda t: priority_order.get(t.priority.value, 2))

        return ready

    def get_available_agent_slots(
        self,
        active_agents: dict[str, AgentInfo],
    ) -> int:
        """
        Get the number of available agent slots.

        Args:
            active_agents: Currently active agents

        Returns:
            Number of available slots
        """
        busy_count = sum(
            1 for agent in active_agents.values()
            if agent.status == "working"
        )
        return max(0, self.max_parallel - busy_count)

    def assign_tasks(
        self,
        ready_tasks: list[MigrationTask],
        active_agents: dict[str, AgentInfo],
    ) -> dict[str, str]:
        """
        Assign ready tasks to available agents.

        Args:
            ready_tasks: Tasks ready for assignment
            active_agents: Currently active agents

        Returns:
            Mapping of task_id -> agent_id
        """
        assignments: dict[str, str] = {}

        available_slots = self.get_available_agent_slots(active_agents)

        # Find or create agents
        agent_ids = self._get_available_agents(active_agents, available_slots)

        # Assign tasks to agents
        for task, agent_id in zip(ready_tasks[:available_slots], agent_ids, strict=False):
            assignments[task.id] = agent_id
            self._active_assignments[task.id] = agent_id

        return assignments

    def _get_available_agents(
        self,
        active_agents: dict[str, AgentInfo],
        count: int,
    ) -> list[str]:
        """Get or create available agent IDs."""
        available = []

        # Check existing agents
        for agent_id, agent in active_agents.items():
            if agent.status != "working":
                available.append(agent_id)
            if len(available) >= count:
                break

        # Create new agent IDs if needed
        existing_count = len(active_agents)
        while len(available) < count:
            existing_count += 1
            new_id = f"developer-{existing_count}"
            available.append(new_id)

        return available[:count]

    def release_task(self, task_id: str) -> str | None:
        """
        Release a task assignment.

        Args:
            task_id: ID of the task to release

        Returns:
            The agent ID that was released, or None
        """
        return self._active_assignments.pop(task_id, None)

    def get_assigned_agent(self, task_id: str) -> str | None:
        """Get the agent assigned to a task."""
        return self._active_assignments.get(task_id)

    def get_agent_tasks(self, agent_id: str) -> list[str]:
        """Get all tasks assigned to an agent."""
        return [
            task_id for task_id, aid in self._active_assignments.items()
            if aid == agent_id
        ]

    def clear_assignments(self) -> None:
        """Clear all task assignments."""
        self._active_assignments.clear()


class BatchDispatcher(TaskDispatcher):
    """
    Extended dispatcher with batch processing support.

    For use with LangGraph's Send mechanism for parallel execution.
    """

    def create_batch(
        self,
        tasks: list[MigrationTask],
        active_agents: dict[str, AgentInfo],
    ) -> list[dict]:
        """
        Create a batch of task assignments for parallel processing.

        Returns a list of dicts that can be used with LangGraph Send.

        Args:
            tasks: All migration tasks
            active_agents: Currently active agents

        Returns:
            List of batch items with task and agent info
        """
        ready_tasks = self.get_ready_tasks(tasks)
        assignments = self.assign_tasks(ready_tasks, active_agents)

        batch = []
        for task in ready_tasks:
            if task.id in assignments:
                batch.append({
                    "task": task,
                    "agent_id": assignments[task.id],
                })

        return batch

    def process_batch_results(
        self,
        results: list[dict],
        tasks: list[MigrationTask],
    ) -> list[MigrationTask]:
        """
        Process results from a parallel batch.

        Updates task statuses based on results.

        Args:
            results: List of result dicts with task_id and success
            tasks: Original task list

        Returns:
            Updated task list
        """
        result_map = {r["task_id"]: r for r in results}

        for task in tasks:
            if task.id in result_map:
                result = result_map[task.id]

                if result.get("success"):
                    task.status = TaskStatus.VALIDATING
                else:
                    task.status = TaskStatus.FAILED
                    task.error_message = result.get("error")

                # Release assignment
                self.release_task(task.id)

        return tasks
