# ancy

An AI coding agent
## Layout

- `src/ancy/` - Python agent
- `tools/` - Go tools, built into one binary

## Build

Needs Python 3.12+, Go 1.26+ and make.

    make build
    .venv/bin/ancy --version
    bin/ancy-tools version
    make test

## Chat

Sign in to Claude once with `ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart`, then run `.venv/bin/ancy`.

Run it from your project folder. It can read and search files there, and what it reads is sent to the model. Before it writes, edits or runs a command, it shows you the change and waits for `y`. A command is not sandboxed.

In a terminal, Enter sends and Alt+Enter adds a line. `/help` lists the rest. Set `NO_COLOR` to turn colours off.

Ancy keeps its own data for each project in `~/.ancy/projects/` (set `ANCY_HOME` to move it), never in your project.

After a turn that used tools, ancy makes one extra model request and adds a short note to `context.txt` there. A new session reads those notes. You can edit or delete the file. Secrets are blanked out on a best-effort basis. The tools work on the whole repository, even when ancy is started in a subfolder.

To use Gemini instead, set `GEMINI_API_KEY` and run `.venv/bin/ancy --provider gemini`.
