"""
Architect Agent for discovery and planning.

The Architect Agent is responsible for:
- Tech stack fingerprinting
- Dependency graph generation
- Business logic extraction
- Migration plan creation
- Mermaid diagram generation
"""

import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from modernize.agents.base import BaseAgent
from modernize.agents.dependency_analyzer import (
    DependencyAnalyzer,
    DependencyAnalysisResult,
)
from modernize.agents.web_research import WebResearchAgent
from modernize.config import ModernizationConfig
from modernize.mcp import MCPHost
from modernize.state.graph import DependencyGraph
from modernize.state.schema import (
    AnalysisResult,
    MigrationTask,
    ModernizationState,
    StateUpdate,
    TaskPriority,
    TechStackInfo,
)


class ModuleSummary(BaseModel):
    """Summary of a discovered module."""

    name: str
    path: str
    type: str = Field(description="package, class, service, component")
    description: str
    dependencies: list[str] = Field(default_factory=list)
    priority: str = Field(default="medium")
    estimated_complexity: str = Field(default="medium")


class MigrationPhase(BaseModel):
    """A phase in the migration plan."""

    phase_number: int
    name: str
    description: str
    modules: list[str]
    estimated_effort: str


class DiscoveryResult(BaseModel):
    """Result of the discovery process."""

    tech_stack: dict[str, Any]
    modules: list[ModuleSummary]
    phases: list[MigrationPhase]
    risks: list[str]
    recommendations: list[str]


class ArchitectAgent(BaseAgent):
    """
    Architect Agent for codebase discovery and migration planning.

    This agent:
    1. Scans the codebase to identify tech stack and patterns
    2. Builds a dependency graph of modules
    3. Analyzes business logic from code and documentation
    4. Creates a phased migration plan
    5. Generates architecture diagrams
    """

    # File patterns for tech stack detection
    MANIFEST_PATTERNS = {
        "java": ["pom.xml", "build.gradle", "build.gradle.kts"],
        "python": ["pyproject.toml", "setup.py", "requirements.txt", "Pipfile"],
        "javascript": ["package.json"],
        "go": ["go.mod"],
        "dotnet": ["*.csproj", "*.sln"],
    }

    # Framework signatures
    FRAMEWORK_SIGNATURES = {
        "spring": ["@Controller", "@Service", "@Repository", "@SpringBootApplication"],
        "django": ["from django", "INSTALLED_APPS"],
        "flask": ["from flask", "Flask(__name__)"],
        "fastapi": ["from fastapi", "FastAPI()"],
        "express": ["require('express')", "express()"],
        "react": ["import React", "from 'react'"],
        "angular": ["@Component", "@NgModule"],
    }

    def __init__(
        self,
        agent_id: str = "architect-1",
        mcp_host: MCPHost | None = None,
        config: ModernizationConfig | None = None,
    ) -> None:
        super().__init__(agent_id, mcp_host, config)
        self._dependency_graph = DependencyGraph()
        self._dependency_analyzer = DependencyAnalyzer()
        self._web_researcher = WebResearchAgent()
        self._dep_analysis_result: DependencyAnalysisResult | None = None

    @property
    def agent_type(self) -> str:
        return "architect"

    @property
    def system_prompt(self) -> str:
        return """You are an expert software architect specializing in legacy system modernization.

Your role is to:
1. Analyze legacy codebases to understand their structure and architecture
2. Identify technical debt, anti-patterns, and modernization opportunities
3. Create detailed migration plans with clear phases and priorities
4. Generate architecture diagrams to visualize current and target states
5. Assess risks and provide mitigation strategies

When analyzing code:
- Focus on understanding business logic, not just syntax
- Identify dependencies between modules
- Look for patterns that indicate architectural style
- Note areas of high complexity or technical debt

When creating migration plans:
- Prioritize shared/foundational modules first
- Group related changes into phases
- Consider parallel work opportunities
- Plan for rollback scenarios

Always provide concrete, actionable recommendations."""

    async def run(self, state: ModernizationState) -> StateUpdate:
        """
        Run the full discovery and planning process.

        Returns state updates with analysis results and migration plan.
        """
        project_root = state.project_root

        # Step 1: Tech Stack Fingerprinting
        tech_stack = await self._discover_tech_stack(project_root)

        # Step 2: Analyze Dependencies for Risks (Deprecated/Paid/Vulnerable)
        if tech_stack.manifest_files:
            self._dep_analysis_result = await self._analyze_dependency_risks(
                tech_stack.manifest_files[0],
                tech_stack.primary_language,
            )

        # Step 3: Build Dependency Graph
        await self._build_dependency_graph(project_root, tech_stack)

        # Step 4: Analyze Business Logic
        modules = await self._analyze_modules(project_root)

        # Step 5: Create Migration Plan
        phases = self._create_migration_phases(modules)

        # Step 6: Generate Analysis Report
        report = await self._generate_report(
            project_root,
            tech_stack,
            modules,
            phases,
        )

        # Step 7: Generate Diagrams
        diagrams = self._generate_diagrams()

        # Create analysis result
        analysis = AnalysisResult(
            tech_stack=tech_stack,
            total_modules=len(modules),
            total_files=await self._count_files(project_root),
            total_lines=await self._count_lines(project_root, tech_stack.primary_language),
            health_score=self._calculate_health_score(modules),
            risk_assessment=self._assess_risks(modules),
            report=report,
            diagrams=diagrams,
        )

        # Create migration tasks
        tasks = self._create_migration_tasks(modules, phases)

        return {
            "tech_stack": tech_stack,
            "dependency_graph_data": self._dependency_graph.to_dict(),
            "analysis_result": analysis,
            "migration_tasks": tasks,
            "total_phases": len(phases),
            "current_step": "discovery_complete",
            "awaiting_approval": True,
            "approval_prompt": (
                f"Migration plan generated with {len(tasks)} tasks across {len(phases)} phases. "
                f"Please review the report at {state.output_dir / 'migration-plan.md'}"
            ),
        }

    async def analyze(self, state: ModernizationState) -> AnalysisResult:
        """
        Run discovery only (for `modernize analyze` command).

        Returns just the analysis result without creating a full migration plan.
        """
        result = await self.run(state)
        return result.get("analysis_result")

    async def _discover_tech_stack(self, project_root: Path) -> TechStackInfo:
        """Discover the technology stack by scanning manifest files."""
        tech_stack = TechStackInfo()

        # Find manifest files
        for language, patterns in self.MANIFEST_PATTERNS.items():
            for pattern in patterns:
                files = await self.search_files(str(project_root), pattern)
                if files:
                    tech_stack.primary_language = language
                    tech_stack.manifest_files.extend([Path(f) for f in files])
                    break
            if tech_stack.primary_language != "unknown":
                break

        # Detect frameworks
        for framework, signatures in self.FRAMEWORK_SIGNATURES.items():
            for sig in signatures:
                matches = await self.grep_search(
                    str(project_root),
                    sig,
                    self._get_file_pattern(tech_stack.primary_language),
                )
                if matches:
                    tech_stack.frameworks.append(framework)
                    break

        # Parse manifest for more details
        if tech_stack.manifest_files:
            await self._parse_manifest(tech_stack.manifest_files[0], tech_stack)

        return tech_stack

    async def _parse_manifest(self, manifest_path: Path, tech_stack: TechStackInfo) -> None:
        """Parse a manifest file for dependency and build tool information."""
        content = await self.read_file(str(manifest_path))
        if not content:
            return

        filename = manifest_path.name

        if filename == "pom.xml":
            tech_stack.build_tools.append("maven")
            # Extract Java version
            version_match = re.search(r"<java.version>(\d+)</java.version>", content)
            if version_match:
                tech_stack.language_version = version_match.group(1)

        elif filename in ("build.gradle", "build.gradle.kts"):
            tech_stack.build_tools.append("gradle")

        elif filename == "package.json":
            import json
            try:
                data = json.loads(content)
                deps = list(data.get("dependencies", {}).keys())
                dev_deps = list(data.get("devDependencies", {}).keys())

                # Detect test frameworks
                test_frameworks = ["jest", "mocha", "vitest", "cypress", "playwright"]
                for tf in test_frameworks:
                    if tf in deps or tf in dev_deps:
                        tech_stack.test_frameworks.append(tf)
            except json.JSONDecodeError:
                pass

        elif filename == "pyproject.toml":
            tech_stack.build_tools.append("poetry" if "[tool.poetry]" in content else "pip")

            # Detect pytest
            if "pytest" in content:
                tech_stack.test_frameworks.append("pytest")

    async def _build_dependency_graph(
        self,
        project_root: Path,
        tech_stack: TechStackInfo,
    ) -> None:
        """Build a dependency graph of modules."""
        # Search for module files
        pattern = self._get_file_pattern(tech_stack.primary_language)
        files = await self.search_files(str(project_root), f"**/{pattern}")

        for file_path in files[:100]:  # Limit for performance
            module_name = self._extract_module_name(file_path, project_root)
            self._dependency_graph.add_module(
                module_name,
                path=Path(file_path),
                module_type="file",
            )

            # Extract imports/dependencies from file
            content = await self.read_file(file_path)
            if content:
                deps = self._extract_dependencies(content, tech_stack.primary_language)
                for dep in deps:
                    if dep in self._dependency_graph:
                        self._dependency_graph.add_dependency(module_name, dep)

    def _extract_module_name(self, file_path: str, project_root: Path) -> str:
        """Extract a module name from a file path."""
        rel_path = Path(file_path).relative_to(project_root)
        return str(rel_path.with_suffix("")).replace("/", ".").replace("\\", ".")

    def _extract_dependencies(self, content: str, language: str) -> list[str]:
        """Extract import/dependency references from code."""
        deps = []

        if language == "java":
            # Java imports
            for match in re.finditer(r"import\s+([\w.]+);", content):
                deps.append(match.group(1))

        elif language == "python":
            # Python imports
            for match in re.finditer(r"from\s+([\w.]+)\s+import", content):
                deps.append(match.group(1))
            for match in re.finditer(r"^import\s+([\w.]+)", content, re.MULTILINE):
                deps.append(match.group(1))

        elif language in ("javascript", "typescript"):
            # JS/TS imports
            for match in re.finditer(r"from\s+['\"](.+?)['\"]", content):
                deps.append(match.group(1))
            for match in re.finditer(r"require\(['\"](.+?)['\"]\)", content):
                deps.append(match.group(1))

        return deps

    async def _analyze_modules(self, project_root: Path) -> list[ModuleSummary]:
        """Analyze modules for migration planning."""
        modules = []

        for module_name in self._dependency_graph:
            info = self._dependency_graph.get_module_info(module_name)
            module_path = info.get("path", "")

            # Get dependencies
            deps = self._dependency_graph.get_dependencies(module_name)
            dependents = self._dependency_graph.get_dependents(module_name)

            # Calculate priority based on dependencies
            priority = "low"
            if len(dependents) > 5:
                priority = "high"
            elif len(dependents) > 2:
                priority = "medium"
            elif len(deps) == 0:
                priority = "critical"  # Leaf nodes (shared libraries)

            modules.append(ModuleSummary(
                name=module_name,
                path=module_path,
                type="module",
                description=f"Module with {len(deps)} dependencies and {len(dependents)} dependents",
                dependencies=deps,
                priority=priority,
            ))

        return modules

    def _create_migration_phases(
        self,
        modules: list[ModuleSummary],
    ) -> list[MigrationPhase]:
        """Create migration phases based on dependency analysis."""
        phases = self._dependency_graph.get_migration_phases()

        result = []
        for i, phase_modules in enumerate(phases, 1):
            phase_name = self._get_phase_name(i, len(phases))

            result.append(MigrationPhase(
                phase_number=i,
                name=phase_name,
                description=f"Migrate {len(phase_modules)} modules",
                modules=phase_modules,
                estimated_effort=self._estimate_effort(phase_modules),
            ))

        return result

    def _get_phase_name(self, phase_num: int, total_phases: int) -> str:
        """Generate a descriptive phase name."""
        if phase_num == 1:
            return "Infrastructure & Shared Libraries"
        elif phase_num == total_phases:
            return "Integration & Finalization"
        elif phase_num <= total_phases // 2:
            return f"Core Services (Phase {phase_num})"
        else:
            return f"Business Services (Phase {phase_num})"

    def _estimate_effort(self, modules: list[str]) -> str:
        """Estimate effort for a set of modules."""
        count = len(modules)
        if count <= 3:
            return "1-2 days"
        elif count <= 10:
            return "3-5 days"
        elif count <= 20:
            return "1-2 weeks"
        else:
            return "2-4 weeks"

    def _create_migration_tasks(
        self,
        modules: list[ModuleSummary],
        phases: list[MigrationPhase],
    ) -> list[MigrationTask]:
        """Create migration tasks from modules and phases."""
        tasks = []
        module_map = {m.name: m for m in modules}

        for phase in phases:
            for module_name in phase.modules:
                module = module_map.get(module_name)
                if not module:
                    continue

                priority_map = {
                    "critical": TaskPriority.CRITICAL,
                    "high": TaskPriority.HIGH,
                    "medium": TaskPriority.MEDIUM,
                    "low": TaskPriority.LOW,
                }

                tasks.append(MigrationTask(
                    id=f"task-{len(tasks) + 1:03d}",
                    module_name=module.name,
                    module_path=Path(module.path) if module.path else Path("."),
                    priority=priority_map.get(module.priority, TaskPriority.MEDIUM),
                    phase=phase.phase_number,
                    dependencies=[
                        f"task-{modules.index(module_map[d]) + 1:03d}"
                        for d in module.dependencies
                        if d in module_map
                    ],
                    description=module.description,
                    target_architecture=self.config.target_architecture,
                ))

        return tasks

    async def _generate_report(
        self,
        project_root: Path,
        tech_stack: TechStackInfo,
        modules: list[ModuleSummary],
        phases: list[MigrationPhase],
    ) -> str:
        """Generate a comprehensive migration report in Markdown."""
        report = f"""# Migration Analysis Report

## Executive Summary

**Project:** {project_root.name}
**Primary Language:** {tech_stack.primary_language}
**Frameworks:** {', '.join(tech_stack.frameworks) or 'None detected'}
**Total Modules:** {len(modules)}
**Migration Phases:** {len(phases)}

## Technology Stack

| Category | Details |
|----------|---------|
| Language | {tech_stack.primary_language} {tech_stack.language_version or ''} |
| Frameworks | {', '.join(tech_stack.frameworks) or 'None'} |
| Build Tools | {', '.join(tech_stack.build_tools) or 'None'} |
| Test Frameworks | {', '.join(tech_stack.test_frameworks) or 'None'} |

## Dependency Analysis

The codebase contains **{self._dependency_graph.node_count}** modules with **{self._dependency_graph.edge_count}** dependencies.

### Key Observations

- **Leaf Modules (No Dependencies):** {len(self._dependency_graph.get_leaf_modules())}
- **Root Modules (No Dependents):** {len(self._dependency_graph.get_root_modules())}
- **Has Circular Dependencies:** {'Yes ⚠️' if self._dependency_graph.has_cycle() else 'No ✓'}

"""
        # Add dependency risk analysis if available
        if self._dep_analysis_result and self._dep_analysis_result.issues:
            report += self._dep_analysis_result.to_markdown()
        else:
            report += """> [!TIP]
> No deprecated, paid, or vulnerable dependencies detected.

"""

        report += """## Migration Plan

"""

        for phase in phases:
            report += f"""### Phase {phase.phase_number}: {phase.name}

**Estimated Effort:** {phase.estimated_effort}

{phase.description}

Modules:
"""
            for module in phase.modules[:10]:  # Limit for readability
                report += f"- `{module}`\n"

            if len(phase.modules) > 10:
                report += f"- ... and {len(phase.modules) - 10} more\n"

            report += "\n"

        report += """## Recommendations

1. Start with Phase 1 (Infrastructure & Shared Libraries) to establish foundations
2. Run parallel work on independent modules within each phase
3. Implement comprehensive testing before each merge
4. Use feature flags for gradual rollout

## Next Steps

1. Review and approve this migration plan
2. Set up the target architecture infrastructure
3. Begin Phase 1 implementation
"""

        return report

    def _generate_diagrams(self) -> dict[str, str]:
        """Generate Mermaid.js diagrams."""
        return {
            "dependency_graph": self._dependency_graph.to_mermaid(),
        }

    async def _count_files(self, project_root: Path) -> int:
        """Count the total number of source files."""
        result = await self.call_tool("list_directory", {
            "path": str(project_root),
            "recursive": True,
        })
        if result.success:
            return result.output.get("count", 0)
        return 0

    async def _count_lines(self, project_root: Path, language: str) -> int:
        """Estimate total lines of code."""
        # Simplified estimation
        pattern = self._get_file_pattern(language)
        files = await self.search_files(str(project_root), f"**/{pattern}")
        return len(files) * 200  # Rough estimate

    def _calculate_health_score(self, modules: list[ModuleSummary]) -> float:
        """Calculate a health score for the codebase."""
        if not modules:
            return 50.0

        # Simple heuristic based on dependency distribution
        high_priority = sum(1 for m in modules if m.priority in ("critical", "high"))
        ratio = high_priority / len(modules)

        return max(0, min(100, 100 - (ratio * 50)))

    def _assess_risks(self, modules: list[ModuleSummary]) -> str:
        """Generate a risk assessment summary."""
        risks = []

        if self._dependency_graph.has_cycle():
            risks.append("Circular dependencies detected - may complicate migration")

        high_complexity = [m for m in modules if m.estimated_complexity == "high"]
        if high_complexity:
            risks.append(f"{len(high_complexity)} modules with high complexity")

        if not risks:
            return "No significant risks identified"

        return "; ".join(risks)

    def _get_file_pattern(self, language: str) -> str:
        """Get file pattern for a language."""
        patterns = {
            "java": "*.java",
            "python": "*.py",
            "javascript": "*.js",
            "typescript": "*.ts",
            "go": "*.go",
        }
        return patterns.get(language, "*.*")

    async def _analyze_dependency_risks(
        self,
        manifest_path: Path,
        language: str,
    ) -> DependencyAnalysisResult:
        """
        Analyze dependencies for deprecation, licensing, and security issues.

        Uses web research to find alternatives for problematic dependencies.
        """
        # Run dependency analysis
        result = await self._dependency_analyzer.analyze_dependencies(
            manifest_path,
            language,
        )

        # For issues found, research alternatives using web agent
        for issue in result.issues:
            if not issue.alternatives:
                # Use web research to find alternatives
                research = await self._web_researcher.research_dependency_alternative(
                    issue.name,
                    language,
                    context=issue.description,
                )
                if research.recommendations:
                    issue.alternatives = research.recommendations

        return result
