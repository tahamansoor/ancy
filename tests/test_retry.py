import subprocess
import sys
import unittest

from ancy.chat import RETRY_DELAYS, Chat
from ancy.llm import LLMError, Reply
from ancy.tools import Toolbox


class Flaky:
    model = "fake"

    def __init__(self, failures, text_first=False, retryable=True):
        self.failures, self.text_first, self.retryable = failures, text_first, retryable
        self.calls = 0

    def reply(self, system, messages, tools, on_text):
        self.calls += 1
        if self.text_first:
            on_text("half")
        if self.calls <= self.failures:
            raise LLMError("busy.", self.retryable)
        return Reply(["ok"], "end_turn")


class RetryTest(unittest.TestCase):
    def ask(self, provider):
        self.waits, self.notes = [], []
        chat = Chat(provider, Toolbox("."), sleep=self.waits.append)
        return chat.ask("q", lambda _: None, on_retry=self.notes.append)

    def test_passing_errors_are_retried(self):
        self.assertEqual(self.ask(Flaky(2)).stop_reason, "end_turn")
        self.assertEqual(self.waits, list(RETRY_DELAYS[:2]))
        self.assertEqual(len(self.notes), 2)

    def test_gives_up(self):
        for provider, calls in (
            (Flaky(99), len(RETRY_DELAYS) + 1),
            (Flaky(99, retryable=False), 1),
            (Flaky(99, text_first=True), 1),  # text was already on screen
        ):
            with self.assertRaises(LLMError):
                self.ask(provider)
            self.assertEqual(provider.calls, calls)


class StartupTest(unittest.TestCase):
    def test_no_model_library_is_loaded_until_needed(self):
        code = (
            "import sys, ancy.cli;"
            "print([m for m in ('anthropic', 'google.genai') if m in sys.modules])"
        )
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
        self.assertEqual(out.stdout, "[]\n")


if __name__ == "__main__":
    unittest.main()
