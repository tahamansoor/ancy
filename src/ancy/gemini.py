"""Gemini as ancy's model. History arrives in ancy's shape and is converted here."""

from collections.abc import Callable

from google import genai
from google.genai import errors, types

from ancy.llm import LLMError, Reply

MODEL = "gemini-3.8-flash"
DECLINED = {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "MODEL_ARMOR"}


def to_content(message: dict) -> types.Content:
    content = message["content"]
    if isinstance(content, str):
        content = [types.Part(text=content)]
    role = "model" if message["role"] == "assistant" else "user"
    return types.Content(role=role, parts=content)


class Gemini:
    def __init__(self, client: genai.Client | None = None, model: str = MODEL):
        self._client = client or genai.Client()  # GEMINI_API_KEY or GOOGLE_API_KEY
        self.model = model

    def reply(self, system: str, messages: list, on_text: Callable[[str], None]) -> Reply:
        parts, finish, blocked = [], None, False
        try:
            for chunk in self._client.models.generate_content_stream(
                model=self.model,
                contents=[to_content(m) for m in messages],
                config=types.GenerateContentConfig(system_instruction=system),
            ):
                if chunk.prompt_feedback and chunk.prompt_feedback.block_reason:
                    blocked = True
                for candidate in (chunk.candidates or [])[:1]:
                    finish = candidate.finish_reason or finish
                    for part in (candidate.content and candidate.content.parts) or []:
                        # Every part is kept unchanged: some carry signatures
                        # that must be sent back with the next request.
                        parts.append(part)
                        if part.text and not part.thought:
                            on_text(part.text)
        except errors.APIError as e:
            if e.code == 429:
                raise LLMError("Gemini rate or quota limit reached. Wait and try again.") from None
            raise LLMError(f"Gemini returned an error ({e.code}): {e.message}") from None
        except Exception as e:  # network failures surface as the HTTP library's own types
            raise LLMError(f"Could not get an answer from Gemini: {e}") from None

        if blocked:
            return Reply(parts, "refusal")
        if finish is None:  # the stream ended before the answer did
            raise LLMError("The reply was cut off. Try again.")
        if finish == types.FinishReason.STOP:
            return Reply(parts, "end_turn")
        if finish == types.FinishReason.MAX_TOKENS:
            return Reply(parts, "max_tokens")
        if finish.name in DECLINED:
            return Reply(parts, "refusal")
        raise LLMError(f"Gemini stopped without finishing the answer ({finish.name}).")
