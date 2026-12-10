"""Which Claude model and effort each AI skill uses (decision D-040, resolves open question Q-40).

The gateway decides the model, not the caller: a skill in ``SKILL_TIERS`` always runs on its tier, so a caller
cannot quietly upgrade (or downgrade) a critical task. Unknown skills use the tier the caller asked for.

Tiers (defaults, each overridable per deployment with ``YRFP_GW_MODEL_*`` / ``YRFP_GW_EFFORT_*``; single skills can
be pinned to another model or effort with ``YRFP_GW_SKILL_MODELS`` / ``YRFP_GW_SKILL_EFFORTS``, JSON objects):

* ``light``    - Claude Haiku 5.5, effort low: short, low-risk text (file explainer notes, tagging, classification).
* ``standard`` - Claude Sonnet 5.5, effort medium: routine single-section work and chat-style answers.
* ``heavy``    - Claude Opus 5.5, effort high: critical analysis where a miss is costly (RFP summary,
  requirements extraction, compliance verdicts, drafting).
"""

from __future__ import annotations

from typing import Literal

Tier = Literal["heavy", "standard", "light"]
Effort = Literal["low", "medium", "high", "xhigh", "max"]

SKILL_TIERS: dict[str, Tier] = {
    # heavy: a mistake here is expensive (missed mandatory requirement, wrong compliance verdict, weak draft)
    "rfp-summary": "heavy",
    "extract-rfp-requirements": "heavy",
    "assess-compliance": "heavy",
    "rfp-generator": "heavy",
    "tag-master-codes": "heavy",  # Phase 12: tender clause -> master proposal section (Q-61: Opus)
    # standard: routine, single-section, human-reviewed straight away
    "rfp-refine-response": "standard",
    "chat": "standard",
    "derive-key-dates": "standard",
    "export-synthesise": "standard",  # Phase 9: export chapter written from approved answers, reviewed before sending
    "bid-fit": "standard",  # Phase 10: bid / no-bid scorecard suggestion
    "draft-outline-section": "standard",  # Phase 12: 'Generated' text of a master-TOC section
    # light: short descriptive or classification output
    "file-explainer": "light",
    "auto-tag": "light",
    "classify-section": "light",
    "template-analysis": "light",  # Phase 9: one guidance line per template chapter
}

# Models that accept the server-side refusal fallback (beta ``server-side-fallback-2026-07-01``,
# ``fallbacks: "default"``). Claude Haiku 5.5 has no server-side fallback: a refusal there is reported as is.
SERVER_FALLBACK_MODELS = frozenset({"claude-opus-5-5", "claude-sonnet-5-5", "claude-opus-5", "claude-fable-5-2"})


def supports_server_fallback(model: str) -> bool:
    return model in SERVER_FALLBACK_MODELS
