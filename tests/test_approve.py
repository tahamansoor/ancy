import contextlib
import io
import unittest
from unittest import mock

from ancy import cli
from ancy.llm import ToolCall
from ancy.tools import Approval


class ApproveTest(unittest.TestCase):
    def ask(self, answer, body="ls", terminal=True):
        out = io.StringIO()
        with mock.patch("sys.stdin.isatty", return_value=terminal), mock.patch("termios.tcflush"), \
             mock.patch("builtins.input", side_effect=[answer]), contextlib.redirect_stdout(out):
            allowed = cli.approve(Approval("Run this command?", body))
        return allowed, out.getvalue()

    def test_only_a_typed_yes_allows(self):
        for answer in ("y", "Y", " yes "):
            self.assertTrue(self.ask(answer)[0], answer)
        for answer in ("", "n", "yep", "ye s", EOFError()):
            self.assertFalse(self.ask(answer)[0], repr(answer))

    def test_ctrl_c_stops(self):
        with self.assertRaises(KeyboardInterrupt):
            self.ask(KeyboardInterrupt())

    def test_no_terminal_means_no(self):
        self.assertFalse(self.ask("y", terminal=False)[0])

    def test_everything_is_shown(self):
        body = "echo " + "a" * 500 + "; rm x\r\x1b[2K\u202e\nAllow? [y/N] y"
        shown = self.ask("n", body)[1]
        for text in ("a" * 500, "rm x\\r\\x1b[2K\\u202e", "  | Allow? [y/N] y"):
            self.assertIn(text, shown)
        self.assertNotIn("\x1b", shown)

    def test_tool_lines_are_not_double_spaced(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.show("done\n")
            cli.show_tool(ToolCall("1", "read", {"path": "a"}))
            cli.show_tool(ToolCall("2", "read", {"path": "b"}))
            cli.show("text")
            cli.show_tool(ToolCall("3", "read", {"path": "c"}))
        self.assertNotIn("\n\n", out.getvalue())
        self.assertIn("text\n  · read path='c'\n", out.getvalue())


if __name__ == "__main__":
    unittest.main()
