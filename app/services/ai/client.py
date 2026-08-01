"""Thin wrapper around the Anthropic SDK.

Centralizes model selection, streaming (so long generations never hit HTTP
timeouts), retry behavior, refusal handling, and pause_turn continuation
for server-side tools (web search).
"""

from __future__ import annotations

import json
from typing import Any

import anthropic

from app.logging_config import get_logger

log = get_logger(__name__)


class AIError(RuntimeError):
    """Raised when an AI call fails after retries."""


class AIRefusalError(AIError):
    """Raised when the model declines a request for safety reasons."""


class ClaudeClient:
    """Async Claude client used by all editorial AI services."""

    def __init__(self, api_key: str, model: str = "claude-opus-5") -> None:
        # SDK retries 429/5xx/connection errors automatically.
        self._client = anthropic.AsyncAnthropic(api_key=api_key, max_retries=3)
        self.model = model

    async def complete(
        self,
        *,
        system: str,
        user: str,
        max_tokens: int = 16000,
        tools: list[dict[str, Any]] | None = None,
        output_schema: dict[str, Any] | None = None,
        max_continuations: int = 5,
    ) -> anthropic.types.Message:
        """Run a single-turn request and return the final message.

        Streams internally and continues automatically on ``pause_turn``
        (which occurs when server-side web search runs long).
        """
        messages: list[dict[str, Any]] = [{"role": "user", "content": user}]
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "system": system,
        }
        if tools:
            kwargs["tools"] = tools
        if output_schema:
            kwargs["output_config"] = {
                "format": {"type": "json_schema", "schema": output_schema}
            }

        for _ in range(max_continuations):
            try:
                async with self._client.messages.stream(
                    messages=messages, **kwargs
                ) as stream:
                    response = await stream.get_final_message()
            except anthropic.APIConnectionError as exc:
                raise AIError(f"Could not reach the Anthropic API: {exc}") from exc
            except anthropic.RateLimitError as exc:
                raise AIError("Anthropic rate limit exceeded — try again shortly.") from exc
            except anthropic.APIStatusError as exc:
                raise AIError(f"Anthropic API error {exc.status_code}: {exc.message}") from exc

            if response.stop_reason == "refusal":
                raise AIRefusalError(
                    "The model declined this request for safety reasons."
                )
            if response.stop_reason == "pause_turn":
                # Server-side tool loop paused — re-send to resume.
                messages = [
                    {"role": "user", "content": user},
                    {"role": "assistant", "content": response.content},
                ]
                continue
            return response

        raise AIError("Request did not complete after multiple continuations.")

    async def complete_text(self, **kwargs: Any) -> str:
        """Like :meth:`complete` but returns the concatenated text blocks."""
        response = await self.complete(**kwargs)
        return "".join(
            block.text for block in response.content if block.type == "text"
        ).strip()

    async def complete_json(self, **kwargs: Any) -> dict[str, Any]:
        """Run a structured-output request and parse the JSON response."""
        text = await self.complete_text(**kwargs)
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            log.error("ai_json_parse_failed", preview=text[:300])
            raise AIError("The model returned malformed JSON.") from exc
