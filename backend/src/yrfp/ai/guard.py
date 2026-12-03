"""Input guard for AI calls (Phase 11).

A document with (almost) no readable text must not be sent to a model: small local models then describe the
prompt instead ("The user has provided a document labeled 'F1'..."). The gateway refuses such requests too
(``insufficient_text``) and rejects answers that echo the prompt (``output_rejected``); this check avoids the call.
"""

from __future__ import annotations

import re

MIN_DOCUMENT_CHARS = 12  # letters / digits; matches the gateway's YRFP_GW_MIN_DOCUMENT_CHARS default

_PAGE_MARKER = re.compile(r"\[\[[^\]]{0,80}\]\]")


def meaningful_chars(text: str) -> int:
    return sum(ch.isalnum() for ch in _PAGE_MARKER.sub("", text or ""))


def has_enough_text(*texts: str) -> bool:
    return sum(meaningful_chars(t) for t in texts) >= MIN_DOCUMENT_CHARS
