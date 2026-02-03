"""
Filesystem MCP Server for file operations.

Provides tools for reading, writing, searching, and navigating
the filesystem during modernization.
"""

import re
import subprocess
from pathlib import Path
from typing import Any

import aiofiles

from modernize.mcp.protocol import (
    MCPServer,
    Resource,
    ResourceType,
    Tool,
    ToolParameter,
    ToolParameterType,
    ToolResult,
)


class FilesystemServer(MCPServer):
    """
    MCP server for filesystem operations.

    Tools:
    - read_file: Read file content
    - write_file: Write content to file
    - list_directory: List directory contents
    - search_files: Search for files by pattern
    - grep_search: Search file contents with ripgrep
    - get_file_info: Get file metadata
    """

    def __init__(
        self,
        root_dir: Path | None = None,
        allowed_extensions: list[str] | None = None,
    ) -> None:
        """
        Initialize the filesystem server.

        Args:
            root_dir: Root directory to restrict operations to
            allowed_extensions: List of allowed file extensions (None = all)
        """
        self._root_dir = Path(root_dir) if root_dir else None
        self._allowed_extensions = allowed_extensions

    @property
    def name(self) -> str:
        return "filesystem"

    @property
    def description(self) -> str:
        return "File system operations for reading, writing, and searching files"

    async def list_tools(self) -> list[Tool]:
        return [
            Tool(
                name="read_file",
                description="Read the contents of a file",
                category="filesystem",
                parameters=[
                    ToolParameter(
                        name="path",
                        type=ToolParameterType.STRING,
                        description="Path to the file to read",
                        required=True,
                    ),
                    ToolParameter(
                        name="encoding",
                        type=ToolParameterType.STRING,
                        description="File encoding",
                        default="utf-8",
                    ),
                ],
            ),
            Tool(
                name="write_file",
                description="Write content to a file",
                category="filesystem",
                requires_approval=True,
                parameters=[
                    ToolParameter(
                        name="path",
                        type=ToolParameterType.STRING,
                        description="Path to the file to write",
                        required=True,
                    ),
                    ToolParameter(
                        name="content",
                        type=ToolParameterType.STRING,
                        description="Content to write",
                        required=True,
                    ),
                    ToolParameter(
                        name="create_dirs",
                        type=ToolParameterType.BOOLEAN,
                        description="Create parent directories if they don't exist",
                        default=True,
                    ),
                ],
            ),
            Tool(
                name="list_directory",
                description="List contents of a directory",
                category="filesystem",
                parameters=[
                    ToolParameter(
                        name="path",
                        type=ToolParameterType.STRING,
                        description="Directory path",
                        required=True,
                    ),
                    ToolParameter(
                        name="recursive",
                        type=ToolParameterType.BOOLEAN,
                        description="List recursively",
                        default=False,
                    ),
                    ToolParameter(
                        name="max_depth",
                        type=ToolParameterType.INTEGER,
                        description="Maximum recursion depth",
                        default=3,
                    ),
                ],
            ),
            Tool(
                name="search_files",
                description="Search for files by name pattern (glob)",
                category="filesystem",
                parameters=[
                    ToolParameter(
                        name="directory",
                        type=ToolParameterType.STRING,
                        description="Directory to search in",
                        required=True,
                    ),
                    ToolParameter(
                        name="pattern",
                        type=ToolParameterType.STRING,
                        description="Glob pattern (e.g., '*.java', '**/*.py')",
                        required=True,
                    ),
                ],
            ),
            Tool(
                name="grep_search",
                description="Search file contents using ripgrep",
                category="filesystem",
                parameters=[
                    ToolParameter(
                        name="directory",
                        type=ToolParameterType.STRING,
                        description="Directory to search in",
                        required=True,
                    ),
                    ToolParameter(
                        name="query",
                        type=ToolParameterType.STRING,
                        description="Search pattern (regex supported)",
                        required=True,
                    ),
                    ToolParameter(
                        name="file_pattern",
                        type=ToolParameterType.STRING,
                        description="File pattern to filter (e.g., '*.java')",
                    ),
                    ToolParameter(
                        name="case_insensitive",
                        type=ToolParameterType.BOOLEAN,
                        description="Case insensitive search",
                        default=False,
                    ),
                ],
            ),
            Tool(
                name="get_file_info",
                description="Get metadata about a file",
                category="filesystem",
                parameters=[
                    ToolParameter(
                        name="path",
                        type=ToolParameterType.STRING,
                        description="Path to the file",
                        required=True,
                    ),
                ],
            ),
        ]

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        try:
            if name == "read_file":
                return await self._read_file(
                    arguments["path"],
                    arguments.get("encoding", "utf-8"),
                )
            elif name == "write_file":
                return await self._write_file(
                    arguments["path"],
                    arguments["content"],
                    arguments.get("create_dirs", True),
                )
            elif name == "list_directory":
                return await self._list_directory(
                    arguments["path"],
                    arguments.get("recursive", False),
                    arguments.get("max_depth", 3),
                )
            elif name == "search_files":
                return await self._search_files(
                    arguments["directory"],
                    arguments["pattern"],
                )
            elif name == "grep_search":
                return await self._grep_search(
                    arguments["directory"],
                    arguments["query"],
                    arguments.get("file_pattern"),
                    arguments.get("case_insensitive", False),
                )
            elif name == "get_file_info":
                return await self._get_file_info(arguments["path"])
            else:
                return ToolResult.error_result(f"Unknown tool: {name}")
        except Exception as e:
            return ToolResult.error_result(str(e))

    def _validate_path(self, path: Path) -> None:
        """Validate that a path is within the allowed root."""
        if self._root_dir:
            resolved = path.resolve()
            if not str(resolved).startswith(str(self._root_dir.resolve())):
                raise ValueError(f"Path {path} is outside allowed root directory")

        if self._allowed_extensions:
            if path.suffix.lstrip(".") not in self._allowed_extensions:
                raise ValueError(f"File extension {path.suffix} is not allowed")

    async def _read_file(self, path: str, encoding: str) -> ToolResult:
        file_path = Path(path)
        self._validate_path(file_path)

        if not file_path.exists():
            return ToolResult.error_result(f"File not found: {path}")

        if not file_path.is_file():
            return ToolResult.error_result(f"Not a file: {path}")

        async with aiofiles.open(file_path, encoding=encoding) as f:
            content = await f.read()

        return ToolResult.success_result({
            "content": content,
            "path": str(file_path),
            "size": file_path.stat().st_size,
            "lines": content.count("\n") + 1,
        })

    async def _write_file(
        self,
        path: str,
        content: str,
        create_dirs: bool,
    ) -> ToolResult:
        file_path = Path(path)
        self._validate_path(file_path)

        if create_dirs:
            file_path.parent.mkdir(parents=True, exist_ok=True)

        async with aiofiles.open(file_path, "w", encoding="utf-8") as f:
            await f.write(content)

        return ToolResult.success_result({
            "path": str(file_path),
            "size": len(content.encode("utf-8")),
            "created": True,
        })

    async def _list_directory(
        self,
        path: str,
        recursive: bool,
        max_depth: int,
    ) -> ToolResult:
        dir_path = Path(path)

        if not dir_path.exists():
            return ToolResult.error_result(f"Directory not found: {path}")

        if not dir_path.is_dir():
            return ToolResult.error_result(f"Not a directory: {path}")

        entries = []

        def scan_dir(current: Path, depth: int) -> None:
            if recursive and depth > max_depth:
                return

            try:
                for entry in current.iterdir():
                    entry_info = {
                        "name": entry.name,
                        "path": str(entry),
                        "type": "directory" if entry.is_dir() else "file",
                    }

                    if entry.is_file():
                        entry_info["size"] = entry.stat().st_size

                    entries.append(entry_info)

                    if recursive and entry.is_dir():
                        scan_dir(entry, depth + 1)
            except PermissionError:
                pass

        scan_dir(dir_path, 0)

        return ToolResult.success_result({
            "path": str(dir_path),
            "entries": entries,
            "count": len(entries),
        })

    async def _search_files(self, directory: str, pattern: str) -> ToolResult:
        dir_path = Path(directory)

        if not dir_path.exists():
            return ToolResult.error_result(f"Directory not found: {directory}")

        matches = list(dir_path.glob(pattern))

        return ToolResult.success_result({
            "pattern": pattern,
            "directory": str(dir_path),
            "matches": [str(m) for m in matches],
            "count": len(matches),
        })

    async def _grep_search(
        self,
        directory: str,
        query: str,
        file_pattern: str | None,
        case_insensitive: bool,
    ) -> ToolResult:
        dir_path = Path(directory)

        if not dir_path.exists():
            return ToolResult.error_result(f"Directory not found: {directory}")

        # Build ripgrep command
        cmd = ["rg", "--json", "-n"]

        if case_insensitive:
            cmd.append("-i")

        if file_pattern:
            cmd.extend(["-g", file_pattern])

        cmd.extend([query, str(dir_path)])

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=60,
            )

            # Parse JSON output
            matches = []
            for line in result.stdout.strip().split("\n"):
                if line:
                    import json
                    data = json.loads(line)
                    if data.get("type") == "match":
                        match_data = data["data"]
                        matches.append({
                            "file": match_data["path"]["text"],
                            "line": match_data["line_number"],
                            "content": match_data["lines"]["text"].strip(),
                        })

            return ToolResult.success_result({
                "query": query,
                "directory": str(dir_path),
                "matches": matches[:100],  # Limit results
                "count": len(matches),
            })

        except FileNotFoundError:
            # ripgrep not installed, fall back to Python implementation
            return await self._python_grep(dir_path, query, file_pattern, case_insensitive)
        except subprocess.TimeoutExpired:
            return ToolResult.error_result("Search timed out")

    async def _python_grep(
        self,
        directory: Path,
        query: str,
        file_pattern: str | None,
        case_insensitive: bool,
    ) -> ToolResult:
        """Fallback grep implementation in Python."""
        pattern = re.compile(query, re.IGNORECASE if case_insensitive else 0)
        matches = []

        glob_pattern = file_pattern or "**/*"

        for file_path in directory.glob(glob_pattern):
            if not file_path.is_file():
                continue

            try:
                content = file_path.read_text(encoding="utf-8", errors="ignore")
                for i, line in enumerate(content.split("\n"), 1):
                    if pattern.search(line):
                        matches.append({
                            "file": str(file_path),
                            "line": i,
                            "content": line.strip(),
                        })

                        if len(matches) >= 100:
                            break
            except Exception:
                continue

            if len(matches) >= 100:
                break

        return ToolResult.success_result({
            "query": query,
            "directory": str(directory),
            "matches": matches,
            "count": len(matches),
        })

    async def _get_file_info(self, path: str) -> ToolResult:
        file_path = Path(path)

        if not file_path.exists():
            return ToolResult.error_result(f"Path not found: {path}")

        stat = file_path.stat()

        info = {
            "path": str(file_path),
            "name": file_path.name,
            "type": "directory" if file_path.is_dir() else "file",
            "size": stat.st_size,
            "modified": stat.st_mtime,
            "created": stat.st_ctime,
        }

        if file_path.is_file():
            info["extension"] = file_path.suffix
            info["lines"] = sum(1 for _ in open(file_path, "rb"))

        return ToolResult.success_result(info)

    async def list_resources(self) -> list[Resource]:
        """List files in the root directory as resources."""
        if not self._root_dir or not self._root_dir.exists():
            return []

        resources = []
        for file_path in self._root_dir.rglob("*"):
            if file_path.is_file():
                resources.append(Resource(
                    uri=f"file://{file_path}",
                    name=file_path.name,
                    type=ResourceType.FILE,
                    size_bytes=file_path.stat().st_size,
                ))

        return resources[:100]  # Limit to 100 resources

    async def read_resource(self, uri: str) -> Any:
        """Read a file resource."""
        if uri.startswith("file://"):
            path = uri[7:]
            result = await self._read_file(path, "utf-8")
            if result.success:
                return result.output["content"]
            raise ValueError(result.error)

        raise ValueError(f"Unsupported URI scheme: {uri}")
