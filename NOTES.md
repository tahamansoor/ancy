The first release of ancy, an AI coding agent for your terminal.

```bash
curl -fsSL https://github.com/tahamansoor/ancy/releases/latest/download/install.sh | sh
```

Then run `ancy` (or `ancy --provider gemini`) in your project folder. See the [README](https://github.com/tahamansoor/ancy#readme) for signing in.

**What it does**
- Answers questions about your code, and edits files and runs commands after you approve them.
- Works with Claude or Gemini.
- Remembers each project in plain text notes under `~/.ancy`.

**Know this first**
- There is no sandbox: a command you approve can do anything your account can.
- What ancy reads is sent to the model provider.
- Linux only. The ARM build has not been tested on real hardware.
- Very long sessions can outgrow the model's limit.

Needs Python 3.12+ with `venv`, `git` and `bash`.
