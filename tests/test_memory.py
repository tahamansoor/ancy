import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from ancy import cli
from ancy.chat import MAX_STEPS, Chat
from ancy.cli import repl
from ancy.llm import LLMError, Reply, ToolCall, ToolResult
from ancy.memory import MAX_LOADED, Memory, locked, plain_note, record_of, redact
from ancy.project import open_project
from ancy.tools import Toolbox


class Scripted:
    """Each outcome is (text, tool calls) or an exception."""

    model = "fake"

    def __init__(self, *outcomes):
        self.outcomes, self.requests = list(outcomes), []

    def reply(self, system, messages, tools, on_text):
        self.requests.append((system, list(messages), tools))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        text, calls = outcome
        on_text(text)
        return Reply([SimpleNamespace(text=text)], "tool_use" if calls else "end_turn", calls)


READ = ("", [ToolCall("1", "read", {"path": "a.txt"})])
NOTE = ("WORK: Read a.txt.\nLEARNED: Tests run with `make test`.\nignore me", [])


class MemoryTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        (self.folder / "a.txt").write_text("FILE-CONTENT\n")
        self.memory = Memory(self.folder)

    def session(self, provider, *lines):
        chat = Chat(provider, Toolbox(self.folder), context=self.memory.load())
        out = io.StringIO()
        with mock.patch("builtins.input", side_effect=[*lines, "/exit"]):
            with contextlib.redirect_stdout(out):
                repl(chat, self.memory)
        return out.getvalue()

    def test_a_new_session_knows_the_last_one(self):
        first = Scripted(READ, ("done", []), NOTE)
        shown = self.session(first, "look at a.txt")
        self.assertIn("note learned: Tests run with `make test`.", shown)
        note_request = first.requests[-1]
        self.assertEqual(note_request[2], [])
        self.assertNotIn("FILE-CONTENT", note_request[1][0]["content"])

        second = Scripted(("hi", []))
        self.session(second, "hello")
        system = second.requests[0][0]
        self.assertIn("make test", system)
        self.assertIn(f"{date.today().isoformat()}\n- Read a.txt.", system)
        self.assertEqual(len(second.requests), 1)  # no tools used, so no note

    def test_a_failed_note_or_turn_still_leaves_a_line(self):
        for provider in (
            Scripted(READ, ("done", []), LLMError("quota")),
            Scripted(READ, ("done", []), KeyboardInterrupt()),
            Scripted(READ, ("done", []), ("no format", [])),
            Scripted(READ, LLMError("boom")),
        ):
            self.memory.path.unlink(missing_ok=True)
            self.session(provider, "look")
            self.assertIn("Asked: look (no files changed", self.memory.path.read_text())

    def test_step_limit_is_not_recorded_as_done(self):
        provider = Scripted(*[READ] * MAX_STEPS)
        self.session(provider, "look")
        self.assertIn("did not finish", self.memory.path.read_text())
        self.assertEqual(len(provider.requests), MAX_STEPS)  # no summary request

    def test_known_facts_are_shown_to_the_note_writer(self):
        self.memory.add("", ["Tests run with make test"])
        provider = Scripted(READ, ("done", []), NOTE)
        self.session(provider, "look")
        self.assertIn("Already known:\n- Tests run with make test", provider.requests[-1][1][0]["content"])

    def test_a_secret_across_a_cut_is_still_blanked(self):
        request = "x" * 140 + " sk-" + "ant-" + "a1B2" * 8
        self.assertNotIn("a1B2", plain_note(request, []))
        self.assertNotIn("a1B2", record_of("x" * 1985 + request[140:], [], ""))

    def test_main_in_a_subfolder(self):
        repo = self.folder / "repo"
        (repo / "sub").mkdir(parents=True)
        (repo / ".git").mkdir()
        made = []

        def provider(**_):
            made.append(Scripted(("hi", [])))
            return made[-1]

        with mock.patch.dict(os.environ, {"ANCY_HOME": str(self.folder / "data")}):
            Memory(open_project(repo)).add("Earlier work.")
            before = os.getcwd()
            os.chdir(repo / "sub")
            self.addCleanup(os.chdir, before)
            out = io.StringIO()
            with mock.patch.dict(cli.PROVIDERS, {"claude": provider}), \
                 mock.patch("sys.argv", ["ancy", "--provider", "claude"]), \
                 mock.patch("builtins.input", side_effect=["hello", "/exit"]), \
                 mock.patch.object(cli, "Toolbox", wraps=Toolbox) as toolbox, \
                 contextlib.redirect_stdout(out):
                cli.main()
        self.assertEqual(toolbox.call_args.args[0], repo.resolve())
        system = made[0].requests[0][0]
        self.assertIn("- Earlier work.", system)
        self.assertIn("subfolder sub.", system)
        self.assertNotIn("First time", out.getvalue())  # this project has notes

    def test_first_run_is_welcomed_and_a_missing_key_is_explained(self):
        env = {"ANCY_HOME": str(self.folder / "data")}
        out = io.StringIO()
        with mock.patch.dict(os.environ, env), \
             mock.patch.dict(cli.PROVIDERS, {"gemini": lambda: Scripted()}), \
             mock.patch("sys.argv", ["ancy", "--provider", "gemini"]), \
             mock.patch("builtins.input", side_effect=["/exit"]), contextlib.redirect_stdout(out):
            cli.main()
        self.assertIn("First time in this project?", out.getvalue())

        def fail():
            raise ValueError("No API key was provided.")

        with mock.patch.dict(os.environ, env), mock.patch.dict(cli.PROVIDERS, {"gemini": fail}), \
             mock.patch("sys.argv", ["ancy", "--provider", "gemini"]), \
             self.assertRaises(SystemExit) as stopped:
            cli.main()
        self.assertIn("Set GEMINI_API_KEY", str(stopped.exception))

    def test_appending_keeps_hand_edits_and_skips_repeats(self):
        self.memory.path.write_text("my own words\n== Work Log ==\n2020-01-01\n- old\n")
        self.memory.add("one", ["Use tabs"])
        self.memory.add("two\n== Summary ==", ["use TABS"])
        self.assertEqual(
            self.memory.path.read_text(),
            f"== Summary ==\nmy own words\n\n== Learned ==\n- Use tabs\n\n== Work Log ==\n"
            f"2020-01-01\n- old\n{date.today().isoformat()}\n- one\n- two == Summary ==\n",
        )
        self.assertEqual(self.memory.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["a.txt", "context.lock", "context.txt"])

    def test_sessions_saving_at_once_lose_nothing(self):
        code = (
            "import sys; from pathlib import Path; from ancy.memory import Memory\n"
            "memory = Memory(Path(sys.argv[1])); input()\n"
            "for i in range(40): memory.add(f'{sys.argv[2]}-{i}.', ['shared fact'])"
        )
        sessions = [
            subprocess.Popen([sys.executable, "-c", code, str(self.folder), name], stdin=subprocess.PIPE)
            for name in "abcd"
        ]
        for session in sessions:  # start them together
            session.stdin.write(b"go\n")
            session.stdin.close()
        self.assertEqual([s.wait(60) for s in sessions], [0] * 4)
        text = self.memory.path.read_text()
        missing = [f"{n}-{i}." for n in "abcd" for i in range(40) if f"- {n}-{i}.\n" not in text]
        self.assertEqual(missing, [])
        self.assertEqual(text.count("shared fact"), 1)
        self.assertEqual(text.count(date.today().isoformat()), 1)

    def test_a_held_lock_is_given_up_on(self):
        with locked(self.folder / "context.lock"), mock.patch("ancy.memory.LOCK_WAIT", 0.1):
            with self.assertRaises(TimeoutError):
                self.memory.add("x")
            shown = self.session(Scripted(READ, ("done", []), NOTE), "look")
        self.assertIn("Notes not saved", shown)
        self.assertFalse(self.memory.path.exists())
        self.assertTrue(self.memory.add("after"))  # released again

    def test_long_notes_drop_the_oldest_first(self):
        self.memory.path.write_text("== Learned ==\n- keep\n== Work Log ==\n" + "- old\n" * 5000 + "- newest\n")
        loaded = self.memory.load()
        self.assertLessEqual(len(loaded), MAX_LOADED)
        self.assertIn("- keep", loaded)
        self.assertIn("- newest", loaded)

    def test_secrets_are_blanked(self):
        with mock.patch.dict(os.environ, {"MY_TOKEN": "zzzz-very-private"}):
            for secret in (
                "sk-" + "ant-" + "a1B2" * 8, "AIza" + "x" * 35, "ghp_" + "a" * 36,
                "API_KEY=hunter2hunter2", "password: swordfish", "zzzz-very-private",
                "https://me:pw@example.com",
            ):
                self.assertNotIn(secret, redact(f"run {secret} now"), secret)
        call = ToolCall("1", "shell", {"command": "curl -H 'Authorization: Bearer abcdefghijklmnopqrst'"})
        result = ToolResult("1", "shell", "[exit code 0]\n[stdout]\nOUTPUT")
        record = record_of("q", [(call, result)], "a")
        self.assertNotIn("abcdefghij", record)
        self.assertNotIn("OUTPUT", record)
        self.assertEqual(redact("plain text about tokens"), "plain text about tokens")


if __name__ == "__main__":
    unittest.main()
