"""
Package Registry Client for querying version information from package repositories.

Supports multiple package ecosystems:
- Maven Central (Java)
- PyPI (Python)
- npm (JavaScript/TypeScript)
- NuGet (.NET)
- Go Module Proxy (Go)

Can detect public vs private dependencies and find upgrade paths.
"""

import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any
from packaging import version as pkg_version

import httpx


class RegistryType(str, Enum):
    """Supported package registries."""

    MAVEN_CENTRAL = "maven_central"
    MAVEN_PRIVATE = "maven_private"
    PYPI = "pypi"
    NPM = "npm"
    NUGET = "nuget"
    GO_PROXY = "go_proxy"
    UNKNOWN = "unknown"


@dataclass
class PackageVersion:
    """Information about a package version."""

    version: str
    published_at: datetime | None = None
    is_stable: bool = True
    is_deprecated: bool = False
    requires_java: str | None = None
    requires_python: str | None = None
    requires_dotnet: str | None = None
    download_count: int = 0


@dataclass
class PackageInfo:
    """Full package information from registry."""

    name: str
    registry: RegistryType
    description: str = ""
    latest_version: str | None = None
    all_versions: list[PackageVersion] = field(default_factory=list)
    is_deprecated: bool = False
    deprecation_message: str | None = None
    homepage_url: str | None = None
    repository_url: str | None = None
    license: str | None = None
    last_updated: datetime | None = None

    # For detecting private vs public
    is_public: bool = True
    private_registry_url: str | None = None


@dataclass
class UpgradeRecommendation:
    """Recommendation for upgrading a dependency."""

    current_version: str
    recommended_version: str
    latest_version: str
    is_major_upgrade: bool = False
    breaking_changes_likely: bool = False
    migration_guide_url: str | None = None
    compatible_with_runtime: bool = True
    notes: list[str] = field(default_factory=list)


class PackageRegistryClient:
    """
    Client for querying package registries.

    Supports public registries and can be configured with private registry URLs.
    """

    # Public registry endpoints
    REGISTRY_URLS = {
        RegistryType.MAVEN_CENTRAL: "https://search.maven.org/solrsearch/select",
        RegistryType.PYPI: "https://pypi.org/pypi",
        RegistryType.NPM: "https://registry.npmjs.org",
        RegistryType.NUGET: "https://api.nuget.org/v3",
        RegistryType.GO_PROXY: "https://proxy.golang.org",
    }

    def __init__(
        self,
        private_maven_url: str | None = None,
        private_npm_url: str | None = None,
        private_pypi_url: str | None = None,
        private_nuget_url: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        """
        Initialize with optional private registry URLs.

        Args:
            private_maven_url: Private Maven repository (e.g., Nexus, Artifactory)
            private_npm_url: Private npm registry
            private_pypi_url: Private PyPI server (e.g., DevPI)
            private_nuget_url: Private NuGet feed
            timeout: Request timeout in seconds
        """
        self._private_registries = {
            RegistryType.MAVEN_PRIVATE: private_maven_url,
            RegistryType.NPM: private_npm_url,
            RegistryType.PYPI: private_pypi_url,
            RegistryType.NUGET: private_nuget_url,
        }
        self._client = httpx.AsyncClient(timeout=timeout)

    async def get_package_info(
        self,
        package_name: str,
        language: str,
    ) -> PackageInfo | None:
        """
        Get package information from the appropriate registry.

        Args:
            package_name: Package identifier (e.g., "com.google.guava:guava")
            language: Language/ecosystem identifier

        Returns:
            PackageInfo if found, None otherwise
        """
        registry = self._get_registry_for_language(language)

        if registry == RegistryType.MAVEN_CENTRAL:
            return await self._get_maven_package(package_name)
        elif registry == RegistryType.PYPI:
            return await self._get_pypi_package(package_name)
        elif registry == RegistryType.NPM:
            return await self._get_npm_package(package_name)
        elif registry == RegistryType.NUGET:
            return await self._get_nuget_package(package_name)
        elif registry == RegistryType.GO_PROXY:
            return await self._get_go_package(package_name)

        return None

    async def get_upgrade_recommendation(
        self,
        package_name: str,
        current_version: str,
        language: str,
        target_runtime_version: str | None = None,
    ) -> UpgradeRecommendation | None:
        """
        Get upgrade recommendation for a package.

        Args:
            package_name: Package identifier
            current_version: Currently used version
            language: Language/ecosystem
            target_runtime_version: Target runtime (e.g., "java:17", "python:3.11")

        Returns:
            UpgradeRecommendation if upgrade available
        """
        info = await self.get_package_info(package_name, language)
        if not info or not info.latest_version:
            return None

        if current_version == info.latest_version:
            return None  # Already on latest

        # Determine if major upgrade
        is_major = self._is_major_upgrade(current_version, info.latest_version)

        # Find best compatible version
        recommended = self._find_compatible_version(
            info.all_versions,
            target_runtime_version,
        )

        notes = []
        if info.is_deprecated:
            notes.append(f"⚠️ Package is deprecated: {info.deprecation_message}")
        if is_major:
            notes.append("⚠️ Major version upgrade - review breaking changes")

        return UpgradeRecommendation(
            current_version=current_version,
            recommended_version=recommended or info.latest_version,
            latest_version=info.latest_version,
            is_major_upgrade=is_major,
            breaking_changes_likely=is_major,
            compatible_with_runtime=recommended is not None,
            notes=notes,
        )

    async def check_if_public(
        self,
        package_name: str,
        language: str,
    ) -> tuple[bool, str | None]:
        """
        Check if a package is available in public registries.

        Returns:
            Tuple of (is_public, private_registry_url)
        """
        info = await self.get_package_info(package_name, language)

        if info and info.is_public:
            return (True, None)

        # Check private registries if configured
        private_url = self._get_private_registry_url(language)
        if private_url:
            private_info = await self._check_private_registry(
                package_name, language, private_url
            )
            if private_info:
                return (False, private_url)

        return (False, None)

    async def find_all_dependencies_versions(
        self,
        dependencies: dict[str, str | None],
        language: str,
        target_runtime: str | None = None,
    ) -> dict[str, UpgradeRecommendation | None]:
        """
        Find upgrade recommendations for multiple dependencies.

        Args:
            dependencies: Dict of package_name -> current_version
            language: Language/ecosystem
            target_runtime: Target runtime version

        Returns:
            Dict of package_name -> UpgradeRecommendation
        """
        results = {}

        for package_name, current_version in dependencies.items():
            if current_version:
                results[package_name] = await self.get_upgrade_recommendation(
                    package_name,
                    current_version,
                    language,
                    target_runtime,
                )
            else:
                # Unknown current version, just get latest
                info = await self.get_package_info(package_name, language)
                if info:
                    results[package_name] = UpgradeRecommendation(
                        current_version="unknown",
                        recommended_version=info.latest_version or "unknown",
                        latest_version=info.latest_version or "unknown",
                    )

        return results

    # -------------------------------------------------------------------------
    # Registry-specific implementations
    # -------------------------------------------------------------------------

    async def _get_maven_package(self, package_name: str) -> PackageInfo | None:
        """Query Maven Central for package info."""
        # Parse groupId:artifactId format
        if ":" in package_name:
            group_id, artifact_id = package_name.split(":", 1)
        else:
            # Assume single name is artifactId, search for it
            artifact_id = package_name
            group_id = None

        url = self.REGISTRY_URLS[RegistryType.MAVEN_CENTRAL]

        if group_id:
            query = f"g:{group_id} AND a:{artifact_id}"
        else:
            query = f"a:{artifact_id}"

        params = {
            "q": query,
            "rows": 20,
            "wt": "json",
            "core": "gav",
        }

        try:
            response = await self._client.get(url, params=params)
            if response.status_code != 200:
                return None

            data = response.json()
            docs = data.get("response", {}).get("docs", [])

            if not docs:
                return PackageInfo(
                    name=package_name,
                    registry=RegistryType.MAVEN_CENTRAL,
                    is_public=False,
                )

            # Get latest version
            latest = docs[0]
            versions = [
                PackageVersion(
                    version=doc.get("v", ""),
                    published_at=datetime.fromtimestamp(doc.get("timestamp", 0) / 1000)
                    if doc.get("timestamp")
                    else None,
                )
                for doc in docs
            ]

            return PackageInfo(
                name=package_name,
                registry=RegistryType.MAVEN_CENTRAL,
                latest_version=latest.get("v"),
                all_versions=versions,
                is_public=True,
            )

        except Exception:
            return None

    async def _get_pypi_package(self, package_name: str) -> PackageInfo | None:
        """Query PyPI for package info."""
        url = f"{self.REGISTRY_URLS[RegistryType.PYPI]}/{package_name}/json"

        try:
            response = await self._client.get(url)
            if response.status_code == 404:
                return PackageInfo(
                    name=package_name,
                    registry=RegistryType.PYPI,
                    is_public=False,
                )

            if response.status_code != 200:
                return None

            data = response.json()
            info = data.get("info", {})
            releases = data.get("releases", {})

            versions = []
            for ver, release_info in releases.items():
                if release_info:
                    versions.append(
                        PackageVersion(
                            version=ver,
                            published_at=datetime.fromisoformat(
                                release_info[0].get("upload_time", "").replace("Z", "+00:00")
                            )
                            if release_info[0].get("upload_time")
                            else None,
                            requires_python=release_info[0].get("requires_python"),
                        )
                    )

            return PackageInfo(
                name=package_name,
                registry=RegistryType.PYPI,
                description=info.get("summary", ""),
                latest_version=info.get("version"),
                all_versions=sorted(versions, key=lambda v: v.version, reverse=True),
                homepage_url=info.get("home_page"),
                repository_url=info.get("project_urls", {}).get("Source"),
                license=info.get("license"),
                is_public=True,
            )

        except Exception:
            return None

    async def _get_npm_package(self, package_name: str) -> PackageInfo | None:
        """Query npm registry for package info."""
        url = f"{self.REGISTRY_URLS[RegistryType.NPM]}/{package_name}"

        try:
            response = await self._client.get(url)
            if response.status_code == 404:
                return PackageInfo(
                    name=package_name,
                    registry=RegistryType.NPM,
                    is_public=False,
                )

            if response.status_code != 200:
                return None

            data = response.json()

            # Get versions
            versions_data = data.get("versions", {})
            versions = [
                PackageVersion(
                    version=ver,
                    is_deprecated=bool(ver_info.get("deprecated")),
                )
                for ver, ver_info in versions_data.items()
            ]

            dist_tags = data.get("dist-tags", {})
            latest = dist_tags.get("latest")

            return PackageInfo(
                name=package_name,
                registry=RegistryType.NPM,
                description=data.get("description", ""),
                latest_version=latest,
                all_versions=versions,
                is_deprecated=bool(data.get("deprecated")),
                deprecation_message=data.get("deprecated"),
                homepage_url=data.get("homepage"),
                repository_url=data.get("repository", {}).get("url")
                if isinstance(data.get("repository"), dict)
                else data.get("repository"),
                license=data.get("license"),
                is_public=True,
            )

        except Exception:
            return None

    async def _get_nuget_package(self, package_name: str) -> PackageInfo | None:
        """Query NuGet for package info."""
        # NuGet uses a service index approach
        base_url = self.REGISTRY_URLS[RegistryType.NUGET]
        url = f"{base_url}-flatcontainer/{package_name.lower()}/index.json"

        try:
            response = await self._client.get(url)
            if response.status_code == 404:
                return PackageInfo(
                    name=package_name,
                    registry=RegistryType.NUGET,
                    is_public=False,
                )

            if response.status_code != 200:
                return None

            data = response.json()
            version_list = data.get("versions", [])

            versions = [
                PackageVersion(version=v, is_stable=not self._is_prerelease(v))
                for v in version_list
            ]

            latest = version_list[-1] if version_list else None

            return PackageInfo(
                name=package_name,
                registry=RegistryType.NUGET,
                latest_version=latest,
                all_versions=versions,
                is_public=True,
            )

        except Exception:
            return None

    async def _get_go_package(self, package_name: str) -> PackageInfo | None:
        """Query Go module proxy for package info."""
        url = f"{self.REGISTRY_URLS[RegistryType.GO_PROXY]}/{package_name}/@v/list"

        try:
            response = await self._client.get(url)
            if response.status_code == 404:
                return PackageInfo(
                    name=package_name,
                    registry=RegistryType.GO_PROXY,
                    is_public=False,
                )

            if response.status_code != 200:
                return None

            version_list = response.text.strip().split("\n")
            versions = [PackageVersion(version=v) for v in version_list if v]

            latest = version_list[-1] if version_list else None

            return PackageInfo(
                name=package_name,
                registry=RegistryType.GO_PROXY,
                latest_version=latest,
                all_versions=versions,
                is_public=True,
            )

        except Exception:
            return None

    async def _check_private_registry(
        self,
        package_name: str,
        language: str,
        registry_url: str,
    ) -> PackageInfo | None:
        """Check a private registry for a package."""
        # Implementation depends on registry type (Nexus, Artifactory, etc.)
        # This is a placeholder - would need to implement per-registry protocols
        return None

    # -------------------------------------------------------------------------
    # Helper methods
    # -------------------------------------------------------------------------

    def _get_registry_for_language(self, language: str) -> RegistryType:
        """Map language to registry type."""
        mapping = {
            "java": RegistryType.MAVEN_CENTRAL,
            "kotlin": RegistryType.MAVEN_CENTRAL,
            "scala": RegistryType.MAVEN_CENTRAL,
            "python": RegistryType.PYPI,
            "javascript": RegistryType.NPM,
            "typescript": RegistryType.NPM,
            "csharp": RegistryType.NUGET,
            "dotnet": RegistryType.NUGET,
            "fsharp": RegistryType.NUGET,
            "go": RegistryType.GO_PROXY,
        }
        return mapping.get(language.lower(), RegistryType.UNKNOWN)

    def _get_private_registry_url(self, language: str) -> str | None:
        """Get configured private registry URL for language."""
        registry = self._get_registry_for_language(language)
        return self._private_registries.get(registry)

    def _is_major_upgrade(self, current: str, target: str) -> bool:
        """Check if upgrade is a major version change."""
        try:
            current_ver = pkg_version.parse(current)
            target_ver = pkg_version.parse(target)

            # Compare major versions
            if hasattr(current_ver, "major") and hasattr(target_ver, "major"):
                return target_ver.major > current_ver.major

            # Fall back to string comparison of first number
            current_major = re.match(r"(\d+)", current)
            target_major = re.match(r"(\d+)", target)

            if current_major and target_major:
                return int(target_major.group(1)) > int(current_major.group(1))

        except Exception:
            pass

        return False

    def _is_prerelease(self, version: str) -> bool:
        """Check if version is a prerelease."""
        prerelease_markers = ["-alpha", "-beta", "-rc", "-preview", "-dev"]
        return any(marker in version.lower() for marker in prerelease_markers)

    def _find_compatible_version(
        self,
        versions: list[PackageVersion],
        target_runtime: str | None,
    ) -> str | None:
        """Find the latest version compatible with target runtime."""
        if not target_runtime or not versions:
            return versions[0].version if versions else None

        # Parse runtime requirement (e.g., "java:17", "python:3.11")
        if ":" in target_runtime:
            runtime_type, runtime_version = target_runtime.split(":", 1)
        else:
            return versions[0].version

        for ver in versions:
            if runtime_type == "java" and ver.requires_java:
                if self._version_compatible(runtime_version, ver.requires_java):
                    return ver.version
            elif runtime_type == "python" and ver.requires_python:
                if self._version_compatible(runtime_version, ver.requires_python):
                    return ver.version
            elif runtime_type in ("dotnet", "csharp") and ver.requires_dotnet:
                if self._version_compatible(runtime_version, ver.requires_dotnet):
                    return ver.version

        return versions[0].version  # Default to latest

    def _version_compatible(self, runtime: str, requires: str) -> bool:
        """Check if runtime version satisfies requirement."""
        # Simplified check - would need proper version specifier parsing
        try:
            runtime_ver = pkg_version.parse(runtime)
            # Handle common patterns like ">=3.8", ">=17", etc.
            match = re.match(r">=?(\d+\.?\d*)", requires)
            if match:
                min_ver = pkg_version.parse(match.group(1))
                return runtime_ver >= min_ver
        except Exception:
            pass

        return True  # Assume compatible if can't determine

    async def close(self) -> None:
        """Close the HTTP client."""
        await self._client.aclose()
