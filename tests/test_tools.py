import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ancy.chat import MAX_STEPS, Chat
from ancy.llm import LLMError, Reply, ToolCall, to_claude
from ancy.tools import DEFINITIONS, Toolbox
from test_chat import FakeProvider


def use(*calls):
    return Reply(["blocks"], "tool_use", [ToolCall(f"id{i}", n, a) for i, (n, a) in enumerate(calls)])


class ToolsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.file = self.root / "a.txt"
        self.file.write_text("the secret word is plum\n")
        self.box = Toolbox(self.root)

    def chat(self, *replies):
        self.provider = FakeProvider(*replies)
        return Chat(self.provider, self.box)

    def test_reads_a_file_and_answers(self):
        chat = self.chat(use(("read", {"path": "a.txt"})), Reply(["plum"], "end_turn"))
        seen = []
        chat.ask("what is the word?", lambda _: None, seen.append)
        self.assertEqual([c.name for c in seen], ["read"])
        self.assertEqual([m["role"] for m in chat.messages], ["user", "assistant", "tool", "assistant"])
        result = self.provider.sent[1][-1]["content"][0]
        self.assertEqual((result.id, result.is_error), ("id0", False))
        self.assertEqual(result.content, "[lines 1-1 of 1]\n1\tthe secret word is plum\n")
        self.assertNotIn("hash", result.content)

    def test_refused_without_approval(self):
        self.assertEqual([d["name"] for d in DEFINITIONS], ["read", "search", "write", "edit", "shell"])
        for name, args in (
            ("write", {"path": "new.txt", "content": "x"}),
            ("shell", {"command": "touch made"}),
            ("delete", {"path": "a.txt"}),
            ("read", ["a.txt"]),
            ("read", {"path": "../x"}),
            ("read", {"path": "a.txt", "expected_hash": "h"}),
            ("search", {"pattern": "x", "root": "/"}),
        ):
            with self.subTest(name=name, args=args):
                self.assertTrue(self.box.run(ToolCall("1", name, args)).is_error)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["a.txt"])

    def test_search(self):
        result = self.box.run(ToolCall("1", "search", {"pattern": "plum"}))
        self.assertEqual(json.loads(result.content)["matches"][0]["path"], "a.txt")

    def test_finished_steps_survive_a_failure(self):
        for error in (LLMError("x"), KeyboardInterrupt()):
            chat = self.chat(use(("read", {"path": "a.txt"})), error)
            with self.assertRaises(type(error)):
                chat.ask("q", lambda _: None)
            self.assertEqual([m["role"] for m in chat.messages], ["user", "assistant", "tool", "assistant"])

    def test_interrupted_tools_still_get_results(self):
        chat = self.chat(use(("read", {"path": "a.txt"}), ("read", {"path": "a.txt"})))

        def stop_at_second(call):
            if call.id == "id1":
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            chat.ask("q", lambda _: None, stop_at_second)
        results = chat.messages[2]["content"]
        self.assertEqual([(r.id, r.is_error) for r in results], [("id0", False), ("id1", True)])
        self.assertEqual(chat.messages[-1]["role"], "assistant")

    def test_cut_off_tool_calls_are_not_run_or_kept(self):
        reply = use(("read", {"path": "a.txt"}))
        reply.stop_reason = "max_tokens"
        chat = self.chat(reply)
        chat.ask("q", lambda _: None, lambda _: self.fail("ran"))
        self.assertEqual(chat.messages, [])

    def test_step_limit(self):
        chat = self.chat(*[use(("read", {"path": "a.txt"})) for _ in range(MAX_STEPS)])
        self.assertEqual(chat.ask("q", lambda _: None).stop_reason, "step_limit")
        self.assertEqual(len(self.provider.sent), MAX_STEPS)
        self.assertEqual(chat.messages[-1]["role"], "assistant")

    def test_claude_shape(self):
        result = self.box.run(ToolCall("t1", "read", {"path": "missing"}))
        sent = to_claude({"role": "tool", "content": [result]})
        self.assertEqual(sent["role"], "user")
        self.assertEqual(sent["content"][0]["tool_use_id"], "t1")
        self.assertTrue(sent["content"][0]["is_error"])


class ApprovalTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.file = self.root / "a.txt"
        self.file.write_text("one\ntwo\n")
        self.asked, self.answer = [], True
        self.box = Toolbox(self.root, self.ask)

    def ask(self, request):
        self.asked.append(request)
        return self.answer

    def run_tool(self, name, **args):
        return self.box.run(ToolCall("1", name, args))

    def test_refusal_changes_nothing(self):
        self.run_tool("read", path="a.txt")
        for answer in (False, None, "no"):
            self.answer = answer
            for name, args in (
                ("edit", {"path": "a.txt", "old_text": "one", "new_text": "1"}),
                ("write", {"path": "a.txt", "content": "x"}),
                ("write", {"path": "new", "content": "x"}),
                ("shell", {"command": "touch made; rm a.txt"}),
            ):
                result = self.run_tool(name, **args)
                self.assertTrue(result.content.startswith("declined"), result.content)
        self.assertEqual([p.name for p in self.root.iterdir()], ["a.txt"])
        self.assertEqual(self.file.read_text(), "one\ntwo\n")

    def test_approved_changes_happen(self):
        self.run_tool("read", path="a.txt")
        self.assertFalse(self.run_tool("edit", path="a.txt", old_text="one", new_text="1").is_error)
        self.assertIn("-one\n+1\n two", self.asked[-1].body)
        self.assertFalse(self.run_tool("write", path="a.txt", content="done\n").is_error)
        self.assertIn("+done", self.asked[-1].body)
        self.assertFalse(self.run_tool("write", path="new", content="n").is_error)
        self.assertEqual(self.asked[-1].title, "Create new?")
        out = self.run_tool("shell", command="cat a.txt new", timeout_ms=None)
        self.assertEqual(out.content, "[exit code 0]\n[stdout]\ndone\nn")
        self.assertEqual(self.asked[-1].body, "cat a.txt new")

    def test_calls_bound_to_fail_are_not_asked_about(self):
        for name, args, code in (
            ("edit", {"path": "a.txt", "old_text": "one", "new_text": "1"}, "not_read"),
            ("write", {"path": "a.txt", "content": "x"}, "already_exists"),
            ("write", {"path": "../out", "content": "x"}, "outside_project"),
            ("write", {"path": "b"}, "bad_request"),
            ("write", {"path": "b", "content": None}, "bad_request"),
            ("edit", {"path": "a.txt", "old_text": "", "new_text": "x"}, "bad_request"),
            ("shell", {"command": " "}, "bad_request"),
            ("shell", {"command": "ls", "timeout_ms": 0}, "bad_request"),
            ("shell", {"command": "ls", "timeout_ms": True}, "bad_request"),
        ):
            with self.subTest(args=args):
                self.assertTrue(self.run_tool(name, **args).content.startswith(code))
        self.run_tool("read", path="a.txt", end_line=1)
        self.assertTrue(self.run_tool("write", path="a.txt", content="x").content.startswith("not_read"))
        self.file.write_text("changed\n")
        result = self.run_tool("edit", path="a.txt", old_text="changed", new_text="x")
        self.assertTrue(result.content.startswith("stale_file"))
        self.assertEqual(self.asked, [])

    def test_edits_that_cannot_match_are_not_asked_about(self):
        self.file.write_bytes(b"x\r\nx\r\n")
        self.run_tool("read", path="a.txt")
        for old, code in (("zzz", "no_match"), ("x", "multiple_matches")):
            result = self.run_tool("edit", path="a.txt", old_text=old, new_text="y")
            self.assertTrue(result.content.startswith(code), result.content)
        self.assertEqual(self.asked, [])
        self.assertFalse(self.run_tool("edit", path="a.txt", old_text="x\nx\n", new_text="y\n").is_error)

    def test_literal_backslash_n_is_explained(self):
        self.run_tool("read", path="a.txt")
        result = self.run_tool("edit", path="a.txt", old_text="one\\ntwo", new_text="x")
        self.assertIn("real newline", result.content)
        result = self.run_tool("edit", path="a.txt", old_text="zzz", new_text="x")
        self.assertNotIn("real newline", result.content)

    def test_read_shows_line_numbers(self):
        self.file.write_bytes(b"a\r\n\nb\x0cc")
        result = self.run_tool("read", path="a.txt")
        self.assertEqual(result.content, "[lines 1-3 of 3]\n1\ta\r\n2\t\n3\tb\x0cc")
        self.assertTrue(self.run_tool("read", path="a.txt", start_line=3).content.endswith("\n3\tb\x0cc"))
        result = self.run_tool("edit", path="a.txt", old_text="3\tb", new_text="x")
        self.assertIn("Leave out the line number", result.content)

    def test_partial_diff_is_called_out(self):
        self.run_tool("write", path="big", content="line\n" * 30_000)
        self.run_tool("write", path="big", content="small\n")
        self.assertTrue(self.asked[-1].body.startswith("WARNING"))

    def test_ctrl_c_says_whether_it_ran(self):
        def stop(*_):
            raise KeyboardInterrupt

        for at_prompt, expected in ((True, "not run"), (False, "may have partly run")):
            box = Toolbox(self.root, stop if at_prompt else lambda _: True)
            calls = [("shell", {"command": "true"}), ("shell", {"command": "true"})]
            chat = Chat(FakeProvider(use(*calls)), box)
            with mock.patch("ancy.tools.call_tool", stop), self.assertRaises(KeyboardInterrupt):
                chat.ask("q", lambda _: None)
            first, second = chat.messages[2]["content"]
            self.assertIn(expected, first.content)
            self.assertIn("not run", second.content)

    def test_change_during_approval_is_refused(self):
        self.run_tool("read", path="a.txt")
        self.box.approve = lambda _: self.file.write_text("mine\n") > 0
        result = self.run_tool("write", path="a.txt", content="x")
        self.assertTrue(result.content.startswith("stale_file"))
        self.assertEqual(self.file.read_text(), "mine\n")


if __name__ == "__main__":
    unittest.main()
