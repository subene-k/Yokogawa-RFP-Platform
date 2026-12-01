"""Token prices (USD per million tokens), Anthropic first-party list prices as of 2026-11 (claude-api skill).

Cache writes are billed at 1.25x input, cache reads at the listed cache-read price. Used for the usage
dashboard (Phase 10); figures are estimates, the Anthropic invoice is authoritative.

Models used by the platform (D-040): Claude Opus 5.5 (heavy), Claude Sonnet 5.5 (standard), Claude Haiku 5.5
(light). Claude Haiku 5.5 is priced higher for prompts over 100K tokens ($0.50 / $2.50).
"""

from __future__ import annotations

# model -> (input, output, cache_read)
PRICES: dict[str, tuple[float, float, float]] = {
    "claude-opus-5-5": (4.00, 20.00, 0.20),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
    "claude-opus-5": (5.00, 25.00, 0.50),
    "claude-sonnet-5": (2.00, 10.00, 0.20),
}

# Prompt-size price step: model -> (prompt token threshold, (input, output, cache_read) above it).
# The long-prompt cache-read price is assumed at 10% of input, like the base rate.
LONG_PROMPT: dict[str, tuple[int, tuple[float, float, float]]] = {
    "claude-haiku-5-5": (100_000, (0.50, 2.50, 0.05)),
}


def cost_usd(model: str, input_tokens: int, output_tokens: int, cache_read: int = 0, cache_write: int = 0) -> float:
    price = PRICES.get(model)
    if price is None:
        return 0.0
    step = LONG_PROMPT.get(model)
    if step is not None and input_tokens + cache_read + cache_write > step[0]:
        price = step[1]
    inp, out, read = price
    total = (input_tokens * inp + output_tokens * out + cache_read * read + cache_write * inp * 1.25) / 1_000_000
    return round(total, 6)
