"""The tools the model is offered, and how its calls are run."""

import json
from pathlib import Path

from ancy.bridge import ToolError, call_tool
from ancy.llm import ToolCall, ToolResult
from ancy.tracker import FileTracker

# Read-only until there are approvals. Never list root or expected_hash here.
DEFINITIONS = [
    {
        "name": "read",
        "description": "Read a text file in the project. Long files are truncated; "
        "continue from end_line + 1 with start_line.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path relative to the project"},
                "start_line": {"type": "integer", "description": "First line, from 1"},
                "end_line": {"type": "integer", "description": "Last line, inclusive"},
            },
            "required": ["path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "search",
        "description": "Search the project with an RE2 regular expression (no lookaround). "
        "Ignored files are skipped. At most 200 matches.",
        "parameters": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string"},
                "path": {"type": "string", "description": "File or folder to search in"},
                "mode": {
                    "type": "string",
                    "enum": ["content", "names"],
                    "description": "Match file lines (default) or file paths",
                },
            },
            "required": ["pattern"],
            "additionalProperties": False,
        },
    },
]


class Toolbox:
    definitions = DEFINITIONS

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self._files = FileTracker(self.root)

    def run(self, call: ToolCall) -> ToolResult:
        """Run one call. Failures become error results the model can act on."""
        try:
            if call.name not in {d["name"] for d in self.definitions}:
                raise ToolError("unknown_tool", f"no tool named {call.name!r}")
            if not isinstance(call.args, dict):
                raise ToolError("bad_request", "arguments must be an object")
            if call.name == "read":
                result = self._files.call("read", call.args)
                result.pop("hash", None)  # the tracker keeps it
            else:
                result = call_tool(call.name, call.args, self.root)
        except ToolError as e:
            return ToolResult(call.id, call.name, f"{e.code}: {e.message}", is_error=True)
        return ToolResult(call.id, call.name, json.dumps(result, ensure_ascii=False))
