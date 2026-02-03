"""
Configuration module for the Agentic Modernization Framework.

Handles loading and validation of modernization strategy configurations
from YAML files using Pydantic models.
"""

from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings


class QualityGatesConfig(BaseModel):
    """Configuration for quality gate thresholds."""

    coverage_threshold: float = Field(
        default=80.0,
        ge=0.0,
        le=100.0,
        description="Minimum code coverage percentage for new code",
    )
    complexity_threshold: int = Field(
        default=15,
        ge=1,
        le=100,
        description="Maximum cognitive complexity per function",
    )
    duplication_threshold: float = Field(
        default=3.0,
        ge=0.0,
        le=100.0,
        description="Maximum code duplication percentage",
    )
    cvss_fail_threshold: float = Field(
        default=7.0,
        ge=0.0,
        le=10.0,
        description="CVSS score threshold to fail OWASP check",
    )


class SonarQubeConfig(BaseModel):
    """SonarQube integration configuration."""

    enabled: bool = True
    url: str = Field(default="http://localhost:9000")
    token: str | None = Field(default=None, description="API token (can use env var)")
    project_key_prefix: str = Field(default="modernize")


class OWASPConfig(BaseModel):
    """OWASP Dependency-Check configuration."""

    enabled: bool = True
    fail_on_cvss: float = Field(default=7.0, ge=0.0, le=10.0)
    suppression_file: Path | None = None


class PlaywrightConfig(BaseModel):
    """Playwright browser testing configuration."""

    enabled: bool = True
    browser: str = Field(default="chromium", pattern="^(chromium|firefox|webkit)$")
    headless: bool = True
    timeout_ms: int = Field(default=30000, ge=1000)


class ToolsConfig(BaseModel):
    """External tools configuration."""

    sonarqube: SonarQubeConfig = Field(default_factory=SonarQubeConfig)
    owasp: OWASPConfig = Field(default_factory=OWASPConfig)
    playwright: PlaywrightConfig = Field(default_factory=PlaywrightConfig)


class LLMConfig(BaseModel):
    """LLM provider configuration."""

    provider: str = Field(default="openai", pattern="^(openai|anthropic|azure|ollama)$")
    model: str = Field(default="gpt-4-turbo-preview")
    temperature: float = Field(default=0.1, ge=0.0, le=2.0)
    max_tokens: int = Field(default=4096, ge=256)
    api_key: str | None = Field(default=None, description="API key (can use env var)")


class ModernizationConfig(BaseModel):
    """Main modernization strategy configuration."""

    # Target architecture
    target_architecture: str = Field(
        default="microservices",
        description="Target architecture pattern",
    )
    target_framework: str | None = Field(
        default=None,
        description="Target framework (e.g., spring-boot-3, fastapi)",
    )
    target_language_version: str | None = Field(
        default=None,
        description="Target language version (e.g., java-21, python-3.12)",
    )

    # Execution settings
    parallel_agents: int = Field(
        default=2,
        ge=1,
        le=8,
        description="Number of parallel developer agents",
    )
    worktree_base_dir: Path = Field(
        default=Path(".worktrees"),
        description="Base directory for git worktrees",
    )
    sandbox_enabled: bool = Field(
        default=True,
        description="Enable Docker sandbox for command execution",
    )

    # Quality and tools
    quality_gates: QualityGatesConfig = Field(default_factory=QualityGatesConfig)
    tools: ToolsConfig = Field(default_factory=ToolsConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)

    # Human-in-the-loop settings
    require_plan_approval: bool = Field(
        default=True,
        description="Require human approval before execution phase",
    )
    require_module_review: bool = Field(
        default=False,
        description="Require review for each module before coding",
    )
    auto_merge: bool = Field(
        default=False,
        description="Automatically merge successful branches",
    )

    # Skills
    skills_directory: Path = Field(
        default=Path("skills"),
        description="Path to skills directory",
    )
    enabled_skills: list[str] = Field(
        default_factory=list,
        description="Explicitly enabled skills (empty = auto-detect)",
    )

    @field_validator("target_architecture")
    @classmethod
    def validate_architecture(cls, v: str) -> str:
        valid = {"microservices", "modular-monolith", "serverless", "event-driven"}
        if v.lower() not in valid:
            raise ValueError(f"target_architecture must be one of: {valid}")
        return v.lower()


class EnvironmentSettings(BaseSettings):
    """Environment-based settings (loaded from env vars)."""

    openai_api_key: str | None = Field(default=None, alias="OPENAI_API_KEY")
    anthropic_api_key: str | None = Field(default=None, alias="ANTHROPIC_API_KEY")
    sonar_token: str | None = Field(default=None, alias="SONAR_TOKEN")
    langsmith_api_key: str | None = Field(default=None, alias="LANGSMITH_API_KEY")
    langsmith_project: str = Field(default="modernize", alias="LANGSMITH_PROJECT")

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


def load_config(config_path: Path) -> ModernizationConfig:
    """
    Load modernization configuration from a YAML file.

    Args:
        config_path: Path to the YAML configuration file

    Returns:
        ModernizationConfig instance

    Raises:
        FileNotFoundError: If config file doesn't exist
        ValueError: If config is invalid
    """
    if not config_path.exists():
        raise FileNotFoundError(f"Configuration file not found: {config_path}")

    with open(config_path, encoding="utf-8") as f:
        raw_config = yaml.safe_load(f)

    if raw_config is None:
        raw_config = {}

    return ModernizationConfig(**raw_config)


def save_config(config: ModernizationConfig, output_path: Path) -> None:
    """
    Save modernization configuration to a YAML file.

    Args:
        config: Configuration to save
        output_path: Path to write the YAML file
    """
    config_dict = config.model_dump(mode="json", exclude_none=True)

    with open(output_path, "w", encoding="utf-8") as f:
        yaml.dump(config_dict, f, default_flow_style=False, sort_keys=False)


def get_environment_settings() -> EnvironmentSettings:
    """
    Load environment settings from env vars and .env file.

    Returns:
        EnvironmentSettings instance
    """
    return EnvironmentSettings()


def merge_config_with_env(
    config: ModernizationConfig,
    env: EnvironmentSettings,
) -> ModernizationConfig:
    """
    Merge configuration with environment settings.

    Environment variables take precedence for sensitive values like API keys.

    Args:
        config: Base configuration
        env: Environment settings

    Returns:
        Updated configuration
    """
    # Merge LLM API key
    if env.openai_api_key and config.llm.provider == "openai":
        config.llm.api_key = env.openai_api_key
    elif env.anthropic_api_key and config.llm.provider == "anthropic":
        config.llm.api_key = env.anthropic_api_key

    # Merge SonarQube token
    if env.sonar_token:
        config.tools.sonarqube.token = env.sonar_token

    return config
