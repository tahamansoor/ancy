"""Remembers what was read, so files are never changed blind.

The model's arguments never include `expected_hash`; it is added here.
"""

import os
from pathlib import Path

from ancy.bridge import ToolError, call_tool


class FileTracker:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        # path -> (hash, whether the whole content is known)
        self._seen: dict[str, tuple[str, bool]] = {}

    def seen(self, path: str) -> tuple[str, bool] | None:
        """(hash, read in full) of the version last seen, if any."""
        return self._seen.get(os.path.normpath(self.root / path))

    def call(self, tool: str, args: dict) -> dict:
        """Run read, write or edit with arguments chosen by the model."""
        if "expected_hash" in args:
            raise ToolError("bad_request", "expected_hash cannot be set by the caller")
        path = args.get("path")
        if not isinstance(path, str) or not path:
            raise ToolError("bad_request", "path is required")
        key = os.path.normpath(self.root / path)
        seen = self._seen.get(key)

        if tool == "edit":
            if seen is None:
                raise ToolError("not_read", f"read {path} before editing it")
            args = {**args, "expected_hash": seen[0]}
        elif tool == "write" and seen is not None:
            if not seen[1]:
                raise ToolError("not_read", f"read all of {path} before overwriting it")
            args = {**args, "expected_hash": seen[0]}

        try:
            result = call_tool(tool, args, self.root)
        except ToolError as e:
            if e.code == "not_found":
                self._seen.pop(key, None)  # deleted, so it may be created again
            raise

        if tool == "read":
            whole = (
                result["start_line"] == 1
                and result["end_line"] == result["total_lines"]
                and not result["truncated"]
            )
            # Reading a part must not forget that the same version was seen whole.
            whole = whole or seen == (result["hash"], True)
            self._seen[key] = (result["hash"], whole)
        else:
            self._seen[key] = (result["hash"], tool == "write" or seen[1])
        return result
