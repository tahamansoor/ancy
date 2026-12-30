"""Calls the Go tools using the protocol in docs/protocol.md."""

import json
import os
import shutil
import subprocess
from pathlib import Path

PROTOCOL = 1
SHELL_TIMEOUT_MS = 120_000  # these two match the shell tool
SHELL_MAX_TIMEOUT_MS = 600_000


class ToolError(Exception):
    """A tool call failed. `code` is one of the protocol codes or `tool_crashed`."""

    def __init__(self, code: str, message: str, details: dict | None = None):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.details = details or {}


def find_binary() -> str:
    """ANCY_TOOLS, else the one shipped with ancy, else the repo's bin/, else PATH."""
    if override := os.environ.get("ANCY_TOOLS"):
        return override
    packaged = Path(__file__).resolve().parent / "bin" / "ancy-tools"
    if packaged.is_file():
        return str(packaged)
    local = Path(__file__).resolve().parents[2] / "bin" / "ancy-tools"
    if local.is_file():
        return str(local)
    return shutil.which("ancy-tools") or str(local)


def call_tool(tool: str, args: dict, root: str | Path, timeout: float = 30.0) -> dict:
    """Run one tool and return its result, or raise ToolError."""
    if tool == "shell":
        # The tool enforces its own limit, so wait longer and let it report.
        limit_ms = args.get("timeout_ms")
        if not isinstance(limit_ms, int):
            limit_ms = SHELL_TIMEOUT_MS  # the tool treats null as not given
        timeout = max(timeout, min(limit_ms, SHELL_MAX_TIMEOUT_MS) / 1000 + 10)
    request = {
        "protocol": PROTOCOL,
        "tool": tool,
        "root": str(Path(root).resolve()),
        "args": args,
    }
    try:
        proc = subprocess.run(
            [find_binary(), "call"],
            input=json.dumps(request).encode(),
            capture_output=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise ToolError("tool_crashed", f"{tool} did not answer within {timeout}s") from None
    except OSError as e:
        raise ToolError("tool_crashed", f"cannot run the tools binary: {e}") from None

    stderr = proc.stderr.decode(errors="replace")[-2000:]
    if proc.returncode != 0:
        raise ToolError("tool_crashed", f"{tool} exited with status {proc.returncode}", {"stderr": stderr})
    try:
        response = json.loads(proc.stdout)
        if response["protocol"] != PROTOCOL:
            raise ValueError("wrong protocol version")
        if response["ok"] is True and "error" not in response:
            return dict(response["result"])
        if response["ok"] is False and "result" not in response:
            error = response["error"]
            failure = ToolError(error["code"], error["message"], error.get("details"))
        else:
            raise ValueError("inconsistent response")
    except (ValueError, KeyError, TypeError):
        raise ToolError("tool_crashed", f"{tool} returned an invalid response", {"stderr": stderr}) from None
    raise failure
