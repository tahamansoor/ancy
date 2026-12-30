"""What ancy needs from a model, and the Claude version of it.

The Claude library is imported only when Claude is used: it is slow to load.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    import anthropic

MODEL = "claude-opus-5-6"


@dataclass
class ToolCall:
    id: str | None  # Gemini may not give one
    name: str
    args: object  # chosen by the model, so not trusted


@dataclass
class ToolResult:
    id: str | None
    name: str
    content: str
    is_error: bool = False


# History is a list of {"role", "content"}. The role is "user" (text), "assistant"
# (the provider's blocks, or text) or "tool" (a list of ToolResult).
@dataclass
class Reply:
    content: list  # the provider's own blocks, to be sent back unchanged
    stop_reason: str  # end_turn, tool_use, max_tokens or refusal
    tool_calls: list[ToolCall] = field(default_factory=list)


class LLMError(Exception):
    """A request failed. The message is written for the person at the terminal.

    retryable means the same request may well succeed a little later.
    """

    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


class Provider(Protocol):
    def reply(self, system: str, messages: list, tools: list, on_text: Callable[[str], None]) -> Reply:
        """Stream one answer, passing text to on_text as it arrives.

        tools is a list of {"name", "description", "parameters"} (JSON schema).
        """


def to_claude(message: dict) -> dict:
    if message["role"] != "tool":
        return message
    results = [
        {"type": "tool_result", "tool_use_id": r.id, "content": r.content, "is_error": r.is_error}
        for r in message["content"]
    ]
    return {"role": "user", "content": results}


class Claude:
    def __init__(self, client: anthropic.Anthropic | None = None, model: str = MODEL):
        if client is None:
            import anthropic

            client = anthropic.Anthropic()
        self._client = client
        self.model = model

    def reply(self, system: str, messages: list, tools: list, on_text: Callable[[str], None]) -> Reply:
        declared = [
            {
                "name": t["name"],
                "description": t["description"],
                "input_schema": t["parameters"],
                "eager_input_streaming": True,
            }
            for t in tools
        ]
        import anthropic

        try:
            with self._client.beta.messages.stream(
                model=self.model,
                max_tokens=64000,
                system=system,
                messages=[to_claude(m) for m in messages],
                tools=declared,
                # Each step resends the history, so cache it.
                cache_control={"type": "ephemeral"},
                output_config={"effort": "medium"},
                # If Claude declines a request, the API retries it on another model.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            ) as stream:
                for text in stream.text_stream:
                    on_text(text)
                message = stream.get_final_message()
        except ValueError:  # the model sent tool arguments that are not JSON
            raise LLMError("Claude sent a tool call that could not be read. Try again.") from None
        except anthropic.AuthenticationError:
            raise LLMError("Claude rejected the credentials. Sign in again.") from None
        except anthropic.RateLimitError:
            raise LLMError("Rate limited. Wait a moment and try again.", retryable=True) from None
        except anthropic.APIConnectionError:
            raise LLMError("Could not reach Claude. Check your connection.", retryable=True) from None
        except anthropic.APIStatusError as e:
            busy = e.status_code >= 500 or e.type == "overloaded_error"
            raise LLMError(f"Claude returned an error ({e.status_code}): {e.message}", busy) from None
        except anthropic.AnthropicError as e:
            raise LLMError(str(e)) from None
        except TypeError as e:
            if "authentication method" not in str(e):
                raise
            raise LLMError(
                "No Claude credentials found. Run `ant auth login`, or set ANTHROPIC_API_KEY. "
                "ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart "
                "To use Gemini instead, start ancy with --provider gemini."
            ) from None
        if message.stop_reason is None:  # the stream ended before the answer did
            raise LLMError("The reply was cut off. Try again.", retryable=True)
        calls = [ToolCall(b.id, b.name, b.input) for b in message.content if b.type == "tool_use"]
        return Reply(list(message.content), message.stop_reason, calls)
