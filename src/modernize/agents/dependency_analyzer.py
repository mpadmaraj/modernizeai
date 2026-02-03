"""
Dependency Analyzer for detecting deprecated, vulnerable, or paid dependencies.

Analyzes project dependencies to identify:
- Deprecated packages
- End-of-life libraries
- Paid/commercial dependencies
- Known vulnerabilities
- License compliance issues

Integrates with web search to find alternatives.
"""

import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

import httpx


class DependencyRisk(str, Enum):
    """Risk level for a dependency."""

    CRITICAL = "critical"  # EOL, major vulnerabilities
    HIGH = "high"  # Deprecated, paid required
    MEDIUM = "medium"  # Outdated, minor issues
    LOW = "low"  # Up-to-date, no issues
    UNKNOWN = "unknown"  # Unable to assess


class DependencyCategory(str, Enum):
    """Category of dependency issue."""

    DEPRECATED = "deprecated"
    END_OF_LIFE = "end_of_life"
    PAID_REQUIRED = "paid_required"
    LICENSE_ISSUE = "license_issue"
    VULNERABLE = "vulnerable"
    OUTDATED = "outdated"
    UNMAINTAINED = "unmaintained"
    OK = "ok"


@dataclass
class DependencyIssue:
    """Represents an issue with a dependency."""

    name: str
    current_version: str | None
    category: DependencyCategory
    risk: DependencyRisk
    description: str
    alternatives: list[str] = field(default_factory=list)
    migration_effort: str = "medium"
    documentation_url: str | None = None
    decision_required: bool = True


@dataclass
class DependencyAnalysisResult:
    """Result of dependency analysis."""

    total_dependencies: int = 0
    issues: list[DependencyIssue] = field(default_factory=list)
    critical_count: int = 0
    high_count: int = 0
    medium_count: int = 0
    requires_decision: int = 0

    def add_issue(self, issue: DependencyIssue) -> None:
        self.issues.append(issue)
        if issue.risk == DependencyRisk.CRITICAL:
            self.critical_count += 1
        elif issue.risk == DependencyRisk.HIGH:
            self.high_count += 1
        elif issue.risk == DependencyRisk.MEDIUM:
            self.medium_count += 1
        if issue.decision_required:
            self.requires_decision += 1

    def to_markdown(self) -> str:
        """Generate markdown report of dependency issues."""
        if not self.issues:
            return "> [!TIP]\n> No dependency issues detected!\n"

        md = f"""## Dependency Risk Analysis

> [!WARNING]
> Found **{len(self.issues)}** dependencies requiring attention:
> - 🔴 Critical: {self.critical_count}
> - 🟠 High: {self.high_count}
> - 🟡 Medium: {self.medium_count}

### Issues Requiring Your Decision

"""
        decision_issues = [i for i in self.issues if i.decision_required]
        for issue in decision_issues:
            icon = self._get_risk_icon(issue.risk)
            md += f"""#### {icon} {issue.name}

| Field | Value |
|-------|-------|
| **Category** | {issue.category.value.replace('_', ' ').title()} |
| **Risk Level** | {issue.risk.value.title()} |
| **Current Version** | {issue.current_version or 'Unknown'} |
| **Migration Effort** | {issue.migration_effort.title()} |

**Issue:** {issue.description}

"""
            if issue.alternatives:
                md += "**Suggested Alternatives:**\n"
                for alt in issue.alternatives:
                    md += f"- [ ] {alt}\n"
                md += "\n"

            if issue.documentation_url:
                md += f"📖 [Migration Guide]({issue.documentation_url})\n\n"

            md += "---\n\n"

        return md

    def _get_risk_icon(self, risk: DependencyRisk) -> str:
        icons = {
            DependencyRisk.CRITICAL: "🔴",
            DependencyRisk.HIGH: "🟠",
            DependencyRisk.MEDIUM: "🟡",
            DependencyRisk.LOW: "🟢",
            DependencyRisk.UNKNOWN: "⚪",
        }
        return icons.get(risk, "⚪")


class DependencyAnalyzer:
    """
    Analyzes dependencies for deprecation, licensing, and availability issues.

    Uses multiple data sources:
    - Package registries (npm, PyPI, Maven Central)
    - Web search for deprecation notices
    - Known deprecated library databases
    """

    # Known deprecated/problematic libraries
    KNOWN_DEPRECATED = {
        # Java
        "javax.servlet": {
            "category": DependencyCategory.DEPRECATED,
            "description": "Moved to jakarta.servlet in Jakarta EE 9+",
            "alternatives": ["jakarta.servlet-api"],
            "docs": "https://jakarta.ee/specifications/servlet/",
        },
        "javax.persistence": {
            "category": DependencyCategory.DEPRECATED,
            "description": "Moved to jakarta.persistence in Jakarta EE 9+",
            "alternatives": ["jakarta.persistence-api"],
        },
        "log4j": {
            "category": DependencyCategory.VULNERABLE,
            "description": "Log4j 1.x is EOL with known vulnerabilities (Log4Shell)",
            "alternatives": ["log4j-api (2.x)", "logback", "slf4j"],
            "risk": DependencyRisk.CRITICAL,
        },
        "commons-logging": {
            "category": DependencyCategory.OUTDATED,
            "description": "Consider migrating to SLF4J for modern logging",
            "alternatives": ["slf4j-api", "logback"],
        },
        # Python
        "flask-restful": {
            "category": DependencyCategory.UNMAINTAINED,
            "description": "Limited maintenance, consider modern alternatives",
            "alternatives": ["flask-smorest", "fastapi", "connexion"],
        },
        "django-rest-framework-jwt": {
            "category": DependencyCategory.UNMAINTAINED,
            "description": "Unmaintained, security vulnerabilities",
            "alternatives": ["djangorestframework-simplejwt"],
        },
        # JavaScript
        "request": {
            "category": DependencyCategory.DEPRECATED,
            "description": "Officially deprecated since 2020",
            "alternatives": ["axios", "node-fetch", "got", "undici"],
        },
        "moment": {
            "category": DependencyCategory.DEPRECATED,
            "description": "In maintenance mode, recommends alternatives",
            "alternatives": ["date-fns", "dayjs", "luxon"],
            "docs": "https://momentjs.com/docs/#/-project-status/",
        },
    }

    # Known paid/commercial dependencies
    KNOWN_PAID = {
        "oracle-jdbc": {
            "description": "Oracle JDBC drivers may require commercial license",
            "alternatives": ["PostgreSQL JDBC", "MySQL Connector/J"],
        },
        "vaadin": {
            "description": "Some Vaadin components require Pro license",
            "alternatives": ["React", "Angular", "Vue.js"],
        },
        "highcharts": {
            "description": "Commercial license required for non-personal use",
            "alternatives": ["Chart.js", "Apache ECharts", "Recharts"],
        },
        "ag-grid-enterprise": {
            "description": "Enterprise features require commercial license",
            "alternatives": ["ag-grid-community", "react-table", "TanStack Table"],
        },
        "syncfusion": {
            "description": "Commercial UI library with licensing fees",
            "alternatives": ["Material-UI", "Ant Design", "Chakra UI"],
        },
    }

    def __init__(
        self,
        http_client: httpx.AsyncClient | None = None,
        registry_client: Any | None = None,
    ) -> None:
        self._client = http_client
        # Import here to avoid circular imports
        from modernize.agents.registry_client import PackageRegistryClient
        self._registry = registry_client or PackageRegistryClient()

    async def analyze_dependencies(
        self,
        manifest_path: Path,
        language: str,
        target_runtime: str | None = None,
    ) -> DependencyAnalysisResult:
        """
        Analyze dependencies from a manifest file.

        Args:
            manifest_path: Path to dependency manifest (pom.xml, package.json, etc.)
            language: Primary language
            target_runtime: Target runtime version (e.g., "java:17", "python:3.11")

        Returns:
            DependencyAnalysisResult with issues found
        """
        result = DependencyAnalysisResult()

        content = manifest_path.read_text(encoding="utf-8")
        dependencies = self._extract_dependencies(content, language)

        result.total_dependencies = len(dependencies)

        for dep_name, version in dependencies.items():
            # Check known deprecated
            if dep_name in self.KNOWN_DEPRECATED:
                info = self.KNOWN_DEPRECATED[dep_name]
                result.add_issue(DependencyIssue(
                    name=dep_name,
                    current_version=version,
                    category=info["category"],
                    risk=info.get("risk", DependencyRisk.HIGH),
                    description=info["description"],
                    alternatives=info.get("alternatives", []),
                    documentation_url=info.get("docs"),
                ))

            # Check known paid
            elif dep_name in self.KNOWN_PAID:
                info = self.KNOWN_PAID[dep_name]
                result.add_issue(DependencyIssue(
                    name=dep_name,
                    current_version=version,
                    category=DependencyCategory.PAID_REQUIRED,
                    risk=DependencyRisk.HIGH,
                    description=info["description"],
                    alternatives=info.get("alternatives", []),
                ))

            # Check package registry for version info
            else:
                await self._check_registry_status(
                    dep_name, version, language, target_runtime, result
                )

        return result

    async def _check_registry_status(
        self,
        dep_name: str,
        version: str | None,
        language: str,
        target_runtime: str | None,
        result: DependencyAnalysisResult,
    ) -> None:
        """Check package registry for deprecation and version info."""
        try:
            pkg_info = await self._registry.get_package_info(dep_name, language)

            if pkg_info is None:
                return  # Unable to check

            # Check if not found in public registry
            if not pkg_info.is_public:
                result.add_issue(DependencyIssue(
                    name=dep_name,
                    current_version=version,
                    category=DependencyCategory.UNKNOWN,
                    risk=DependencyRisk.MEDIUM,
                    description="Not found in public registry - may be private/internal dependency",
                    decision_required=True,
                ))
                return

            # Check if deprecated in registry
            if pkg_info.is_deprecated:
                result.add_issue(DependencyIssue(
                    name=dep_name,
                    current_version=version,
                    category=DependencyCategory.DEPRECATED,
                    risk=DependencyRisk.HIGH,
                    description=pkg_info.deprecation_message or "Marked as deprecated in registry",
                    decision_required=True,
                ))
                return

            # Check if significantly outdated
            if version and pkg_info.latest_version:
                upgrade = await self._registry.get_upgrade_recommendation(
                    dep_name, version, language, target_runtime
                )
                if upgrade and upgrade.is_major_upgrade:
                    result.add_issue(DependencyIssue(
                        name=dep_name,
                        current_version=version,
                        category=DependencyCategory.OUTDATED,
                        risk=DependencyRisk.MEDIUM,
                        description=f"Major update available: {version} → {upgrade.latest_version}",
                        alternatives=[f"Upgrade to {upgrade.recommended_version}"],
                        decision_required=False,  # Info only, not blocking
                    ))

        except Exception:
            pass  # Unable to check registry, skip

    async def get_upgrade_recommendations(
        self,
        manifest_path: Path,
        language: str,
        target_runtime: str | None = None,
    ) -> dict[str, Any]:
        """
        Get upgrade recommendations for all dependencies.

        Args:
            manifest_path: Path to dependency manifest
            language: Primary language
            target_runtime: Target runtime version

        Returns:
            Dict with upgrade recommendations per dependency
        """
        content = manifest_path.read_text(encoding="utf-8")
        dependencies = self._extract_dependencies(content, language)

        return await self._registry.find_all_dependencies_versions(
            dependencies, language, target_runtime
        )


    def _extract_dependencies(
        self,
        content: str,
        language: str,
    ) -> dict[str, str | None]:
        """Extract dependencies from manifest content."""
        deps: dict[str, str | None] = {}

        if language == "java":
            # Parse Maven pom.xml
            for match in re.finditer(
                r"<dependency>\s*<groupId>([^<]+)</groupId>\s*<artifactId>([^<]+)</artifactId>(?:\s*<version>([^<]+)</version>)?",
                content,
                re.DOTALL,
            ):
                group_id = match.group(1)
                artifact_id = match.group(2)
                version = match.group(3)
                deps[f"{group_id}:{artifact_id}"] = version

        elif language == "python":
            # Parse pyproject.toml or requirements.txt
            for match in re.finditer(r"^([a-zA-Z0-9_-]+)(?:[=<>!~]+(.+))?$", content, re.MULTILINE):
                deps[match.group(1)] = match.group(2)

        elif language in ("javascript", "typescript"):
            # Parse package.json
            import json
            try:
                data = json.loads(content)
                for section in ("dependencies", "devDependencies"):
                    for name, version in data.get(section, {}).items():
                        deps[name] = version
            except json.JSONDecodeError:
                pass

        return deps

    async def research_alternatives(
        self,
        dependency_name: str,
        web_search_fn: Any | None = None,
    ) -> list[str]:
        """
        Research alternative libraries using web search.

        Args:
            dependency_name: Name of the deprecated dependency
            web_search_fn: Optional function to perform web search

        Returns:
            List of suggested alternatives
        """
        if web_search_fn:
            query = f"alternative to {dependency_name} library 2024"
            results = await web_search_fn(query)
            # Parse search results for alternatives
            return self._extract_alternatives_from_search(results)

        # Fallback to known alternatives
        if dependency_name in self.KNOWN_DEPRECATED:
            return self.KNOWN_DEPRECATED[dependency_name].get("alternatives", [])

        return []

    def _extract_alternatives_from_search(
        self,
        search_results: list[dict[str, Any]],
    ) -> list[str]:
        """Extract library names from search results."""
        alternatives = []
        # This would parse actual search results
        # For now, return empty - web agent will provide real results
        return alternatives
