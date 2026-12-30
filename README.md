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

Run it from your project folder. It can read and search files there, and what it reads is sent to the model. It cannot change anything yet.

To use Gemini instead, set `GEMINI_API_KEY` and run `.venv/bin/ancy --provider gemini`.
