# ancy

```
  \_/      __ _ _ _  __ _  _
 (o.o)    / _` | ' \/ _| || |
--( )--   \__,_|_||_\__|\_, |
 _/ \_                  |__/
```

An AI coding agent for your terminal. Ask about your code or describe a change: ancy searches and reads the project, proposes edits and commands, and waits for your yes before doing them. It keeps short notes, so the next session knows what the last one did.

Ancy is new (version 0.1). Read [what to know before you use it](#before-you-use-it).

## Install

You need Linux, Python 3.12 or newer (with `venv`), `git` and `bash`. On Debian and Ubuntu:

```bash
sudo apt install python3 python3-venv git curl
```

Then:

```bash
curl -fsSL https://github.com/tahamansoor/ancy/releases/latest/download/install.sh | sh
```

It installs for your user only, without `sudo`. If it says `~/.local/bin` is not on your `PATH`, add the line it prints to your shell's startup file.

## Quick start

Ancy needs a model. Pick one.

**Claude** (the default, paid per use):

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
cd your-project
ancy
```

**Gemini** (has a free tier; [get a key](https://aistudio.google.com/docs/api-key)):

```bash
export GEMINI_API_KEY=your-key
cd your-project
ancy --provider gemini
```

Then try:

- `what does this project do?`
- `where is the config loaded?`
- `the tests are failing, find out why and fix it`

## Using ancy

| Key or command | What it does |
|---|---|
| Enter | Send |
| Alt+Enter | New line |
| Up | Earlier input |
| Ctrl-C | Stop a reply; at the prompt, clear the line or quit |
| `/help` | Help |
| `/exit`, Ctrl-D | Quit |

**Approvals.** Reading and searching happen without asking. Before ancy creates or changes a file, you see the difference. Before it runs a command, you see the whole command. Only `y` or `yes` allows it.

| Option or variable | What it does |
|---|---|
| `--provider claude\|gemini` | Which model provider. Default: `$ANCY_PROVIDER`, else `claude` |
| `--model ID` | Another model. Defaults: `claude-opus-5-6`, `gemini-3.5-flash-lite` |
| `ANCY_HOME` | Where ancy keeps its data. Default: `~/.ancy` |
| `NO_COLOR` | Turns colours off |

## Memory

For each project, ancy keeps a plain text file, `~/.ancy/projects/<name>-<id>/context.txt`, with things it learned (such as how to run the tests) and a dated log of work. A new session reads it. You can edit or delete it. Nothing is added to your project folder.

After a turn that used tools, ancy makes one extra model request to write the note. Ancy blanks out things that look like secrets, but it can miss some.

## Before you use it

- **There is no sandbox.** A command you approve can do anything your account can. Read it first.
- **Your code leaves your machine.** What ancy reads is sent to Anthropic or Google. It can read any file in the project, including ignored ones such as `.env`.
- **Gemini's free tier:** Google may use what you send to improve its products.
- **Claude's default model** requires 30-day data retention, so it is not available to organizations with zero data retention.
- **It costs money or quota.** One question can take several model requests, up to 25.
- **It can be wrong.** Review changes, and keep your work in git.
- **Very long sessions** can outgrow the model's limit. Start a new one; the notes carry over.
- **Linux only.** macOS and Windows are not supported yet. The ARM build has not been tested on real hardware.

## Troubleshooting

| Problem | What to do |
|---|---|
| `No Claude credentials found` | See [Quick start](#quick-start) |
| `cannot set up gemini` | Set `GEMINI_API_KEY` |
| Rate or quota limit | Ancy retries a few times; if it still fails, wait |
| `ancy: command not found` | Add `~/.local/bin` to your `PATH` |

## Upgrade and uninstall

Run the install command again to upgrade. To uninstall:

```bash
rm -rf ~/.local/share/ancy ~/.local/bin/ancy
rm -rf ~/.ancy   # only if you also want to delete ancy's notes
```

## Development

The agent is Python (`src/ancy/`); its file, search and shell tools are one Go binary (`tools/`), described in [docs/protocol.md](docs/protocol.md). You need Python 3.12+, Go 1.26+, `git` and make.

```bash
make build   # .venv/bin/ancy
make test
make dist    # release files in dist/
```

See [CONTRIBUTING.md](CONTRIBUTING.md) before sending a change.

## License

See [LICENSE](LICENSE).
