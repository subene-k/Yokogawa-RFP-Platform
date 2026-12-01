"""Token prices (USD per million tokens), Anthropic first-party list prices as of 2026-11 (claude-api skill).

Cache writes are billed at 1.25x input, cache reads at the listed cache-read price. Used for the usage
dashboard (Phase 10); figures are estimates, the Anthropic invoice is authoritative.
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


def cost_usd(model: str, input_tokens: int, output_tokens: int, cache_read: int = 0, cache_write: int = 0) -> float:
    price = PRICES.get(model)
    if price is None:
        return 0.0
    inp, out, read = price
    total = (input_tokens * inp + output_tokens * out + cache_read * read + cache_write * inp * 1.25) / 1_000_000
    return round(total, 6)
