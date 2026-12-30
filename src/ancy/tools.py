"""The tools the model is offered, and how its calls are run.

Nothing that changes files or runs commands gets past Toolbox.run without the
user's approval.
"""

import difflib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ancy.bridge import SHELL_MAX_TIMEOUT_MS, SHELL_TIMEOUT_MS, ToolError, call_tool
from ancy.llm import ToolCall, ToolResult
from ancy.tracker import FileTracker

NEEDS_APPROVAL = {"write", "edit", "shell"}


def _tool(name: str, description: str, required: list[str], **properties) -> dict:
    return {
        "name": name,
        "description": description,
        "parameters": {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
    }


_text = {"type": "string"}
_path = {"type": "string", "description": "Path relative to the project"}

# Never list root or expected_hash here: ancy sets them.
DEFINITIONS = [
    _tool(
        "read",
        "Read a text file in the project. Each line is shown as its number, a tab, then "
        "the text; the number and tab are not part of the file, so never put them in an "
        "edit. Long files are truncated; continue from end_line + 1 with start_line.",
        ["path"],
        path=_path,
        start_line={"type": "integer", "description": "First line, from 1"},
        end_line={"type": "integer", "description": "Last line, inclusive"},
    ),
    _tool(
        "search",
        "Search the project with an RE2 regular expression (no lookaround). "
        "Ignored files are skipped. At most 200 matches.",
        ["pattern"],
        pattern=_text,
        path={"type": "string", "description": "File or folder to search in"},
        mode={
            "type": "string",
            "enum": ["content", "names"],
            "description": "Match file lines (default) or file paths",
        },
    ),
    _tool(
        "write",
        "Create a file, or replace one you have read in full. The user must approve.",
        ["path", "content"],
        path=_path,
        content={"type": "string", "description": "The whole new content"},
    ),
    _tool(
        "edit",
        "Replace one exact piece of text in a file you have read. old_text must occur "
        "exactly once. The user must approve.",
        ["path", "old_text", "new_text"],
        path=_path,
        old_text=_text,
        new_text=_text,
    ),
    _tool(
        "shell",
        "Run a bash command in the project folder. The user must approve.",
        ["command"],
        command=_text,
        timeout_ms={"type": "integer", "description": "Default 120000, maximum 600000"},
    ),
]


@dataclass
class Approval:
    """What the user is asked to allow. body is shown in full."""

    title: str
    body: str
    diff: bool = False  # whether body may be coloured as a diff


def check_args(definition: dict, args: object) -> dict:
    """Validate the model's arguments, dropping optional ones sent as null."""
    if not isinstance(args, dict):
        raise ToolError("bad_request", "arguments must be an object")
    schema = definition["parameters"]
    args = {k: v for k, v in args.items() if v is not None or k in schema["required"]}
    for name in schema["required"]:
        if name not in args:
            raise ToolError("bad_request", f"{name} is required")
    for name, value in args.items():
        if name not in schema["properties"]:
            raise ToolError("bad_request", f"unknown argument {name!r}")
        kind = str if schema["properties"][name]["type"] == "string" else int
        if type(value) is not kind:  # bool is not an integer here
            raise ToolError("bad_request", f"{name} has the wrong type")
    for name in ("path", "pattern", "old_text", "command"):
        if name in args and name in schema["required"] and not args[name].strip():
            if name != "old_text" or not args[name]:
                raise ToolError("bad_request", f"{name} must not be empty")
    return args


def diff(before: str, after: str) -> str:
    out = []
    for line in difflib.unified_diff(
        before.splitlines(keepends=True), after.splitlines(keepends=True), "before", "after"
    ):
        if line.endswith("\n"):
            out.append(line[:-1])
        else:
            out += [line, "\\ No newline at end of file"]
    return "\n".join(out) or "(no changes)"


def numbered(content: str, start: int) -> str:
    """Prefix each line with its number. Lines end only at \\n, as in the tools."""
    *lines, last = content.split("\n")
    lines = [line + "\n" for line in lines] + ([last] if last else [])
    return "".join(f"{n}\t{line}" for n, line in enumerate(lines, start))


def format_result(tool: str, result: dict) -> str:
    """File and command text is passed as it is: models copy escapes they are shown."""
    if tool == "read":
        head = f"[lines {result['start_line']}-{result['end_line']} of {result['total_lines']}"
        head += ", truncated]" if result["truncated"] else "]"
        return f"{head}\n{numbered(result['content'], result['start_line'])}"
    if tool == "shell":
        head = f"[exit code {result['exit_code']}"
        head += ", timed out" if result["timed_out"] else ""
        head += ", output truncated]" if result["truncated"] else "]"
        parts = [head]
        for name in ("stdout", "stderr"):
            if result[name]:
                parts.append(f"[{name}]\n{result[name]}")
        return "\n".join(parts)
    return json.dumps(result, ensure_ascii=False)


class Toolbox:
    definitions = DEFINITIONS

    def __init__(self, root: str | Path, approve: Callable[[Approval], bool] | None = None):
        self.root = Path(root).resolve()
        self.approve = approve  # without it, changes are always refused
        self.started = False  # set once a call is past approval and really running
        self._files = FileTracker(self.root)

    def run(self, call: ToolCall) -> ToolResult:
        """Run one call. Failures become error results the model can act on."""
        try:
            definition = next((d for d in DEFINITIONS if d["name"] == call.name), None)
            if definition is None:
                raise ToolError("unknown_tool", f"no tool named {call.name!r}")
            args = check_args(definition, call.args)
            if call.name in NEEDS_APPROVAL:
                request = self._describe(call.name, args)
                if self.approve is None or self.approve(request) is not True:
                    raise ToolError(
                        "declined",
                        "the user did not allow this. Do not try it another way; "
                        "ask them what they want.",
                    )
            self.started = True
            if call.name in ("read", "write", "edit"):
                result = self._files.call(call.name, args)
                result.pop("hash", None)  # the tracker keeps it
            else:
                result = call_tool(call.name, args, self.root)
        except ToolError as e:
            message = f"{e.code}: {e.message}"
            if e.code == "no_match" and "\\n" in call.args.get("old_text", ""):
                message += (
                    ". old_text contains a backslash followed by n. For a line break, send "
                    "a real newline, not those two characters, unless the file has them."
                )
            if e.code == "no_match" and re.match(r"\s*\d+\t", call.args.get("old_text", "")):
                message += ". Leave out the line number and tab that read shows before each line."
            return ToolResult(call.id, call.name, message, is_error=True)
        return ToolResult(call.id, call.name, format_result(call.name, result))

    def _describe(self, tool: str, args: dict) -> Approval:
        """Build what the user sees. Calls bound to fail are refused before asking."""
        if tool == "shell":
            limit = args.get("timeout_ms", SHELL_TIMEOUT_MS)
            if not 1 <= limit <= SHELL_MAX_TIMEOUT_MS:
                raise ToolError("bad_request", f"timeout_ms must be 1 to {SHELL_MAX_TIMEOUT_MS}")
            return Approval(f"Run this command (limit {limit / 1000:g}s)?", args["command"])

        path = args["path"]
        seen = self._files.seen(path)
        if tool == "edit" and seen is None:
            raise ToolError("not_read", f"read {path} before editing it")
        try:
            current = call_tool("read", {"path": path}, self.root)
        except ToolError as e:
            if e.code != "not_found" or tool != "write":
                raise
            current = None
        if current is None:
            if seen is not None:
                raise ToolError("stale_file", f"{path} was deleted; read it again")
            return Approval(f"Create {path}?", diff("", args["content"]), diff=True)
        if seen is None:
            raise ToolError("already_exists", f"{path} exists; read it before overwriting")
        if current["hash"] != seen[0]:
            raise ToolError("stale_file", f"{path} changed since it was read; read it again")
        if tool == "write":
            if not seen[1]:
                raise ToolError("not_read", f"read all of {path} before overwriting it")
            body = diff(current["content"], args["content"])
            if current["truncated"]:
                body = (
                    "WARNING: the file is too long to show in full. Lines past what is "
                    "compared here will also be replaced.\n" + body
                )
            return Approval(f"Overwrite {path}?", body, diff=True)

        before, old, new = current["content"], args["old_text"], args["new_text"]
        if not current["truncated"]:
            # Refuse what the tool would refuse, rather than ask about it.
            if old.replace("\r\n", "\n") not in before.replace("\r\n", "\n"):
                raise ToolError("no_match", f"old_text was not found in {path}")
            if before.count(old) > 1:
                raise ToolError("multiple_matches", f"old_text occurs more than once in {path}")
        if not current["truncated"] and before.count(old) == 1:
            return Approval(f"Edit {path}?", diff(before, before.replace(old, new)), diff=True)
        return Approval(f"Edit {path}?", diff(old, new), diff=True)  # the tool decides if it matches
