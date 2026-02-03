"""
Dependency graph management for the Agentic Modernization Framework.

Uses NetworkX to build and analyze module dependency graphs for
determining optimal migration order via topological sorting.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import networkx as nx


class DependencyGraph:
    """
    Manages the dependency graph for codebase modules.

    Uses a Directed Acyclic Graph (DAG) where:
    - Nodes are modules/packages
    - Edges represent dependencies (A -> B means A depends on B)

    This enables topological sorting for migration order:
    leaf nodes (no dependencies) are migrated first,
    then progressively up to root nodes.
    """

    def __init__(self) -> None:
        self._graph: nx.DiGraph = nx.DiGraph()

    @property
    def node_count(self) -> int:
        """Number of nodes in the graph."""
        return self._graph.number_of_nodes()

    @property
    def edge_count(self) -> int:
        """Number of edges in the graph."""
        return self._graph.number_of_edges()

    def add_module(
        self,
        name: str,
        path: Path | None = None,
        module_type: str = "unknown",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """
        Add a module node to the graph.

        Args:
            name: Unique module name/identifier
            path: Path to the module in the codebase
            module_type: Type of module (class, package, service, etc.)
            metadata: Additional metadata for the module
        """
        attrs = {
            "path": str(path) if path else None,
            "type": module_type,
            **(metadata or {}),
        }
        self._graph.add_node(name, **attrs)

    def add_dependency(self, from_module: str, to_module: str) -> None:
        """
        Add a dependency edge: from_module depends on to_module.

        Args:
            from_module: The module that has the dependency
            to_module: The module that is depended upon
        """
        # Ensure both nodes exist
        if from_module not in self._graph:
            self.add_module(from_module)
        if to_module not in self._graph:
            self.add_module(to_module)

        self._graph.add_edge(from_module, to_module)

    def get_dependencies(self, module: str) -> list[str]:
        """
        Get direct dependencies of a module (what it depends on).

        Args:
            module: Module name

        Returns:
            List of module names that this module depends on
        """
        if module not in self._graph:
            return []
        return list(self._graph.successors(module))

    def get_dependents(self, module: str) -> list[str]:
        """
        Get modules that depend on this module.

        Args:
            module: Module name

        Returns:
            List of module names that depend on this module
        """
        if module not in self._graph:
            return []
        return list(self._graph.predecessors(module))

    def get_all_dependencies(self, module: str) -> set[str]:
        """
        Get all transitive dependencies of a module.

        Args:
            module: Module name

        Returns:
            Set of all module names in the dependency chain
        """
        if module not in self._graph:
            return set()
        return nx.descendants(self._graph, module)

    def get_leaf_modules(self) -> list[str]:
        """
        Get leaf modules (no dependencies - should be migrated first).

        Returns:
            List of module names with no outgoing edges
        """
        return [n for n in self._graph.nodes() if self._graph.out_degree(n) == 0]

    def get_root_modules(self) -> list[str]:
        """
        Get root modules (nothing depends on them - migrated last).

        Returns:
            List of module names with no incoming edges
        """
        return [n for n in self._graph.nodes() if self._graph.in_degree(n) == 0]

    def get_migration_order(self) -> list[str]:
        """
        Get optimal migration order via reverse topological sort.

        Leaf nodes (no dependencies) come first, then progressively
        up to root nodes that have many dependents.

        Returns:
            Ordered list of module names for migration

        Raises:
            nx.NetworkXUnfeasible: If graph has cycles
        """
        try:
            # Reverse because we want leaves first
            return list(reversed(list(nx.topological_sort(self._graph))))
        except nx.NetworkXUnfeasible as e:
            raise ValueError(
                "Dependency graph contains cycles - cannot determine migration order. "
                "Please resolve circular dependencies first."
            ) from e

    def get_migration_phases(self) -> list[list[str]]:
        """
        Group modules into migration phases based on dependency levels.

        Modules in the same phase can be migrated in parallel.

        Returns:
            List of phases, each containing parallelizable modules
        """
        phases: list[list[str]] = []
        remaining = set(self._graph.nodes())
        completed: set[str] = set()

        while remaining:
            # Find modules whose dependencies are all completed
            ready = [
                m for m in remaining
                if all(dep in completed for dep in self.get_dependencies(m))
            ]

            if not ready:
                # Cycle detected or error
                raise ValueError(
                    f"Cannot determine phases - possible cycle involving: {remaining}"
                )

            phases.append(sorted(ready))
            completed.update(ready)
            remaining -= set(ready)

        return phases

    def get_parallelizable_tasks(
        self,
        completed: set[str],
        in_progress: set[str],
    ) -> list[str]:
        """
        Get modules that can be started now based on completed work.

        Args:
            completed: Set of completed module names
            in_progress: Set of modules currently being worked on

        Returns:
            List of module names ready to start
        """
        ready = []
        for module in self._graph.nodes():
            if module in completed or module in in_progress:
                continue

            deps = self.get_dependencies(module)
            if all(d in completed for d in deps):
                ready.append(module)

        return ready

    def has_cycle(self) -> bool:
        """Check if the graph contains cycles."""
        try:
            nx.find_cycle(self._graph)
            return True
        except nx.NetworkXNoCycle:
            return False

    def find_cycles(self) -> list[list[str]]:
        """Find all cycles in the graph."""
        try:
            cycles = list(nx.simple_cycles(self._graph))
            return cycles
        except Exception:
            return []

    def get_module_info(self, module: str) -> dict[str, Any]:
        """Get all attributes for a module node."""
        if module not in self._graph:
            return {}
        return dict(self._graph.nodes[module])

    def to_dict(self) -> dict[str, Any]:
        """Serialize graph to dictionary for state persistence."""
        return nx.node_link_data(self._graph)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DependencyGraph":
        """Deserialize graph from dictionary."""
        instance = cls()
        instance._graph = nx.node_link_graph(data)
        return instance

    def to_mermaid(self, direction: str = "TB") -> str:
        """
        Generate Mermaid.js diagram syntax for the dependency graph.

        Args:
            direction: Graph direction (TB, BT, LR, RL)

        Returns:
            Mermaid diagram string
        """
        lines = [f"graph {direction}"]

        # Add nodes with styling
        for node in self._graph.nodes():
            node_data = self._graph.nodes[node]
            module_type = node_data.get("type", "unknown")

            # Clean node name for Mermaid
            safe_name = node.replace("-", "_").replace(".", "_")
            label = node

            if module_type == "service":
                lines.append(f"    {safe_name}[{label}]:::service")
            elif module_type == "library":
                lines.append(f"    {safe_name}({label}):::library")
            else:
                lines.append(f"    {safe_name}[{label}]")

        # Add edges
        for from_node, to_node in self._graph.edges():
            safe_from = from_node.replace("-", "_").replace(".", "_")
            safe_to = to_node.replace("-", "_").replace(".", "_")
            lines.append(f"    {safe_from} --> {safe_to}")

        # Add styling
        lines.append("")
        lines.append("    classDef service fill:#f9f,stroke:#333")
        lines.append("    classDef library fill:#bbf,stroke:#333")

        return "\n".join(lines)

    def __iter__(self) -> Iterator[str]:
        """Iterate over module names."""
        return iter(self._graph.nodes())

    def __contains__(self, module: str) -> bool:
        """Check if module exists in graph."""
        return module in self._graph

    def __len__(self) -> int:
        """Number of modules in graph."""
        return len(self._graph)
