"""
LSP Client for language-aware code analysis.

Implements JSON-RPC over Stdio transport to communicate with
Language Server Protocol servers like jdtls (Java), gopls (Go), pylsp (Python).
"""

import asyncio
import contextlib
import json
import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class LSPMessage:
    """LSP JSON-RPC message."""

    method: str
    params: dict[str, Any] | None = None
    id: int | None = None

    def to_json(self) -> str:
        """Convert to JSON string."""
        msg: dict[str, Any] = {
            "jsonrpc": "2.0",
            "method": self.method,
        }
        if self.params is not None:
            msg["params"] = self.params
        if self.id is not None:
            msg["id"] = self.id
        return json.dumps(msg)


@dataclass
class LSPResponse:
    """LSP JSON-RPC response."""

    id: int
    result: Any | None = None
    error: dict[str, Any] | None = None

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "LSPResponse":
        return cls(
            id=data.get("id", 0),
            result=data.get("result"),
            error=data.get("error"),
        )


@dataclass
class Diagnostic:
    """LSP diagnostic (error/warning) information."""

    file: str
    line: int
    column: int
    message: str
    severity: str  # "error", "warning", "info", "hint"
    source: str | None = None
    code: str | None = None


@dataclass
class Location:
    """LSP location (file + position)."""

    file: str
    line: int
    column: int
    end_line: int | None = None
    end_column: int | None = None


@dataclass
class Symbol:
    """LSP symbol information."""

    name: str
    kind: str  # "class", "function", "method", "variable", etc.
    location: Location
    container: str | None = None


class LSPClient:
    """
    Generic LSP client for communicating with language servers.

    Uses JSON-RPC over stdio transport to support any LSP-compliant server.

    Supported servers:
    - jdtls (Java)
    - gopls (Go)
    - pylsp/pyright (Python)
    - typescript-language-server (TypeScript/JavaScript)

    Usage:
        async with LSPClient("jdtls", project_root) as client:
            refs = await client.get_references("User", "src/User.java", 10)
    """

    # Language to server command mapping
    SERVER_COMMANDS = {
        "java": ["jdtls"],
        "python": ["pylsp"],
        "go": ["gopls", "serve"],
        "typescript": ["typescript-language-server", "--stdio"],
        "javascript": ["typescript-language-server", "--stdio"],
    }

    def __init__(
        self,
        server_command: str | list[str],
        workspace_root: Path,
        language: str | None = None,
    ) -> None:
        """
        Initialize the LSP client.

        Args:
            server_command: Command to start the LSP server
            workspace_root: Path to the workspace/project root
            language: Language identifier (java, python, go, etc.)
        """
        if isinstance(server_command, str):
            server_command = [server_command]

        self._command = server_command
        self._workspace_root = Path(workspace_root)
        self._language = language

        self._process: subprocess.Popen | None = None
        self._request_id = 0
        self._pending_requests: dict[int, asyncio.Future] = {}
        self._initialized = False
        self._reader_task: asyncio.Task | None = None

    @classmethod
    def for_language(cls, language: str, workspace_root: Path) -> "LSPClient":
        """
        Create an LSP client for a specific language.

        Args:
            language: Language name (java, python, go, typescript)
            workspace_root: Path to the workspace

        Returns:
            Configured LSPClient
        """
        command = cls.SERVER_COMMANDS.get(language.lower())
        if not command:
            raise ValueError(f"No LSP server configured for language: {language}")

        return cls(command, workspace_root, language)

    async def start(self) -> None:
        """Start the LSP server process."""
        if self._process is not None:
            return

        logger.info(f"Starting LSP server: {' '.join(self._command)}")

        try:
            self._process = subprocess.Popen(
                self._command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=str(self._workspace_root),
            )
        except FileNotFoundError:
            raise RuntimeError(
                f"LSP server not found: {self._command[0]}. "
                f"Please install the appropriate language server."
            )

        # Start response reader
        self._reader_task = asyncio.create_task(self._read_responses())

        # Initialize the server
        await self._initialize()

    async def stop(self) -> None:
        """Stop the LSP server process."""
        if self._process is None:
            return

        # Send shutdown request
        try:
            await self._send_request("shutdown", {})
            self._send_notification("exit", {})
        except Exception:
            pass

        # Cancel reader task
        if self._reader_task:
            self._reader_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._reader_task

        # Terminate process
        self._process.terminate()
        try:
            self._process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self._process.kill()

        self._process = None
        self._initialized = False
        logger.info("LSP server stopped")

    async def _initialize(self) -> None:
        """Send LSP initialize request."""
        response = await self._send_request("initialize", {
            "processId": None,
            "rootUri": f"file://{self._workspace_root}",
            "capabilities": {
                "textDocument": {
                    "references": {"dynamicRegistration": False},
                    "definition": {"dynamicRegistration": False},
                    "documentSymbol": {"dynamicRegistration": False},
                    "publishDiagnostics": {"relatedInformation": True},
                },
                "workspace": {
                    "workspaceFolders": True,
                },
            },
            "workspaceFolders": [
                {
                    "uri": f"file://{self._workspace_root}",
                    "name": self._workspace_root.name,
                }
            ],
        })

        if response.error:
            raise RuntimeError(f"LSP initialization failed: {response.error}")

        # Send initialized notification
        self._send_notification("initialized", {})

        self._initialized = True
        logger.info("LSP server initialized")

    def _send_notification(self, method: str, params: dict[str, Any]) -> None:
        """Send a notification (no response expected)."""
        if not self._process or not self._process.stdin:
            raise RuntimeError("LSP server not running")

        message = LSPMessage(method=method, params=params)
        self._write_message(message.to_json())

    async def _send_request(
        self,
        method: str,
        params: dict[str, Any],
        timeout: float = 30.0,
    ) -> LSPResponse:
        """Send a request and wait for response."""
        if not self._process or not self._process.stdin:
            raise RuntimeError("LSP server not running")

        self._request_id += 1
        request_id = self._request_id

        message = LSPMessage(method=method, params=params, id=request_id)

        # Create future for response
        future: asyncio.Future = asyncio.get_event_loop().create_future()
        self._pending_requests[request_id] = future

        # Send request
        self._write_message(message.to_json())

        # Wait for response
        try:
            response = await asyncio.wait_for(future, timeout=timeout)
            return response
        except TimeoutError:
            del self._pending_requests[request_id]
            raise RuntimeError(f"LSP request timed out: {method}")

    def _write_message(self, content: str) -> None:
        """Write a message to the LSP server."""
        if not self._process or not self._process.stdin:
            return

        content_bytes = content.encode("utf-8")
        header = f"Content-Length: {len(content_bytes)}\r\n\r\n"

        self._process.stdin.write(header.encode("utf-8"))
        self._process.stdin.write(content_bytes)
        self._process.stdin.flush()

    async def _read_responses(self) -> None:
        """Background task to read responses from the server."""
        if not self._process or not self._process.stdout:
            return

        buffer = b""

        while True:
            try:
                # Read header
                chunk = await asyncio.get_event_loop().run_in_executor(
                    None, self._process.stdout.read, 1024
                )

                if not chunk:
                    break

                buffer += chunk

                # Parse messages
                while b"\r\n\r\n" in buffer:
                    header_end = buffer.index(b"\r\n\r\n")
                    header = buffer[:header_end].decode("utf-8")

                    # Parse Content-Length
                    content_length = 0
                    for line in header.split("\r\n"):
                        if line.startswith("Content-Length:"):
                            content_length = int(line.split(":")[1].strip())
                            break

                    # Check if we have the full message
                    message_start = header_end + 4
                    message_end = message_start + content_length

                    if len(buffer) >= message_end:
                        message_bytes = buffer[message_start:message_end]
                        buffer = buffer[message_end:]

                        # Parse and handle message
                        try:
                            data = json.loads(message_bytes.decode("utf-8"))
                            self._handle_message(data)
                        except json.JSONDecodeError:
                            logger.error("Failed to parse LSP message")
                    else:
                        break

            except Exception as e:
                logger.error(f"Error reading LSP response: {e}")
                break

    def _handle_message(self, data: dict[str, Any]) -> None:
        """Handle an incoming message from the server."""
        if "id" in data and "method" not in data:
            # This is a response
            request_id = data["id"]
            if request_id in self._pending_requests:
                future = self._pending_requests.pop(request_id)
                if not future.done():
                    future.set_result(LSPResponse.from_json(data))
        elif "method" in data:
            # This is a notification from the server
            method = data["method"]
            params = data.get("params", {})

            if method == "textDocument/publishDiagnostics":
                self._handle_diagnostics(params)

    def _handle_diagnostics(self, params: dict[str, Any]) -> None:
        """Handle diagnostics notification."""
        # Store diagnostics for later retrieval
        uri = params.get("uri", "")
        diagnostics = params.get("diagnostics", [])

        logger.debug(f"Received {len(diagnostics)} diagnostics for {uri}")

    # High-level API methods

    async def get_references(
        self,
        file_path: Path,
        line: int,
        column: int,
    ) -> list[Location]:
        """
        Find all references to the symbol at the given position.

        Args:
            file_path: Path to the file
            line: 0-indexed line number
            column: 0-indexed column number

        Returns:
            List of locations where the symbol is referenced
        """
        response = await self._send_request("textDocument/references", {
            "textDocument": {"uri": f"file://{file_path}"},
            "position": {"line": line, "character": column},
            "context": {"includeDeclaration": True},
        })

        if response.error or not response.result:
            return []

        locations = []
        for loc in response.result:
            uri = loc["uri"]
            file = uri[7:] if uri.startswith("file://") else uri

            range_data = loc["range"]
            locations.append(Location(
                file=file,
                line=range_data["start"]["line"],
                column=range_data["start"]["character"],
                end_line=range_data["end"]["line"],
                end_column=range_data["end"]["character"],
            ))

        return locations

    async def get_definition(
        self,
        file_path: Path,
        line: int,
        column: int,
    ) -> list[Location]:
        """
        Go to definition of the symbol at the given position.

        Args:
            file_path: Path to the file
            line: 0-indexed line number
            column: 0-indexed column number

        Returns:
            List of definition locations
        """
        response = await self._send_request("textDocument/definition", {
            "textDocument": {"uri": f"file://{file_path}"},
            "position": {"line": line, "character": column},
        })

        if response.error or not response.result:
            return []

        result = response.result
        if isinstance(result, dict):
            result = [result]

        locations = []
        for loc in result:
            uri = loc.get("uri", loc.get("targetUri", ""))
            file = uri[7:] if uri.startswith("file://") else uri

            range_data = loc.get("range", loc.get("targetRange", {}))
            locations.append(Location(
                file=file,
                line=range_data.get("start", {}).get("line", 0),
                column=range_data.get("start", {}).get("character", 0),
            ))

        return locations

    async def get_document_symbols(self, file_path: Path) -> list[Symbol]:
        """
        Get all symbols defined in a document.

        Args:
            file_path: Path to the file

        Returns:
            List of symbols (classes, functions, variables, etc.)
        """
        response = await self._send_request("textDocument/documentSymbol", {
            "textDocument": {"uri": f"file://{file_path}"},
        })

        if response.error or not response.result:
            return []

        symbols = []

        def process_symbol(sym: dict, container: str | None = None) -> None:
            kind_map = {
                1: "file", 2: "module", 3: "namespace", 4: "package",
                5: "class", 6: "method", 7: "property", 8: "field",
                9: "constructor", 10: "enum", 11: "interface",
                12: "function", 13: "variable", 14: "constant",
            }

            range_data = sym.get("range", sym.get("location", {}).get("range", {}))

            symbols.append(Symbol(
                name=sym["name"],
                kind=kind_map.get(sym.get("kind", 0), "unknown"),
                location=Location(
                    file=str(file_path),
                    line=range_data.get("start", {}).get("line", 0),
                    column=range_data.get("start", {}).get("character", 0),
                ),
                container=container,
            ))

            # Process children
            for child in sym.get("children", []):
                process_symbol(child, sym["name"])

        for sym in response.result:
            process_symbol(sym)

        return symbols

    async def get_call_hierarchy(
        self,
        file_path: Path,
        line: int,
        column: int,
        direction: str = "incoming",
    ) -> list[dict[str, Any]]:
        """
        Get the call hierarchy for a symbol.

        Args:
            file_path: Path to the file
            line: 0-indexed line number
            column: 0-indexed column number
            direction: "incoming" (who calls this) or "outgoing" (what this calls)

        Returns:
            List of call hierarchy items
        """
        # First, prepare call hierarchy
        prepare_response = await self._send_request(
            "textDocument/prepareCallHierarchy",
            {
                "textDocument": {"uri": f"file://{file_path}"},
                "position": {"line": line, "character": column},
            },
        )

        if prepare_response.error or not prepare_response.result:
            return []

        items = prepare_response.result
        if not items:
            return []

        # Get incoming or outgoing calls
        method = (
            "callHierarchy/incomingCalls"
            if direction == "incoming"
            else "callHierarchy/outgoingCalls"
        )

        calls_response = await self._send_request(method, {"item": items[0]})

        if calls_response.error or not calls_response.result:
            return []

        return calls_response.result

    async def open_document(self, file_path: Path) -> None:
        """Notify the server that a document was opened."""
        content = file_path.read_text(encoding="utf-8")

        # Detect language ID
        extension = file_path.suffix.lower()
        language_ids = {
            ".java": "java",
            ".py": "python",
            ".go": "go",
            ".ts": "typescript",
            ".js": "javascript",
            ".tsx": "typescriptreact",
            ".jsx": "javascriptreact",
        }
        language_id = language_ids.get(extension, "plaintext")

        self._send_notification("textDocument/didOpen", {
            "textDocument": {
                "uri": f"file://{file_path}",
                "languageId": language_id,
                "version": 1,
                "text": content,
            },
        })

    async def close_document(self, file_path: Path) -> None:
        """Notify the server that a document was closed."""
        self._send_notification("textDocument/didClose", {
            "textDocument": {"uri": f"file://{file_path}"},
        })

    async def __aenter__(self) -> "LSPClient":
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.stop()
