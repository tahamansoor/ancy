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
