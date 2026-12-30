# Tool protocol, version 1

How the Python agent talks to the Go tools.

## Invocation

One process per call: `ancy-tools call`. Python writes one JSON request to stdin and closes it. The tool writes one JSON response to stdout. stderr is for diagnostics only.

## Request

```json
{"protocol": 1, "tool": "read", "root": "/home/me/project", "args": {"path": "main.py"}}
```

All four fields are required. `root` is an absolute path. Unknown fields, unknown tools and other protocol versions are errors.

## Response

Success:

```json
{"protocol": 1, "ok": true, "result": {"content": "print(1)\n", "hash": "sha256:...", "truncated": false}}
```

Failure:

```json
{"protocol": 1, "ok": false, "error": {"code": "multiple_matches", "message": "old_text occurs 3 times; include more surrounding lines", "details": {"count": 3}}}
```

A response has `result` or `error`, never both. `details` is optional. Code branches on `code`; `message` is written so the model can correct its call.

## Exit status

The exit status is 0 whenever a valid response was written, including `"ok": false`. A nonzero status, or empty or invalid output, means the tool crashed. Python reports that as `tool_crashed`, and uses the same code when the tool cannot be started or does not answer in time.

## Error codes

- `bad_request`: malformed request or arguments
- `unknown_tool`: no such tool
- `unsupported_protocol`: version not understood
- `outside_project`: path resolves outside `root`
- `not_found`: file or folder does not exist
- `not_text`: file is not valid UTF-8, or contains NUL bytes
- `too_large`: file is over 10 MiB
- `no_match`: `old_text` not found
- `multiple_matches`: `old_text` is not unique
- `stale_file`: file changed since it was read
- `already_exists`: file exists and no `expected_hash` was sent
- `io_error`: any other filesystem or process failure
- `internal`: a bug in the tool

## Rules

- **Trusted fields:** Python sets `root` and `expected_hash`. The model never sees or sets them.
- **Stale files:** `read` returns a hash of the whole file, even for a line range. Python remembers it and sends it as `expected_hash` with `edit` or an overwriting `write`. Python refuses to edit a file it has not read, or to overwrite one it has not read in full, with its own code `not_read`.
- **New files:** `write` without `expected_hash` only creates; it never overwrites.
- **Text only:** `read` and `edit` reject files that are not valid UTF-8, so content is never silently altered.
- **Truncation:** results that can be capped carry `"truncated": true` or `false`.
- **Approval:** handled by Python before the call. The tools know nothing about it.

## Tools (sketch, finalized in Stage 1)

- `read` (final): `path`, optional `start_line` and `end_line` (1-based, inclusive) -> `content`, `hash`, `start_line`, `end_line`, `total_lines`, `truncated`. Content is capped at 100 KiB, at a line boundary unless one line alone is longer. `end_line` is the last line returned, so a truncated read continues at `end_line + 1`. The rest of a single line over 100 KiB cannot be read with this tool. Absolute symlinks are refused.
- `write` (final): `path`, `content`, optional `expected_hash` -> `hash`. Creates missing parent folders.
- `edit` (final): `path`, `old_text`, `new_text`, `expected_hash` -> `hash`. All are required; `new_text` may be empty. In a file that uses CRLF throughout, `\n` in `old_text` and `new_text` is treated as CRLF. In a file with mixed endings, that happens only if `old_text` does not match as sent.

Both refuse to change a symlink, write through a temporary file, keep existing permissions, and apply the same text and size limits as `read`.
- `search` (final): `pattern` (RE2 regular expression), optional `path` (file or folder) and `mode` (`content`, the default, or `names`) -> `matches` (`path`, plus `line` and `text` for content), `truncated`, `skipped`. At most 200 matches, sorted by path; long lines are shortened around the match. `.gitignore` is applied with or without a git repository, so `git` must be installed. Nested repositories are searched. Symlinks and submodule contents are not, and a `path` that is ignored or goes through a symlinked folder matches nothing; binary and oversized files are counted in `skipped`.
- `shell` (final): `command`, optional `timeout_ms` (default 120000, maximum 600000) -> `exit_code`, `stdout`, `stderr`, `timed_out`, `truncated`. Runs with `bash` in `root`, with empty stdin. Each stream keeps its first 20 KiB and last 30 KiB. `exit_code` is 128 plus the signal number if the command was killed. Background processes are killed when the command ends, except those that start their own session (`setsid`, daemons). `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `GEMINI_API_KEY` and `GOOGLE_API_KEY` are removed from its environment. It is not a sandbox.

For `shell`, a failing command or a timeout is a normal result, not a protocol error. Output that is not valid UTF-8 has the bad bytes replaced.
