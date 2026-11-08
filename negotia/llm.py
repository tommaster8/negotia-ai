"""Thin wrapper around the Claude API, shared by the narrator and the pure-LLM buyer.

Credentials come from the environment (ANTHROPIC_API_KEY, or a .env file in the project).
Without credentials the simulator still runs: messages fall back to templates and the
pure-LLM buyer is unavailable.
"""
from __future__ import annotations

import os
from functools import lru_cache

from dotenv import load_dotenv

from .data import ROOT

load_dotenv(ROOT / ".env")

MODEL = os.environ.get("NEGOTIA_MODEL", "claude-opus-5-5")
# Server-side refusal fallback: if the model declines, the API re-runs the request on a
# recommended fallback model inside the same call.
FALLBACK_KWARGS = dict(betas=["server-side-fallback-2026-07-01"], fallbacks="default")


def llm_available() -> bool:
    if os.environ.get("NEGOTIA_LLM", "on").lower() == "off":
        return False
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


@lru_cache(maxsize=1)
def get_client():
    import anthropic

    return anthropic.Anthropic()


class LLMError(RuntimeError):
    pass


def complete_text(system: str, prompt: str, effort: str = "low", max_tokens: int = 2000) -> str:
    """One short text completion. Raises LLMError on API failure or refusal."""
    import anthropic

    try:
        response = get_client().beta.messages.create(
            model=MODEL,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": effort},
            **FALLBACK_KWARGS,
        )
    except anthropic.RateLimitError as e:
        raise LLMError(f"rate limited: {e}") from e
    except anthropic.APIStatusError as e:
        raise LLMError(f"API error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise LLMError(f"connection error: {e}") from e
    if response.stop_reason == "refusal":
        raise LLMError("model declined the request")
    return "".join(b.text for b in response.content if b.type == "text").strip()


def complete_structured(system: str, prompt: str, schema, effort: str = "medium", max_tokens: int = 4000):
    """One completion validated against a Pydantic schema. Raises LLMError on failure."""
    import anthropic

    try:
        response = get_client().beta.messages.parse(
            model=MODEL,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_format=schema,
            output_config={"effort": effort},
            **FALLBACK_KWARGS,
        )
    except anthropic.RateLimitError as e:
        raise LLMError(f"rate limited: {e}") from e
    except anthropic.APIStatusError as e:
        raise LLMError(f"API error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise LLMError(f"connection error: {e}") from e
    if response.stop_reason == "refusal" or response.parsed_output is None:
        raise LLMError(f"no valid structured output (stop_reason={response.stop_reason})")
    return response.parsed_output
