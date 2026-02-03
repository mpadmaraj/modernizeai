"""Agent system for the Agentic Modernization Framework."""

from modernize.agents.base import BaseAgent
from modernize.agents.architect import ArchitectAgent
from modernize.agents.developer import DeveloperAgent
from modernize.agents.validator import ValidatorAgent
from modernize.agents.dependency_analyzer import (
    DependencyAnalyzer,
    DependencyAnalysisResult,
    DependencyIssue,
    DependencyRisk,
    DependencyCategory,
)
from modernize.agents.web_research import WebResearchAgent, ResearchResult
from modernize.agents.registry_client import (
    PackageRegistryClient,
    PackageInfo,
    PackageVersion,
    UpgradeRecommendation,
    RegistryType,
)

__all__ = [
    "BaseAgent",
    "ArchitectAgent",
    "DeveloperAgent",
    "ValidatorAgent",
    "DependencyAnalyzer",
    "DependencyAnalysisResult",
    "DependencyIssue",
    "DependencyRisk",
    "DependencyCategory",
    "WebResearchAgent",
    "ResearchResult",
    "PackageRegistryClient",
    "PackageInfo",
    "PackageVersion",
    "UpgradeRecommendation",
    "RegistryType",
]

