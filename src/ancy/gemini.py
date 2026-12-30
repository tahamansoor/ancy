"""Gemini as ancy's model. History arrives in ancy's shape and is converted here."""

from collections.abc import Callable

from google import genai
from google.genai import errors, types

from ancy.llm import LLMError, Reply, ToolCall

MODEL = "gemini-3.5-flash-lite"
DECLINED = {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "MODEL_ARMOR"}


def to_content(message: dict) -> types.Content:
    content = message["content"]
    if message["role"] == "tool":
        content = [
            types.Part(
                function_response=types.FunctionResponse(
                    id=r.id,
                    name=r.name,
                    response={"error" if r.is_error else "output": r.content},
                )
            )
            for r in content
        ]
    if isinstance(content, str):
        content = [types.Part(text=content)]
    role = "model" if message["role"] == "assistant" else "user"
    return types.Content(role=role, parts=content)


class Gemini:
    def __init__(self, client: genai.Client | None = None, model: str = MODEL):
        self._client = client or genai.Client()  # GEMINI_API_KEY or GOOGLE_API_KEY
        self.model = model

    def reply(self, system: str, messages: list, tools: list, on_text: Callable[[str], None]) -> Reply:
        parts, finish, blocked = [], None, False
        declared = [
            types.FunctionDeclaration(
                name=t["name"],
                description=t["description"],
                parameters_json_schema=t["parameters"],
            )
            for t in tools
        ]
        config = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=declared)] if declared else None,
            # ancy runs tools itself, so that its own checks always apply.
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        try:
            for chunk in self._client.models.generate_content_stream(
                model=self.model,
                contents=[to_content(m) for m in messages],
                config=config,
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
                message = "Gemini rate or quota limit reached. Wait and try again."
                raise LLMError(message, retryable=True) from None
            message = f"Gemini returned an error ({e.code}): {e.message}"
            raise LLMError(message, retryable=e.code >= 500) from None
        except Exception as e:  # network failures surface as the HTTP library's own types
            raise LLMError(f"Could not get an answer from Gemini: {e}", retryable=True) from None

        if blocked:
            return Reply(parts, "refusal")
        if finish is None:  # the stream ended before the answer did
            raise LLMError("The reply was cut off. Try again.", retryable=True)
        if finish == types.FinishReason.STOP:
            calls = [
                ToolCall(p.function_call.id, p.function_call.name, p.function_call.args or {})
                for p in parts
                if p.function_call
            ]
            return Reply(parts, "tool_use" if calls else "end_turn", calls)
        if finish == types.FinishReason.MAX_TOKENS:
            return Reply(parts, "max_tokens")
        if finish.name in DECLINED:
            return Reply(parts, "refusal")
        raise LLMError(f"Gemini stopped without finishing the answer ({finish.name}).")
