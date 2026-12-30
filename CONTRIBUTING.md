# Contributing to ancy

Thanks for helping. Bug reports, fixes and small features are all welcome. For anything large, please open an issue first so we can agree on the approach.

## Set up

You need Linux, Python 3.12+ (with `venv`), Go 1.26+, `git`, `bash` and make.

```bash
git clone https://github.com/tahamansoor/ancy.git
cd ancy
git switch development
make test          # builds, then runs the Go and Python tests
.venv/bin/ancy     # run your working copy
```

Python changes take effect at once. After changing Go code, run `make build-go`.

The tests need no API key and make no model requests. One test is skipped when your machine is signed in to Claude.

## Layout

| Path | What is there |
|---|---|
| `src/ancy/chat.py` | The agent loop and system prompt |
| `src/ancy/llm.py`, `gemini.py` | Model providers |
| `src/ancy/tools.py` | Tool definitions and approvals |
| `src/ancy/bridge.py` | Calls the Go binary |
| `src/ancy/memory.py`, `project.py` | Notes kept between sessions |
| `src/ancy/cli.py`, `ui.py`, `fancy.py`, `mascot.py` | The terminal interface |
| `tools/` | The Go tools, built into one binary |
| `docs/protocol.md` | How Python and Go talk |
| `scripts/` | Release build and installer |

## Rules that keep ancy safe

Please keep these true, and add a test when you touch one.

- **Approval first.** Anything that changes files or runs commands asks the user. If it cannot ask, the answer is no.
- **Approvals show everything.** Never shorten or restyle their text in a way the model could control.
- **The model is not trusted.** Check its tool arguments. It never sets `root` or `expected_hash`.
- **Nothing is written into the user's project** except the changes they approve.
- **History only grows.** Earlier messages are never edited.
- **Work for every provider.** Behaviour belongs in `chat.py` or `tools.py`, not in one provider.
- **Start fast.** Import large libraries only when they are needed.

## Adding a tool

1. Write it in `tools/internal/` and register it in `tools/cmd/ancy-tools/main.go`.
2. Describe it in `DEFINITIONS` in `src/ancy/tools.py`.
3. If it changes anything, add it to `NEEDS_APPROVAL` and show the user what it will do.
4. Document any new error code in `docs/protocol.md`.

## Adding a model provider

Implement `reply` as described by `Provider` in `src/ancy/llm.py`, raise `LLMError` (marked `retryable` when trying again may work), and add it to `PROVIDERS` and `SIGN_IN` in `src/ancy/cli.py`. `gemini.py` is a good example.

## Pull requests

- Branch from `development` and open the pull request against `development`.
- Keep each one to a single change, with tests.
- Write commit messages like the existing ones: `feat(tools): ...`, `fix(ui): ...`, `docs: ...`.
- Run `make test` before you push.
- Never commit keys or tokens.

## Reporting bugs

Include your Linux distribution, `ancy --version`, the provider and model, what you did and what happened. Remove secrets and private code from anything you paste.

For a security problem, do not post the details in a public issue. Open an issue that only asks for a private way to reach the maintainer.

## License

Contributions are released under the [MIT License](LICENSE).
