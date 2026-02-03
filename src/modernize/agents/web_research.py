"""
Web Research Agent for researching alternatives and best practices.

Uses web search to:
- Find alternatives to deprecated libraries
- Research migration guides
- Identify best practices for modernization
- Verify compatibility information
"""

import re
from dataclasses import dataclass, field
from typing import Any

import httpx


@dataclass
class ResearchResult:
    """Result of a web research query."""

    query: str
    summary: str
    recommendations: list[str] = field(default_factory=list)
    sources: list[dict[str, str]] = field(default_factory=list)
    confidence: float = 0.0


class WebResearchAgent:
    """
    Agent for conducting web research on dependencies and alternatives.

    Can be configured with different search backends:
    - Direct API calls to search engines
    - LLM with web search tools
    - Custom research endpoints
    """

    def __init__(
        self,
        llm_client: Any | None = None,
        search_api_key: str | None = None,
    ) -> None:
        self._llm = llm_client
        self._search_api_key = search_api_key
        self._http_client = httpx.AsyncClient(timeout=30.0)

    async def research_dependency_alternative(
        self,
        dependency_name: str,
        language: str,
        context: str | None = None,
    ) -> ResearchResult:
        """
        Research alternatives for a deprecated/problematic dependency.

        Args:
            dependency_name: Name of the dependency to replace
            language: Programming language/ecosystem
            context: Optional context about how it's used

        Returns:
            ResearchResult with alternatives and recommendations
        """
        # Build search queries
        queries = [
            f"{dependency_name} alternative {language} 2024",
            f"migrate from {dependency_name} {language}",
            f"{dependency_name} deprecated replacement",
        ]

        # Aggregate results
        all_alternatives: list[str] = []
        all_sources: list[dict[str, str]] = []

        for query in queries[:2]:  # Limit queries
            results = await self._search(query)
            alternatives = self._extract_library_names(results, language)
            all_alternatives.extend(alternatives)
            all_sources.extend(results[:3])

        # Deduplicate and rank
        ranked_alternatives = self._rank_alternatives(
            list(set(all_alternatives)),
            dependency_name,
        )

        # Generate summary using LLM if available
        summary = await self._generate_summary(
            dependency_name,
            ranked_alternatives,
            context,
        )

        return ResearchResult(
            query=f"alternative to {dependency_name}",
            summary=summary,
            recommendations=ranked_alternatives[:5],
            sources=all_sources[:5],
            confidence=0.8 if ranked_alternatives else 0.3,
        )

    async def research_migration_guide(
        self,
        from_library: str,
        to_library: str,
        language: str,
    ) -> ResearchResult:
        """Research migration guide between two libraries."""
        query = f"migrate from {from_library} to {to_library} {language} guide"

        results = await self._search(query)

        # Find official documentation
        official_sources = [
            r for r in results
            if any(kw in r.get("url", "").lower() for kw in ["github", "docs", "official"])
        ]

        summary = f"Migration from {from_library} to {to_library}"
        if official_sources:
            summary += f"\n\nOfficial guide: {official_sources[0].get('url', '')}"

        return ResearchResult(
            query=query,
            summary=summary,
            sources=results[:5],
            confidence=0.7 if official_sources else 0.4,
        )

    async def check_library_status(
        self,
        library_name: str,
        language: str,
    ) -> dict[str, Any]:
        """
        Check current status of a library (active, deprecated, EOL).

        Returns status information from package registries.
        """
        registry_urls = {
            "python": f"https://pypi.org/pypi/{library_name}/json",
            "javascript": f"https://registry.npmjs.org/{library_name}",
            "java": f"https://search.maven.org/solrsearch/select?q=a:{library_name}",
        }

        url = registry_urls.get(language)
        if not url:
            return {"status": "unknown", "reason": "Unsupported language"}

        try:
            response = await self._http_client.get(url)
            if response.status_code == 200:
                data = response.json()
                return self._parse_registry_response(data, language)
            elif response.status_code == 404:
                return {"status": "not_found", "reason": "Package not in registry"}
        except Exception as e:
            return {"status": "error", "reason": str(e)}

        return {"status": "unknown"}

    async def _search(self, query: str) -> list[dict[str, str]]:
        """
        Perform web search.

        In production, would use a real search API.
        """
        # Placeholder - would integrate with actual search API
        # Options: Google Custom Search, Bing API, SerpAPI, Brave Search
        return []

    def _extract_library_names(
        self,
        search_results: list[dict[str, str]],
        language: str,
    ) -> list[str]:
        """Extract library names from search result snippets."""
        libraries = []

        # Language-specific patterns
        patterns = {
            "python": r"\b([a-z][a-z0-9_-]+)\b",
            "javascript": r"\b(@?[a-z][a-z0-9-]+(?:/[a-z0-9-]+)?)\b",
            "java": r"\b([a-z]+\.[a-z.]+)\b",
        }

        pattern = patterns.get(language, r"\b([a-z][a-z0-9_-]+)\b")

        for result in search_results:
            text = result.get("snippet", "") + " " + result.get("title", "")
            matches = re.findall(pattern, text.lower())
            libraries.extend(matches)

        return libraries

    def _rank_alternatives(
        self,
        alternatives: list[str],
        original: str,
    ) -> list[str]:
        """Rank alternatives by relevance and popularity."""
        # Filter out the original dependency
        filtered = [a for a in alternatives if a.lower() != original.lower()]

        # In production, would use download counts, GitHub stars, etc.
        # For now, return as-is
        return filtered

    async def _generate_summary(
        self,
        dependency_name: str,
        alternatives: list[str],
        context: str | None,
    ) -> str:
        """Generate a summary using LLM if available."""
        if not self._llm:
            if alternatives:
                return (
                    f"Consider replacing '{dependency_name}' with one of: "
                    f"{', '.join(alternatives[:3])}. "
                    "Research each alternative for compatibility with your use case."
                )
            return f"No clear alternatives found for '{dependency_name}'. Manual research recommended."

        # Use LLM for summary
        prompt = f"""Summarize the best alternatives to {dependency_name}.
        
Alternatives found: {', '.join(alternatives)}

Context: {context or 'General usage'}

Provide a brief recommendation."""

        response = await self._llm.ainvoke(prompt)
        return response.content

    def _parse_registry_response(
        self,
        data: dict,
        language: str,
    ) -> dict[str, Any]:
        """Parse package registry response for status info."""
        if language == "python":
            info = data.get("info", {})
            classifiers = info.get("classifiers", [])

            if any("Development Status :: 7 - Inactive" in c for c in classifiers):
                return {"status": "inactive", "deprecated": True}

            return {
                "status": "active",
                "latest_version": info.get("version"),
                "requires_python": info.get("requires_python"),
            }

        elif language == "javascript":
            if data.get("deprecated"):
                return {
                    "status": "deprecated",
                    "deprecated": True,
                    "deprecation_message": data.get("deprecated"),
                }

            return {
                "status": "active",
                "latest_version": data.get("dist-tags", {}).get("latest"),
            }

        return {"status": "unknown"}

    async def close(self) -> None:
        """Close HTTP client."""
        await self._http_client.aclose()
