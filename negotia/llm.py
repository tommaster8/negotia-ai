"""Thin wrapper around the Claude API, shared by the narrator and the pure-LLM buyer.

Credentials come from the environment (ANTHROPIC_API_KEY, or a .env file in the project).
Without credentials the simulator still runs: messages fall back to templates and the
pure-LLM buyer is unavailable.
"""
from __future__ import annotations

import os
import threading
from functools import lru_cache

from dotenv import load_dotenv

from .data import ROOT

load_dotenv(ROOT / ".env")

MODEL = os.environ.get("NEGOTIA_MODEL", "claude-haiku-5-5")
# Server-side refusal fallback: if the model declines, the API re-runs the request on a
# recommended fallback model inside the same call.
FALLBACK_KWARGS = dict(betas=["server-side-fallback-2026-07-01"], fallbacks="default")

# USD per million tokens (input, output), first-party API prices, used for the cost log.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}

_usage_lock = threading.Lock()
USAGE: dict = {}  # model -> {"calls", "input_tokens", "output_tokens"}


def fallback_kwargs(model: str) -> dict:
    # Haiku has no server-side refusal fallback.
    return {} if "haiku" in model else FALLBACK_KWARGS


def _record(model: str, usage) -> None:
    if usage is None:
        return
    with _usage_lock:
        u = USAGE.setdefault(model, {"calls": 0, "input_tokens": 0, "output_tokens": 0})
        u["calls"] += 1
        u["input_tokens"] += getattr(usage, "input_tokens", 0) or 0
        u["output_tokens"] += getattr(usage, "output_tokens", 0) or 0


def spent_usd() -> float:
    """Estimated cost of every call made in this process so far."""
    with _usage_lock:
        total = 0.0
        for model, u in USAGE.items():
            p_in, p_out = PRICES.get(model, PRICES["claude-opus-5-5"])  # unknown model: assume Opus prices
            total += u["input_tokens"] / 1e6 * p_in + u["output_tokens"] / 1e6 * p_out
        return total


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


# The server holds its lock during these calls, so a dead connection must give up quickly.
CALL_TIMEOUT = 90  # seconds


def complete_text(system: str, prompt: str, effort: str = "low", max_tokens: int = 2000) -> str:
    """One short text completion. Raises LLMError on API failure or refusal."""
    import anthropic

    try:
        response = get_client().beta.messages.create(
            model=MODEL,
            max_tokens=max_tokens,
            timeout=CALL_TIMEOUT,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": effort},
            **fallback_kwargs(MODEL),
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


def complete_structured(system: str, prompt: str, schema, effort: str = "medium", max_tokens: int = 4000,
                        model: str | None = None):
    """One completion validated against a Pydantic schema. Raises LLMError on failure."""
    import anthropic

    model = model or MODEL
    try:
        response = get_client().beta.messages.parse(
            model=model,
            max_tokens=max_tokens,
            timeout=CALL_TIMEOUT,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_format=schema,
            output_config={"effort": effort},
            **fallback_kwargs(model),
        )
    except anthropic.RateLimitError as e:
        raise LLMError(f"rate limited: {e}") from e
    except anthropic.APIStatusError as e:
        raise LLMError(f"API error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise LLMError(f"connection error: {e}") from e
    _record(model, getattr(response, "usage", None))
    if response.stop_reason == "refusal" or response.parsed_output is None:
        raise LLMError(f"no valid structured output (stop_reason={response.stop_reason})")
    return response.parsed_output
