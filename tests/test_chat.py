import contextlib
import io
import unittest
from types import SimpleNamespace
from unittest import mock

import anthropic

from ancy.chat import Chat
from ancy.cli import repl, show
from ancy.llm import Claude, LLMError, Reply
from ancy.tools import Toolbox


class FakeProvider:
    model = "fake"

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.sent = []

    def reply(self, system, messages, tools, on_text):
        self.sent.append(list(messages))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        on_text("hi")
        return outcome


def ok(text="a"):
    return Reply([SimpleNamespace(text=text)], "end_turn")


class ChatTest(unittest.TestCase):
    def test_history_grows_and_earlier_turns_are_unchanged(self):
        provider = FakeProvider(ok("a"), ok("b"))
        chat = Chat(provider, Toolbox("."))
        chat.ask("one", lambda _: None)
        chat.ask("two", lambda _: None)
        self.assertEqual(provider.sent[1][:2], chat.messages[:2])
        kept = [m["content"] if m["role"] == "user" else m["content"][0].text for m in chat.messages]
        self.assertEqual(kept, ["one", "a", "two", "b"])

    def test_failed_turns_are_not_kept(self):
        chat = Chat(FakeProvider(LLMError("x"), KeyboardInterrupt(), Reply(["no"], "refusal")), Toolbox("."))
        for error in (LLMError, KeyboardInterrupt):
            with self.assertRaises(error):
                chat.ask("q", lambda _: None)
        chat.ask("q", lambda _: None)
        self.assertEqual(chat.messages, [])

    def test_repl_survives_errors_and_stops(self):
        chat = Chat(FakeProvider(LLMError("broken"), KeyboardInterrupt(), ok()), Toolbox("."))
        out = io.StringIO()
        with mock.patch("builtins.input", side_effect=["", "a", "b", "c", "/exit"]):
            with contextlib.redirect_stdout(out):
                repl(chat)
        for text in ("[broken]", "[Stopped.", "hi"):
            self.assertIn(text, out.getvalue())

    def test_empty_answer_is_explained(self):
        chat = Chat(FakeProvider(Reply([], "end_turn"), ok()), Toolbox("."))
        out = io.StringIO()
        with mock.patch("builtins.input", side_effect=["a", "b", "/exit"]):
            with contextlib.redirect_stdout(out):
                repl(chat)
        self.assertEqual(out.getvalue().count("gave no answer"), 1)

    def test_control_characters_are_dropped(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            show("a\x1b[2Jb\n\tc")
        self.assertEqual(out.getvalue(), "a[2Jb\n\tc")


class ClaudeTest(unittest.TestCase):
    def test_request_and_streaming(self):
        client = mock.MagicMock()
        stream = client.beta.messages.stream.return_value.__enter__.return_value
        stream.text_stream = ["he", "llo"]
        block = SimpleNamespace(type="text")
        stream.get_final_message.return_value = SimpleNamespace(content=[block], stop_reason="end_turn")
        heard = []
        reply = Claude(client).reply("sys", [], [], heard.append)
        self.assertEqual((reply.content, reply.stop_reason, heard), ([block], "end_turn", ["he", "llo"]))
        sent = client.beta.messages.stream.call_args.kwargs
        self.assertEqual(sent["model"], "claude-opus-5-6")
        self.assertEqual(sent["fallbacks"], "default")

    def test_missing_credentials_are_explained(self):
        # A real client with no credentials fails before anything is sent.
        client = anthropic.Anthropic()
        with mock.patch.object(client, "api_key", None), mock.patch.object(client, "auth_token", None):
            if client.credentials is not None:
                self.skipTest("this machine is signed in")
            with self.assertRaisesRegex(LLMError, "ant auth login"):
                Claude(client).reply("s", [{"role": "user", "content": "x"}], [], print)


if __name__ == "__main__":
    unittest.main()
