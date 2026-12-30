import contextlib
import io
import os
import re
import unittest
from unittest import mock

from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput
from rich.console import Console

from ancy import cli, mascot
from ancy.fancy import Fancy, split_blocks
from ancy.tools import Approval

SAMPLE = """Use Vec<T> with <b>care</b> <!-- hidden? -->.

<div>
block
</div>

![logo](http://e.example/a.png) [site](http://s.example)

[ref]: http://r.example

| name | value |
|------|-------|
| long | %s |

Edit __init__.py and _private_ names.

```
%s
```

first
second &lt; [bold]x[/] :smile:
""" % ("z" * 90, "q" * 90)


class UiTest(unittest.TestCase):
    def fancy(self, pipe, width=80):
        self.out = io.StringIO()
        return Fancy(Console(file=self.out, width=width), input=pipe, output=DummyOutput())

    def test_no_reply_text_is_lost(self):
        with create_pipe_input() as pipe:
            screen = self.fancy(pipe, width=40)
            for i in range(0, len(SAMPLE), 3):
                screen.text(SAMPLE[i:i + 3])
            screen.pause()
        shown = " ".join(self.out.getvalue().split())  # wrapping is fine
        for text in ("Vec<T>", "<b>care</b>", "<!-- hidden? -->", "<div>", "</div>", "a.png",
                     "http://s.example", "http://r.example", "__init__.py", "_private_", "[bold]x[/]", ":smile:", "first"):
            self.assertIn(text, shown)
        self.assertEqual((shown.count("z"), shown.count("q")), (90, 90))
        self.assertNotIn("…", shown)
        self.assertNotRegex(self.out.getvalue(), r"first +second")

    def test_spinner_stops_for_questions(self):
        with create_pipe_input() as pipe, contextlib.redirect_stdout(io.StringIO()) as printed:
            screen = self.fancy(pipe)
            with self.assertRaises(KeyboardInterrupt), screen.working():
                screen.text("half")
                screen.line("tool")
                self.assertIsNotNone(screen.spinner)
                screen.pause()
                self.assertIsNone(screen.spinner)
                screen.resume()
                screen.text("rest")
                raise KeyboardInterrupt
            self.assertIsNone(screen.spinner)
        self.assertIn("half", self.out.getvalue())
        self.assertIn("rest", self.out.getvalue())  # shown although cut short
        self.assertIn("tool", printed.getvalue())

    def test_approvals_show_everything_and_only_ancy_colours_them(self):
        body = "@@ x\n+[bold] " + "a" * 500 + "; rm x\r\x1b[2K\u202e\n- y"
        old = cli.screen
        self.addCleanup(setattr, cli, "screen", old)
        for diff in (True, False):
            with create_pipe_input() as pipe, contextlib.redirect_stdout(io.StringIO()) as out, \
                 mock.patch("sys.stdin.isatty", return_value=False), \
                 mock.patch.dict(os.environ, {"NO_COLOR": ""}):
                cli.screen = self.fancy(pipe, width=40)
                cli.approve(Approval("Run?", body, diff=diff))
            shown = out.getvalue()
            codes = set(re.findall(r"\x1b\[[0-9;]*[A-Za-z]", shown))
            self.assertEqual(codes, {"\x1b[36m", "\x1b[32m", "\x1b[31m", "\x1b[0m"} if diff else set())
            for text in ("[bold] " + "a" * 500, "rm x\\r\\x1b[2K\\u202e", "- y"):
                self.assertIn(text, shown)

    def test_control_characters_do_not_reach_the_terminal(self):
        with create_pipe_input() as pipe:
            screen = self.fancy(pipe)
            screen.text("a\x1b]52;c;eA==\x07b\x1b[2J `c\x1bd` \u202e")
            screen.pause()
        for bad in ("\x1b", "\x07", "\u202e"):
            self.assertNotIn(bad, self.out.getvalue())

    def test_blocks_are_shown_only_when_finished(self):
        self.assertEqual(split_blocks("one\ntwo"), ("", "one\ntwo"))
        self.assertEqual(split_blocks("one\n\nt"), ("one\n\n", "t"))
        self.assertEqual(split_blocks("```py\na\n\nb\n"), ("", "```py\na\n\nb\n"))
        self.assertEqual(split_blocks("````\n```\n\nx\n````\ny"), ("````\n```\n\nx\n````\n", "y"))
        self.assertEqual(split_blocks("- a\n\n  more"), ("", "- a\n\n  more"))

    def test_banner(self):
        for width, drawn in ((80, True), (mascot.WIDTH, True), (mascot.WIDTH - 1, False)):
            with create_pipe_input() as pipe, contextlib.redirect_stdout(io.StringIO()) as printed:
                screen = self.fancy(pipe, width=width)
                screen.banner("a-model")
            art = self.out.getvalue()
            self.assertEqual("(o.o)" in art, drawn, width)
            if drawn:  # nothing wrapped or cut
                for row in (*mascot.ANT, *mascot.NAME):
                    self.assertIn(row.rstrip(), art)
            self.assertIn("a-model", printed.getvalue())

    def test_thinking_is_one_short_line(self):
        for frame in mascot.ANTENNAE:
            self.assertEqual(len(frame), 4)
        self.assertIn("thinking", mascot.Thinking().__rich__().plain)

    def test_input(self):
        for typed, expected in (
            ("hello\r", "hello"),
            ("a\x1b\rb\r", "a\nb"),  # Alt+Enter
            ("\x1b[200~x\ny\x1b[201~\r", "x\ny"),  # a paste does not send itself
            ("junk\x03ok\r", "ok"),  # Ctrl-C clears a line
        ):
            with create_pipe_input() as pipe, contextlib.redirect_stdout(io.StringIO()):
                pipe.send_text(typed)
                self.assertEqual(self.fancy(pipe).read(), expected, repr(typed))
        for typed, error in (("\x03", KeyboardInterrupt), ("\x04", EOFError)):
            with create_pipe_input() as pipe, contextlib.redirect_stdout(io.StringIO()):
                pipe.send_text(typed)
                with self.assertRaises(error):
                    self.fancy(pipe).read()


if __name__ == "__main__":
    unittest.main()
