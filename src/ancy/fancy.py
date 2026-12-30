"""The terminal interface: line editing, Markdown replies and a spinner.

It stays in the normal screen, so scrolling and copying work as usual. Only
replies go through Rich. Approvals and tool lines are printed as they are.
"""

import contextlib
import os
import re

from markdown_it import MarkdownIt
from prompt_toolkit import PromptSession
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.key_binding import KeyBindings
from rich.console import Console
from rich.live import Live
from rich.markdown import CodeBlock, Heading, Markdown
from rich.syntax import Syntax

from ancy import __version__, mascot
from ancy.ui import Plain, clean

COMMANDS = {"/help": "what you can do here", "/exit": "quit"}
STYLES = {"dim": "2", "add": "32", "remove": "31", "hunk": "36"}


class _Code(CodeBlock):
    def __rich_console__(self, console, options):
        # No padding, so no indent is added to copied code. Long lines are still
        # wrapped with real line breaks; without that Rich would cut them off.
        yield Syntax(
            str(self.text).rstrip("\n"), self.lexer_name, theme="ansi_dark",
            word_wrap=True, padding=0, background_color="default",
        )


class _Heading(Heading):
    def __rich_console__(self, console, options):
        self.text.justify = "left"  # Rich centres the top headings
        self.text.stylize("bold")
        yield self.text


class _Markdown(Markdown):
    elements = {**Markdown.elements, "heading_open": _Heading, "fence": _Code, "code_block": _Code}

    def __init__(self, text: str):
        super().__init__(text, hyperlinks=False)  # links show their address
        # Rich's own parser drops HTML, <T>, comments, link definitions and
        # image addresses, and it shortens wide tables. Show all of those as text.
        parser = MarkdownIt("commonmark", {"html": False}).enable("strikethrough")
        parser.disable(["reference", "image"])
        self.parsed = parser.parse(text)
        for token in self.parsed:
            for child in token.children or []:
                if child.type == "softbreak":
                    child.type = "hardbreak"  # keep the model's line breaks
                elif child.markup.startswith("_") and child.type.startswith(("strong_", "em_")):
                    # Otherwise __init__.py would be shown as a bold "init.py".
                    child.type, child.tag, child.nesting = "text", "", 0
                    child.content = child.markup


def _blank(line: str) -> bool:
    return not re.sub(r"\x1b\[[0-9;]*m", "", line).strip()


def split_blocks(text: str) -> tuple[str, str]:
    """Split streamed Markdown into (finished blocks, the rest)."""
    fence, cut, position, blank = "", 0, 0, False
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if not fence and blank and stripped and not line[0].isspace():
            cut = position  # an unindented line after a blank one starts a block
        position += len(line)
        complete = line.endswith("\n")
        if fence:
            if complete and stripped.startswith(fence) and not stripped.strip(fence[0]):
                fence, cut = "", position
        elif stripped.startswith(("```", "~~~")):
            fence = stripped[: len(stripped) - len(stripped.lstrip(stripped[0]))]
        blank = not stripped and not fence
    return text[:cut], text[cut:]


class _Commands(Completer):
    def get_completions(self, document, complete_event):
        typed = document.text_before_cursor
        if typed.startswith("/"):
            for name, meaning in COMMANDS.items():
                if name.startswith(typed):
                    yield Completion(name, -len(typed), display_meta=meaning)


def _keys() -> KeyBindings:
    keys = KeyBindings()

    @keys.add("enter")
    def send(event):
        event.current_buffer.validate_and_handle()

    @keys.add("escape", "enter")  # Alt+Enter
    def newline(event):
        event.current_buffer.insert_text("\n")

    @keys.add("c-c")
    def clear_or_leave(event):
        if event.current_buffer.text:
            event.current_buffer.reset()
        else:
            event.app.exit(exception=KeyboardInterrupt())

    return keys


class Fancy(Plain):
    def __init__(self, console: Console | None = None, **prompt_options):
        super().__init__()
        self.console = console or Console()
        self.color = not os.environ.get("NO_COLOR")
        self.buffer = ""  # reply text not yet shown
        self.waiting = False
        self.spinner = None
        self.printed_block = False
        # History stays in memory: prompts may contain private things.
        self.session = PromptSession(
            multiline=True, key_bindings=_keys(), completer=_Commands(),
            complete_while_typing=True, prompt_continuation="  ",
            reserve_space_for_menu=3, **prompt_options,
        )

    def banner(self, model: str) -> None:
        if self.console.width < mascot.WIDTH:
            return super().banner(model)
        self.console.print()
        self.console.print(mascot.portrait())
        self.console.print()
        self.line(f"v{__version__} · {model} · /help for help, /exit to quit.", "dim")

    def read(self) -> str:
        print()
        return self.session.prompt("> ")

    def text(self, piece: str) -> None:
        done, self.buffer = split_blocks(self.buffer + clean(piece))
        if done:
            self._render(done)

    def line(self, text: str, style: str = "") -> None:
        self._flush()
        with self._still():
            text = clean(text)
            if style and self.color:
                start = "\n" if self.mid_line else ""
                print(f"{start}\x1b[{STYLES[style]}m{text}\x1b[0m", flush=True)
                self.mid_line = False
            else:
                super().line(text)
        self.printed_block = False

    @contextlib.contextmanager
    def working(self):
        self.printed_block = False
        self.resume()
        try:
            yield
        finally:  # also on Ctrl-C: show what arrived
            self.pause()

    def pause(self) -> None:
        self.waiting = False
        self._spin(False)
        self._flush()

    def resume(self) -> None:
        self.waiting = True
        self._spin(True)

    def _spin(self, on: bool) -> None:
        if self.spinner:
            self.spinner.stop()
            self.spinner = None
        if on:
            self.spinner = Live(
                mascot.Thinking(), console=self.console, transient=True,
                redirect_stdout=False, redirect_stderr=False,
            )
            self.spinner.start()

    @contextlib.contextmanager
    def _still(self):
        """Take the spinner off the screen while printing."""
        self._spin(False)
        try:
            yield
        finally:
            self._spin(self.waiting)

    def _flush(self) -> None:
        text, self.buffer = self.buffer, ""
        if text.strip():
            self._render(text)

    def _render(self, text: str) -> None:
        with self._still():
            with self.console.capture() as captured:
                self.console.print(_Markdown(text))
            lines = captured.get().split("\n")
            # Rich puts blank lines around some blocks and not others: trim
            # them all, then put exactly one between blocks.
            while lines and _blank(lines[0]):
                lines.pop(0)
            while lines and _blank(lines[-1]):
                lines.pop()
            if self.printed_block:
                lines.insert(0, "")
            self.console.file.write("\n".join(lines) + "\n")
            self.console.file.flush()
            self.printed_block, self.mid_line = True, False
