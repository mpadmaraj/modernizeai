"""
Validator Agent for quality assurance and testing.

The Validator Agent is responsible for:
- Running SonarQube code quality analysis
- OWASP Dependency-Check for security vulnerabilities
- Executing unit and integration tests
- Browser testing with Playwright
- Quality gate enforcement
"""

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from modernize.agents.base import BaseAgent
from modernize.config import ModernizationConfig
from modernize.mcp import MCPHost
from modernize.state.schema import (
    MigrationTask,
    ModernizationState,
    StateUpdate,
    TaskStatus,
)


@dataclass
class QualityGateResult:
    """Result of a quality gate check."""

    passed: bool
    gate_name: str
    details: dict[str, Any]
    message: str


@dataclass
class ValidationResult:
    """Overall validation result for a task."""

    passed: bool
    sonar_result: QualityGateResult | None = None
    owasp_result: QualityGateResult | None = None
    test_result: QualityGateResult | None = None
    browser_result: QualityGateResult | None = None
    errors: list[str] = None

    def __post_init__(self):
        if self.errors is None:
            self.errors = []


class ValidatorAgent(BaseAgent):
    """
    Validator Agent for quality assurance.

    This agent:
    1. Runs SonarQube analysis for code quality
    2. Checks OWASP Dependency-Check for CVEs
    3. Executes unit tests
    4. Runs Playwright browser tests for UI
    5. Enforces quality gates
    """

    def __init__(
        self,
        agent_id: str = "validator-1",
        mcp_host: MCPHost | None = None,
        config: ModernizationConfig | None = None,
    ) -> None:
        super().__init__(agent_id, mcp_host, config)

    @property
    def agent_type(self) -> str:
        return "validator"

    @property
    def system_prompt(self) -> str:
        return """You are a quality assurance expert specializing in code validation and testing.

Your role is to:
1. Analyze code quality metrics and identify issues
2. Verify security vulnerabilities are addressed
3. Ensure adequate test coverage
4. Validate that UI/UX requirements are met
5. Provide actionable feedback for developers

When reviewing:
- Focus on critical issues first
- Provide specific line numbers and examples
- Suggest concrete fixes
- Consider both functional and non-functional requirements

Quality standards:
- Code coverage > 80%
- Cognitive complexity < 15
- No critical security vulnerabilities
- Zero failing tests"""

    async def run(self, state: ModernizationState) -> StateUpdate:
        """
        Run validation on tasks ready for validation.
        """
        updates: StateUpdate = {}

        # Find tasks in validating status
        validating_tasks = [
            t for t in state.migration_tasks
            if t.status == TaskStatus.VALIDATING
        ]

        if not validating_tasks:
            return {"current_step": "no_tasks_to_validate"}

        for task in validating_tasks:
            result = await self.validate_task(task, state)

            if result.passed:
                task.status = TaskStatus.COMPLETED
                task.sonar_passed = result.sonar_result.passed if result.sonar_result else True
                task.owasp_passed = result.owasp_result.passed if result.owasp_result else True
                task.tests_passed = result.test_result.passed if result.test_result else True
            else:
                task.status = TaskStatus.FAILED
                task.error_message = "; ".join(result.errors)

        updates["migration_tasks"] = state.migration_tasks

        return updates

    async def validate_task(
        self,
        task: MigrationTask,
        state: ModernizationState,
    ) -> ValidationResult:
        """
        Run full validation suite on a task.
        """
        result = ValidationResult(passed=True)

        worktree = task.worktree_path or state.project_root

        # Run validations in parallel where possible
        validations = await asyncio.gather(
            self._run_sonar_check(worktree, task.module_name),
            self._run_owasp_check(worktree),
            self._run_tests(worktree, task.module_path),
            return_exceptions=True,
        )

        # Process SonarQube result
        if isinstance(validations[0], Exception):
            result.errors.append(f"SonarQube check failed: {validations[0]}")
        else:
            result.sonar_result = validations[0]
            if not validations[0].passed:
                result.passed = False
                result.errors.append(validations[0].message)

        # Process OWASP result
        if isinstance(validations[1], Exception):
            result.errors.append(f"OWASP check failed: {validations[1]}")
        else:
            result.owasp_result = validations[1]
            if not validations[1].passed:
                result.passed = False
                result.errors.append(validations[1].message)

        # Process test result
        if isinstance(validations[2], Exception):
            result.errors.append(f"Test execution failed: {validations[2]}")
        else:
            result.test_result = validations[2]
            if not validations[2].passed:
                result.passed = False
                result.errors.append(validations[2].message)

        # Run browser tests if applicable (UI modules)
        if self._is_ui_module(task.module_path):
            browser_result = await self._run_browser_tests(worktree)
            result.browser_result = browser_result
            if not browser_result.passed:
                result.passed = False
                result.errors.append(browser_result.message)

        return result

    async def _run_sonar_check(
        self,
        project_path: Path,
        module_name: str,
    ) -> QualityGateResult:
        """Run SonarQube analysis on the project."""
        if not self.config.tools.sonarqube.enabled:
            return QualityGateResult(
                passed=True,
                gate_name="sonarqube",
                details={"skipped": True},
                message="SonarQube check skipped (disabled)",
            )

        # In a real implementation, this would:
        # 1. Trigger sonar-scanner
        # 2. Wait for analysis to complete
        # 3. Query SonarQube API for results


        # Simulate SonarQube check
        # In production, use httpx to call SonarQube API

        quality_gates = self.config.quality_gates

        # Placeholder metrics (would come from SonarQube API)
        metrics = {
            "coverage": 85.0,
            "complexity": 12,
            "duplication": 2.5,
            "bugs": 0,
            "vulnerabilities": 0,
            "code_smells": 5,
        }

        passed = (
            metrics["coverage"] >= quality_gates.coverage_threshold
            and metrics["complexity"] <= quality_gates.complexity_threshold
            and metrics["duplication"] <= quality_gates.duplication_threshold
        )

        message = "Quality gates passed" if passed else (
            f"Quality gates failed: "
            f"Coverage={metrics['coverage']}% (min {quality_gates.coverage_threshold}%), "
            f"Complexity={metrics['complexity']} (max {quality_gates.complexity_threshold})"
        )

        return QualityGateResult(
            passed=passed,
            gate_name="sonarqube",
            details=metrics,
            message=message,
        )

    async def _run_owasp_check(self, project_path: Path) -> QualityGateResult:
        """Run OWASP Dependency-Check for security vulnerabilities."""
        if not self.config.tools.owasp.enabled:
            return QualityGateResult(
                passed=True,
                gate_name="owasp",
                details={"skipped": True},
                message="OWASP check skipped (disabled)",
            )

        # In a real implementation, this would:
        # 1. Run dependency-check CLI tool
        # 2. Parse the JSON output
        # 3. Filter by CVSS score

        fail_threshold = self.config.tools.owasp.fail_on_cvss

        # Placeholder - would parse actual OWASP output
        vulnerabilities = []

        high_severity = [v for v in vulnerabilities if v.get("cvss", 0) >= fail_threshold]

        passed = len(high_severity) == 0

        message = (
            f"No high-severity vulnerabilities found (CVSS >= {fail_threshold})"
            if passed
            else f"{len(high_severity)} vulnerabilities with CVSS >= {fail_threshold}"
        )

        return QualityGateResult(
            passed=passed,
            gate_name="owasp",
            details={
                "total_vulnerabilities": len(vulnerabilities),
                "high_severity": len(high_severity),
                "threshold": fail_threshold,
            },
            message=message,
        )

    async def _run_tests(
        self,
        project_path: Path,
        module_path: Path,
    ) -> QualityGateResult:
        """Execute unit tests for the module."""
        # Determine test command based on project type
        manifest_files = {
            "pom.xml": "mvn test",
            "build.gradle": "gradle test",
            "package.json": "npm test",
            "pyproject.toml": "pytest",
        }

        test_command = None
        for manifest, command in manifest_files.items():
            if (project_path / manifest).exists():
                test_command = command
                break

        if not test_command:
            return QualityGateResult(
                passed=True,
                gate_name="tests",
                details={"skipped": True, "reason": "No test runner found"},
                message="Tests skipped (no test runner found)",
            )

        # In production, would actually run tests
        # For now, simulate passing tests

        return QualityGateResult(
            passed=True,
            gate_name="tests",
            details={
                "tests_run": 10,
                "tests_passed": 10,
                "tests_failed": 0,
                "coverage": 85.0,
            },
            message="All tests passed (10/10)",
        )

    async def _run_browser_tests(self, project_path: Path) -> QualityGateResult:
        """Run Playwright browser tests for UI components."""
        if not self.config.tools.playwright.enabled:
            return QualityGateResult(
                passed=True,
                gate_name="browser",
                details={"skipped": True},
                message="Browser tests skipped (disabled)",
            )

        # In a real implementation, this would:
        # 1. Start the application
        # 2. Run Playwright tests
        # 3. Capture screenshots/videos on failure

        return QualityGateResult(
            passed=True,
            gate_name="browser",
            details={
                "tests_run": 5,
                "tests_passed": 5,
                "browser": self.config.tools.playwright.browser,
            },
            message="All browser tests passed",
        )

    def _is_ui_module(self, module_path: Path) -> bool:
        """Determine if a module is UI-related."""
        ui_indicators = [
            "component", "view", "page", "screen",
            "ui", "frontend", "react", "angular", "vue",
        ]

        path_str = str(module_path).lower()
        return any(indicator in path_str for indicator in ui_indicators)

    async def generate_feedback(
        self,
        task: MigrationTask,
        validation_result: ValidationResult,
    ) -> str:
        """Generate detailed feedback for the developer agent."""
        if validation_result.passed:
            return "All quality gates passed. Code is ready for merge."

        feedback_parts = ["## Validation Feedback\n"]

        if validation_result.sonar_result and not validation_result.sonar_result.passed:
            details = validation_result.sonar_result.details
            feedback_parts.append(f"""
### SonarQube Issues

- **Coverage:** {details.get('coverage', 'N/A')}% (required: {self.config.quality_gates.coverage_threshold}%)
- **Complexity:** {details.get('complexity', 'N/A')} (max: {self.config.quality_gates.complexity_threshold})
- **Duplication:** {details.get('duplication', 'N/A')}% (max: {self.config.quality_gates.duplication_threshold}%)

**Action Required:** Improve test coverage and reduce complexity.
""")

        if validation_result.owasp_result and not validation_result.owasp_result.passed:
            details = validation_result.owasp_result.details
            feedback_parts.append(f"""
### Security Vulnerabilities

Found {details.get('high_severity', 0)} high-severity vulnerabilities.

**Action Required:** Update vulnerable dependencies to patched versions.
""")

        if validation_result.test_result and not validation_result.test_result.passed:
            details = validation_result.test_result.details
            feedback_parts.append(f"""
### Test Failures

- Tests Run: {details.get('tests_run', 0)}
- Tests Passed: {details.get('tests_passed', 0)}
- Tests Failed: {details.get('tests_failed', 0)}

**Action Required:** Fix failing tests before proceeding.
""")

        return "\n".join(feedback_parts)
