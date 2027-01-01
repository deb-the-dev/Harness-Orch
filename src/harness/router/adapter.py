"""Provider adapter: LiteLLM used as an in-process library (decision from spike 2).

Retries are ours, not LiteLLM's: num_retries is 0 so a failing provider fails over at once.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

import litellm

from .models import ModelSpec

litellm.drop_params = True
litellm.suppress_debug_info = True


class ProviderFailover(Exception):
    """A failure that justifies trying the next allowed model: 429, 5xx, 408, timeouts, connection errors."""

    def __init__(self, kind: str, detail: str = ""):
        super().__init__(f"{kind}: {detail}")
        self.kind, self.detail = kind, detail


class ProviderFatal(Exception):
    """A failure another model would repeat: bad request, auth, content policy."""

    def __init__(self, kind: str, detail: str = ""):
        super().__init__(f"{kind}: {detail}")
        self.kind, self.detail = kind, detail


@dataclass(frozen=True)
class Completion:
    text: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: float
    provider_model: str
    cached_input_tokens: int = 0
    cache_write_tokens: int = 0
    reasoning_tokens: int = 0
    response_cost_usd: float | None = None
    provider_service_tier: str | None = None


def _safe_int(val: object) -> int:
    try:
        return int(val) if val is not None else 0
    except (TypeError, ValueError):
        return 0


def _extract_usage_details(usage: object) -> tuple[int, int, int]:
    """Return (cached_input_tokens, cache_write_tokens, reasoning_tokens) across OpenAI/Anthropic/Gemini shapes."""
    prompt_details = getattr(usage, "prompt_tokens_details", None)
    if isinstance(prompt_details, dict):
        cached_in = _safe_int(prompt_details.get("cached_tokens"))
        cache_write = _safe_int(prompt_details.get("cache_write_tokens"))
    else:
        cached_in = _safe_int(getattr(prompt_details, "cached_tokens", 0))
        cache_write = _safe_int(getattr(prompt_details, "cache_write_tokens", 0))

    if not cached_in:
        cached_in = _safe_int(getattr(usage, "cache_read_input_tokens", 0))
    if not cache_write:
        cache_write = _safe_int(getattr(usage, "cache_creation_input_tokens", 0))

    comp_details = getattr(usage, "completion_tokens_details", None)
    if isinstance(comp_details, dict):
        reasoning = _safe_int(comp_details.get("reasoning_tokens"))
    else:
        reasoning = _safe_int(getattr(comp_details, "reasoning_tokens", 0))
    if not reasoning:
        reasoning = _safe_int(getattr(usage, "reasoning_tokens", 0))
    return cached_in, cache_write, reasoning


def _extract_response_cost(response: object) -> float | None:
    hidden = getattr(response, "_hidden_params", None)
    if isinstance(hidden, dict):
        raw_cost = hidden.get("response_cost")
        if isinstance(raw_cost, (int, float)) and raw_cost >= 0:
            return float(raw_cost)
    try:
        computed = litellm.completion_cost(completion_response=response)
        if isinstance(computed, (int, float)) and computed >= 0:
            return float(computed)
    except Exception:                                       # noqa: BLE001  (custom/mock models have no LiteLLM price entry)
        return None
    return None


def classify(e: Exception) -> Exception:
    status = getattr(e, "status_code", None)
    name = type(e).__name__
    if status == 429:
        return ProviderFailover("rate_limited", str(e)[:200])
    if status is not None and (status >= 500 or status == 408):
        return ProviderFailover(f"http_{status}", str(e)[:200])
    if isinstance(e, (litellm.Timeout, litellm.APIConnectionError)) or "Timeout" in name:
        return ProviderFailover("timeout" if "Timeout" in name else "connection", str(e)[:200])
    return ProviderFatal(f"http_{status}" if status else name, str(e)[:200])


class LiteLLMAdapter:
    def __init__(self, timeout_s: float = 30.0):
        self.timeout_s = timeout_s

    async def complete(self, spec: ModelSpec, messages: list[dict], max_tokens: int = 1024) -> Completion:
        t0 = time.perf_counter()
        try:
            r = await litellm.acompletion(model=spec.litellm_model, messages=messages, api_base=spec.api_base, api_key=spec.api_key,
                                          max_tokens=max_tokens, timeout=self.timeout_s, num_retries=0)
        except Exception as e:                              # noqa: BLE001  (classified, never swallowed)
            raise classify(e) from e
        u = r.usage
        cached_in, cache_write, reasoning = _extract_usage_details(u)
        response_cost = _extract_response_cost(r)
        service_tier = getattr(r, "service_tier", None)
        provider_model = getattr(r, "model", None) or spec.litellm_model
        return Completion(
            r.choices[0].message.content or "",
            int(u.prompt_tokens),
            int(u.completion_tokens),
            (time.perf_counter() - t0) * 1000,
            provider_model,
            cached_input_tokens=cached_in,
            cache_write_tokens=cache_write,
            reasoning_tokens=reasoning,
            response_cost_usd=response_cost,
            provider_service_tier=service_tier if isinstance(service_tier, str) else None,
        )
