"""What the user sees and types. Plain is used when there is no real terminal.

Model text is stripped of control characters before anything else touches it.
"""

import contextlib


def clean(text: str) -> str:
    """Drop control characters so a reply cannot send commands to the terminal."""
    return "".join(c for c in text if c.isprintable() or c in "\n\t")


class Plain:
    def __init__(self):
        self.mid_line = False  # whether the last output left the cursor inside a line

    def banner(self, model: str) -> None:
        self.line(f"ancy ({model}) - /help for help, /exit to quit.")

    def read(self) -> str:
        return input("\n> ")

    def text(self, piece: str) -> None:
        """Show part of the model's reply."""
        self._write(clean(piece))

    def line(self, text: str, style: str = "") -> None:
        """Show one of ancy's own lines. Style: dim, add, remove, hunk or nothing."""
        self._write(("\n" if self.mid_line else "") + clean(text) + "\n")

    def _write(self, text: str) -> None:
        if text:
            self.mid_line = not text.endswith("\n")
            print(text, end="", flush=True)

    def working(self):
        """Wraps the time spent waiting for a reply."""
        return contextlib.nullcontext()

    def pause(self) -> None:
        """Show everything received and stop any animation, before a question."""

    def resume(self) -> None:
        pass
