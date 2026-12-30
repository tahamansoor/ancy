import json
import tempfile
import unittest
from pathlib import Path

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
        self.assertIn("plum", json.loads(result.content)["content"])
        self.assertNotIn("hash", result.content)

    def test_only_offered_tools_run(self):
        self.assertEqual([d["name"] for d in DEFINITIONS], ["read", "search"])
        for name, args in (
            ("write", {"path": "a.txt", "content": "x"}),
            ("shell", {"command": "touch made"}),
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


if __name__ == "__main__":
    unittest.main()
