"""One conversation. History only ever grows; old turns are never edited."""

from collections.abc import Callable

from ancy.llm import Provider, Reply

SYSTEM = (
    "You are ancy, a coding assistant working in a terminal. "
    "You cannot read files or run commands yet, so say so if asked to."
)


class Chat:
    def __init__(self, provider: Provider):
        self.provider = provider
        self.messages: list = []

    def ask(self, text: str, on_text: Callable[[str], None]) -> Reply:
        question = {"role": "user", "content": text}
        reply = self.provider.reply(SYSTEM, [*self.messages, question], on_text)
        # Saved only once the answer is complete: an error, Ctrl-C or a refusal
        # leaves no half-finished turn behind.
        if reply.stop_reason != "refusal" and reply.content:
            self.messages += [question, {"role": "assistant", "content": reply.content}]
        return reply
