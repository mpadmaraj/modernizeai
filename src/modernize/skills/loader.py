"""
Skill Loader for dynamic agent skill injection.

Skills are structured Markdown files containing procedures and examples
that are injected into agent system prompts based on the detected tech stack.
"""

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class Skill:
    """A loaded skill definition."""

    name: str
    description: str
    procedure: str
    examples: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    file_path: Path | None = None

    def to_prompt(self) -> str:
        """Convert skill to prompt format for injection."""
        prompt = f"""## Skill: {self.name}

{self.description}

### Procedure

{self.procedure}
"""

        if self.examples:
            prompt += "\n### Examples\n\n"
            for i, example in enumerate(self.examples, 1):
                prompt += f"**Example {i}:**\n{example}\n\n"

        return prompt


class SkillLoader:
    """
    Loader for agent skills.

    Skills are loaded from Markdown files with a specific format:

    ```markdown
    ---
    name: skill-name
    description: What this skill does
    tags: [tag1, tag2]
    ---

    ## Procedure

    Step-by-step instructions...

    ## Examples

    ### Example 1

    Input/output examples...
    ```
    """

    def __init__(self, skills_directory: Path) -> None:
        """
        Initialize the skill loader.

        Args:
            skills_directory: Path to the skills directory
        """
        self.skills_directory = Path(skills_directory)
        self._cache: dict[str, Skill] = {}

    def discover_skills(self) -> list[str]:
        """
        Discover available skills.

        Returns:
            List of skill names (from filenames)
        """
        if not self.skills_directory.exists():
            return []

        skills = []
        for path in self.skills_directory.glob("*.md"):
            if path.name.lower() != "readme.md":
                skill_name = path.stem
                skills.append(skill_name)

        return skills

    def load_skill(self, name: str) -> Skill | None:
        """
        Load a skill by name.

        Args:
            name: Skill name (filename without .md)

        Returns:
            Loaded Skill, or None if not found
        """
        # Check cache
        if name in self._cache:
            return self._cache[name]

        # Find skill file
        skill_path = self.skills_directory / f"{name}.md"
        if not skill_path.exists():
            logger.warning(f"Skill not found: {name}")
            return None

        # Parse skill file
        skill = self._parse_skill_file(skill_path)

        if skill:
            self._cache[name] = skill
            logger.info(f"Loaded skill: {name}")

        return skill

    def find_skills_for_tech_stack(
        self,
        language: str,
        frameworks: list[str],
    ) -> list[str]:
        """
        Find relevant skills based on tech stack.

        Args:
            language: Primary language (java, python, etc.)
            frameworks: List of frameworks detected

        Returns:
            List of matching skill names
        """
        all_skills = self.discover_skills()
        matching = []

        # Keywords to match against
        keywords = [language.lower()] + [f.lower() for f in frameworks]

        for skill_name in all_skills:
            skill = self.load_skill(skill_name)
            if skill:
                # Check tags
                skill_tags = [t.lower() for t in skill.tags]
                if any(kw in skill_tags for kw in keywords):
                    matching.append(skill_name)
                    continue

                # Check skill name
                if any(kw in skill_name.lower() for kw in keywords):
                    matching.append(skill_name)

        return matching

    def get_skills_for_agent(
        self,
        agent_type: str,
        language: str,
        frameworks: list[str],
    ) -> list[Skill]:
        """
        Get skills appropriate for an agent and tech stack.

        Args:
            agent_type: Type of agent (architect, developer, validator)
            language: Primary language
            frameworks: Detected frameworks

        Returns:
            List of loaded Skills
        """
        skill_names = self.find_skills_for_tech_stack(language, frameworks)

        # Filter by agent type if specified in tags
        skills = []
        for name in skill_names:
            skill = self.load_skill(name)
            if skill:
                # Check if skill is applicable to this agent type
                if not skill.tags or agent_type in skill.tags:
                    skills.append(skill)

        return skills

    def _parse_skill_file(self, path: Path) -> Skill | None:
        """Parse a skill file."""
        try:
            content = path.read_text(encoding="utf-8")
        except Exception as e:
            logger.error(f"Failed to read skill file {path}: {e}")
            return None

        # Parse frontmatter
        frontmatter_match = re.match(
            r"^---\s*\n(.*?)\n---\s*\n",
            content,
            re.DOTALL,
        )

        name = path.stem
        description = ""
        tags: list[str] = []

        body = content

        if frontmatter_match:
            frontmatter = frontmatter_match.group(1)
            body = content[frontmatter_match.end():]

            # Parse YAML-like frontmatter
            for line in frontmatter.split("\n"):
                if ":" in line:
                    key, value = line.split(":", 1)
                    key = key.strip().lower()
                    value = value.strip()

                    if key == "name":
                        name = value
                    elif key == "description":
                        description = value
                    elif key == "tags":
                        # Parse tags list
                        tags = re.findall(r"\w+", value)

        # Parse body sections
        sections = self._parse_sections(body)

        procedure = sections.get("procedure", "")
        examples_text = sections.get("examples", "")

        # Split examples
        examples = []
        if examples_text:
            example_parts = re.split(r"###\s+Example\s+\d+", examples_text)
            examples = [e.strip() for e in example_parts if e.strip()]

        return Skill(
            name=name,
            description=description,
            procedure=procedure,
            examples=examples,
            tags=tags,
            file_path=path,
        )

    def _parse_sections(self, content: str) -> dict[str, str]:
        """Parse markdown sections into a dictionary."""
        sections: dict[str, str] = {}
        current_section = ""
        current_content = []

        for line in content.split("\n"):
            if line.startswith("## "):
                # Save previous section
                if current_section:
                    sections[current_section] = "\n".join(current_content).strip()

                # Start new section
                current_section = line[3:].strip().lower()
                current_content = []
            else:
                current_content.append(line)

        # Save last section
        if current_section:
            sections[current_section] = "\n".join(current_content).strip()

        return sections

    def clear_cache(self) -> None:
        """Clear the skill cache."""
        self._cache.clear()
