import argparse
import os

from ancy import __version__
from ancy.chat import Chat
from ancy.gemini import Gemini
from ancy.llm import Claude, LLMError, Reply, ToolCall
from ancy.tools import Toolbox

NOTES = {
    "refusal": "The model declined to answer.",
    "max_tokens": "The answer was cut off at the length limit.",
    "step_limit": "Stopped after too many steps. Ask again to continue.",
}


PROVIDERS = {"claude": Claude, "gemini": Gemini}


def show(text: str) -> None:
    # Drop control characters so a reply cannot send commands to the terminal.
    print("".join(c for c in text if c.isprintable() or c in "\n\t"), end="", flush=True)


def show_tool(call: ToolCall) -> None:
    args = call.args if isinstance(call.args, dict) else {}
    details = " ".join(f"{k}={v!r}" for k, v in args.items())
    show(f"\n  · {call.name} {details}"[:200] + "\n")


def answered(reply: Reply) -> bool:
    """Whether the final reply showed any text (Claude and Gemini blocks alike)."""
    return any(
        getattr(block, "text", None) and getattr(block, "thought", None) is not True
        for block in reply.content
    )


def repl(chat: Chat) -> None:
    print(f"ancy ({chat.provider.model}) - it can read and search this folder, not change it. /exit or Ctrl-D quits, Ctrl-C stops a reply.")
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
            reply = chat.ask(line, show, show_tool)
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
        chat = Chat(PROVIDERS[args.provider](**model), Toolbox(os.getcwd()))
    except Exception as e:  # e.g. no Gemini key, or a broken sign-in profile
        raise SystemExit(f"ancy: cannot set up {args.provider}: {e}") from None
    repl(chat)
