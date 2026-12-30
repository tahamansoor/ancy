import argparse
import os
import sys
import termios

from ancy import __version__
from ancy.chat import Chat
from ancy.llm import Claude, LLMError, Reply, ToolCall
from ancy.project import ProjectError, open_project
from ancy.tools import Approval, Toolbox

NOTES = {
    "refusal": "The model declined to answer.",
    "max_tokens": "The answer was cut off at the length limit.",
    "step_limit": "Stopped after too many steps. Ask again to continue.",
}


def gemini(**options):
    from ancy.gemini import Gemini  # loaded only when chosen

    return Gemini(**options)


PROVIDERS = {"claude": Claude, "gemini": gemini}


_mid_line = False  # whether the last thing printed left the cursor inside a line


def show(text: str) -> None:
    global _mid_line
    # Drop control characters so a reply cannot send commands to the terminal.
    text = "".join(c for c in text if c.isprintable() or c in "\n\t")
    if text:
        _mid_line = not text.endswith("\n")
        print(text, end="", flush=True)


def show_line(text: str) -> None:
    show(("\n" if _mid_line else "") + text + "\n")


def show_tool(call: ToolCall) -> None:
    args = call.args if isinstance(call.args, dict) else {}
    details = " ".join(f"{k}={v!r}" for k, v in args.items())
    show_line(f"  · {call.name} {details}"[:200])


def visible(text: str) -> str:
    """Spell out control characters, so nothing in an approval can hide."""
    return "".join(c if c.isprintable() or c in "\n\t" else repr(c)[1:-1] for c in text)


def approve(request: Approval) -> bool:
    """Ask the user. Only a typed yes allows it; Ctrl-C also stops the reply."""
    # The margin keeps the text from passing itself off as ancy's own prompt.
    show_line(visible(request.title).replace("\n", "\\n"))
    for line in visible(request.body).split("\n"):
        show_line("  | " + line)
    if not sys.stdin.isatty():
        show_line("[Refused: approval needs a terminal.]")
        return False
    termios.tcflush(sys.stdin, termios.TCIFLUSH)  # ignore keys typed before the question
    try:
        answer = input("Allow? [y/N] ")
    except EOFError:
        print()
        return False
    return answer.strip().lower() in ("y", "yes")


def answered(reply: Reply) -> bool:
    """Whether the final reply showed any text (Claude and Gemini blocks alike)."""
    return any(
        getattr(block, "text", None) and getattr(block, "thought", None) is not True
        for block in reply.content
    )


def repl(chat: Chat) -> None:
    print(f"ancy ({chat.provider.model}) - it asks before changing files or running commands. /exit or Ctrl-D quits, Ctrl-C stops a reply.")
    while True:
        try:
            line = input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if line == "/exit":
            return
        if not line:
            continue
        try:
            reply = chat.ask(line, show, show_tool, lambda note: show_line(f"[{note}]"))
            print()
            note = NOTES.get(reply.stop_reason)
            if not note and not answered(reply):
                note = "The model gave no answer. Try again."
            if note:
                print(f"[{note}]")
        except KeyboardInterrupt:
            print("\n[Stopped.]")
        except LLMError as e:
            print(f"\n[{e}]")


def main() -> None:
    parser = argparse.ArgumentParser(prog="ancy", description="AI coding agent")
    parser.add_argument("--version", action="version", version=f"ancy {__version__}")
    parser.add_argument(
        "--provider", choices=PROVIDERS, default=os.environ.get("ANCY_PROVIDER") or "claude",
        help="which model provider to use (default: $ANCY_PROVIDER or claude)",
    )
    parser.add_argument("--model", help="model ID, instead of the provider's default")
    args = parser.parse_args()
    if args.provider not in PROVIDERS:  # argparse does not check defaults
        parser.error(f"unknown provider in ANCY_PROVIDER: {args.provider}")
    try:
        model = {"model": args.model} if args.model else {}
        chat = Chat(PROVIDERS[args.provider](**model), Toolbox(os.getcwd(), approve))
    except Exception as e:  # e.g. no Gemini key, or a broken sign-in profile
        raise SystemExit(f"ancy: cannot set up {args.provider}: {e}") from None
    try:
        print(f"Project data: {open_project(os.getcwd())}")
    except (OSError, ProjectError) as e:  # chatting still works without it
        print(f"[No project data folder: {e}]")
    repl(chat)
