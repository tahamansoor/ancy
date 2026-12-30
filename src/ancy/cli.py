import argparse
import os

from ancy import __version__
from ancy.chat import Chat
from ancy.gemini import Gemini
from ancy.llm import Claude, LLMError

NOTES = {
    "refusal": "The model declined to answer. This turn was not kept.",
    "max_tokens": "The answer was cut off at the length limit.",
}


PROVIDERS = {"claude": Claude, "gemini": Gemini}


def show(text: str) -> None:
    # Drop control characters so a reply cannot send commands to the terminal.
    print("".join(c for c in text if c.isprintable() or c in "\n\t"), end="", flush=True)


def repl(chat: Chat) -> None:
    print(f"ancy ({chat.provider.model}) - chat only for now. /exit or Ctrl-D quits, Ctrl-C stops a reply.")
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
            reply = chat.ask(line, show)
            print()
            if note := NOTES.get(reply.stop_reason):
                print(f"[{note}]")
        except KeyboardInterrupt:
            print("\n[Stopped. This turn was not kept.]")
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
        chat = Chat(PROVIDERS[args.provider](**model))
    except Exception as e:  # e.g. no Gemini key, or a broken sign-in profile
        raise SystemExit(f"ancy: cannot set up {args.provider}: {e}") from None
    repl(chat)
