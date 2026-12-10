"""Model providers behind the gateway.

``AnthropicProvider`` calls Claude through the official Anthropic SDK (decision D-023). ``MockProvider`` is a
deterministic, clearly-labelled test double that returns schema-valid placeholder JSON; configuration refuses it
outside dev/test.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Protocol

import anthropic

from yrfp_gateway import mock_fixtures as fx
from yrfp_gateway.models import supports_server_fallback
from yrfp_gateway.pricing import cost_usd


@dataclass
class PreparedCall:
    """A fully-masked request ready for a provider (no personal data in clear text)."""

    skill: str
    model: str
    effort: str
    system: str
    content: list[dict[str, Any]]
    json_schema: dict[str, Any] | None
    max_tokens: int
    tier: str = "standard"


@dataclass
class ProviderResult:
    model: str
    stop_reason: str
    text: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    cost_usd: float
    provider: str = ""  # which provider actually answered (hybrid routing); empty = the configured one


class ProviderError(Exception):
    def __init__(self, status: int, code: str, detail: str, usage: dict[str, Any] | None = None) -> None:
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail
        self.usage = usage  # tokens and cost of a billed but unusable answer (e.g. cut off), for metering


class Provider(Protocol):
    name: str

    def complete(self, call: PreparedCall) -> ProviderResult: ...


class AnthropicProvider:
    name = "anthropic"
    FALLBACK_BETA = "server-side-fallback-2026-07-01"

    def __init__(self, api_key: str, *, timeout_seconds: float = 600.0, client: Any | None = None) -> None:
        self.client = client or anthropic.Anthropic(api_key=api_key, timeout=timeout_seconds, max_retries=2)

    def complete(self, call: PreparedCall) -> ProviderResult:
        output_config: dict[str, Any] = {"effort": call.effort}
        if call.json_schema is not None:
            output_config["format"] = {"type": "json_schema", "schema": call.json_schema}
        # Same request shape on Opus 5.5, Sonnet 5.5 and Haiku 5.5: adaptive thinking + output_config.effort,
        # no temperature / budget_tokens, no forced tool_choice (JSON comes from output_config.format).
        params: dict[str, Any] = {
            "model": call.model,
            "max_tokens": call.max_tokens,
            "system": call.system,
            "messages": [{"role": "user", "content": call.content}],
            "thinking": {"type": "adaptive"},
            "output_config": output_config,
        }
        if supports_server_fallback(call.model):
            # Server-side refusal fallback (D-024). Claude Haiku 5.5 has none, so it is only sent where supported.
            params["betas"] = [self.FALLBACK_BETA]
            params["fallbacks"] = "default"
        try:
            # Streaming avoids HTTP timeouts on long tender inputs; get_final_message() returns the full response.
            with self.client.beta.messages.stream(**params) as stream:
                message = stream.get_final_message()
        except anthropic.BadRequestError as exc:
            if "credit balance" in _error_info(exc)[1].lower():
                raise ProviderError(
                    502,
                    "provider_no_credit",
                    "The AI provider account has run out of credit. Ask your administrator to top it up.",
                ) from exc
            raise ProviderError(
                502, "provider_bad_request", f"The AI provider rejected the request: {exc.message}"
            ) from exc
        except anthropic.AuthenticationError as exc:
            raise ProviderError(502, "provider_auth", "The AI provider rejected the gateway credentials.") from exc
        except anthropic.PermissionDeniedError as exc:
            raise ProviderError(
                502, "provider_permission", "The AI provider key lacks permission for this model."
            ) from exc
        except anthropic.RateLimitError as exc:
            raise ProviderError(429, "provider_rate_limited", "The AI provider is rate limiting requests.") from exc
        except anthropic.APIStatusError as exc:
            # Errors that arrive inside a stream carry HTTP 200; the error type tells what happened (no content).
            kind, msg = _error_info(exc)
            if kind == "overloaded_error":
                raise ProviderError(503, "provider_overloaded", "The AI provider is overloaded. Try again.") from exc
            raise ProviderError(
                502, "provider_error", f"AI provider error ({exc.status_code}, {kind}): {msg}"[:300]
            ) from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError(503, "provider_unreachable", "The AI provider could not be reached.") from exc

        stop = message.stop_reason or "unknown"
        if stop == "refusal":
            details = getattr(message, "stop_details", None)
            category = getattr(details, "category", None) if details else None
            raise ProviderError(422, "provider_refusal", f"The model declined this request (category: {category}).")
        if stop == "max_tokens":
            u0 = message.usage
            read = getattr(u0, "cache_read_input_tokens", 0) or 0
            write = getattr(u0, "cache_creation_input_tokens", 0) or 0
            raise ProviderError(
                502,
                "output_truncated",
                "The AI response was cut off before it finished.",
                usage={
                    "model": message.model,
                    "inputTokens": u0.input_tokens,
                    "outputTokens": u0.output_tokens,
                    "cacheReadTokens": read,
                    "cacheWriteTokens": write,
                    "costUsd": cost_usd(message.model, u0.input_tokens, u0.output_tokens, read, write),
                },
            )
        text = "".join(str(getattr(b, "text", "")) for b in message.content if getattr(b, "type", "") == "text")
        u = message.usage
        cache_read = getattr(u, "cache_read_input_tokens", 0) or 0
        cache_write = getattr(u, "cache_creation_input_tokens", 0) or 0
        return ProviderResult(
            model=message.model,
            stop_reason=stop,
            text=text,
            input_tokens=u.input_tokens,
            output_tokens=u.output_tokens,
            cache_read_tokens=cache_read,
            cache_write_tokens=cache_write,
            cost_usd=cost_usd(message.model, u.input_tokens, u.output_tokens, cache_read, cache_write),
        )


def _error_info(exc: Exception) -> tuple[str, str]:
    """Error type and provider message from an Anthropic API error body (never request content)."""
    body = getattr(exc, "body", None)
    err = body.get("error") if isinstance(body, dict) else None
    if isinstance(err, dict):
        return str(err.get("type") or "unknown"), str(err.get("message") or "")
    return "unknown", str(getattr(exc, "message", "") or "")


def _placeholder(schema: dict[str, Any]) -> Any:
    """Minimal value that satisfies a JSON schema (enough for the platform's own schemas)."""
    t = schema.get("type")
    if isinstance(t, list):
        return None if "null" in t else _placeholder({**schema, "type": t[0]})
    if "enum" in schema:
        return schema["enum"][0]
    if t == "object":
        props = schema.get("properties", {})
        return {k: _placeholder(v) for k, v in props.items()}
    if t == "array":
        return []
    if t == "string":
        return "Sample text (test mode)."
    if t in ("integer", "number"):
        return 0
    if t == "boolean":
        return False
    return None


_PAGE_MARK = re.compile(r"\[\[(F\d+) p\.(\d+)(?: - [^\]]*)?\]\]")
_HEADING = re.compile(r"^((?:\d+\.)*\d+)\.?\s+([A-Z][^.;:]{1,90})$")
_MANDATORY = re.compile(r"\b(shall|must)\b", re.IGNORECASE)
_OPTIONAL = re.compile(r"\b(should|may|preferably|preferred)\b", re.IGNORECASE)
_TYPE_WORDS = [
    ("safety", r"\b(safety|SIL|IEC 61508|IEC 61511|hazard)"),
    ("compliance", r"\b(ISO|certif|comply|compliance|standard)"),
    ("pricing", r"\b(price|pricing|cost)"),
    ("training", r"\btrain"),
    ("support", r"\b(warranty|support|maintenance)"),
    ("delivery", r"\b(deliver|schedule|programme)"),
    ("submission", r"\b(submit|submission|proposal|bid)\b"),
]


def _mock_pages(content: list[dict[str, Any]]) -> list[tuple[str, int, str]]:
    """(file label, page number, text) for every page marker in the supplied documents."""
    pages: list[tuple[str, int, str]] = []
    for block in content:
        text = str(block.get("text", ""))
        if not text.startswith("<document"):
            continue
        marks = list(_PAGE_MARK.finditer(text))
        for i, m in enumerate(marks):
            end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
            body = text[m.end() : end].replace("</document>", "").strip()
            pages.append((m.group(1), int(m.group(2)), body))
    return pages


def mock_extraction(content: list[dict[str, Any]], master_codes: bool = False) -> dict[str, Any]:
    """Deterministic stand-in for requirement extraction, with valid page citations from the supplied pages.

    Numbered headings become sections; sentences with shall/must become mandatory requirements and
    should/may good-to-have ones. Sentences that only say "required" are left out on purpose, so the
    platform's own completeness check has something to find when testing with the mock.
    """
    nodes: list[dict[str, Any]] = []
    stack: list[tuple[str, str]] = []  # (number, ref)
    current = ""
    for label, page, body in _mock_pages(content):
        cite = f"{label} p.{page}"
        for raw in body.splitlines():
            line = raw.strip()
            if not line:
                continue
            h = _HEADING.match(line)
            if h and not _MANDATORY.search(line):
                number, heading = h.group(1), h.group(2).strip()
                while stack and not number.startswith(stack[-1][0] + "."):
                    stack.pop()
                ref = f"h{len(nodes) + 1}"
                nodes.append(
                    {
                        "ref": ref,
                        "parentRef": stack[-1][1] if stack else "",
                        "number": number,
                        "heading": heading,
                        "role": "informational",
                        "requiredLevel": "none",
                        "responseFormat": "review",
                        "sectionType": "other",
                        "text": "",
                        "citations": [cite],
                        "confidence": 90,
                    }
                )
                stack.append((number, ref))
                current = ref
                continue
            for sentence in re.split(r"(?<=[.;])\s+", line):
                mandatory = bool(_MANDATORY.search(sentence))
                if not mandatory and not _OPTIONAL.search(sentence):
                    continue
                kind = next((t for t, rx in _TYPE_WORDS if re.search(rx, sentence, re.IGNORECASE)), "technical")
                fmt = "upload" if re.search(r"certificate|datasheet|drawing", sentence, re.IGNORECASE) else "prose"
                words = re.sub(r"[^\w\s-]", "", sentence).split()
                nodes.append(
                    {
                        "ref": f"r{len(nodes) + 1}",
                        "parentRef": current,
                        "number": "",
                        "heading": " ".join(words[:8]) or "Requirement",
                        "role": "instruction" if kind == "submission" else "requirement",
                        "requiredLevel": "mandatory" if mandatory else "good_to_have",
                        "responseFormat": fmt,
                        "sectionType": kind,
                        "text": sentence.strip(),
                        "citations": [cite],
                        "confidence": 82 if mandatory else 64,
                    }
                )
    if master_codes:
        for n in nodes:
            n["masterCode"] = "" if n["role"] == "informational" else fx.master_code_for(f"{n['heading']} {n['text']}")
    return {"nodes": nodes}


_TAG_LINE = re.compile(r"^\[(r\d+)\] [^|]*\| ([^|]*)\| ?(.*)$", re.MULTILINE)


def mock_master_codes(content: list[dict[str, Any]]) -> dict[str, Any]:
    """Stand-in for master-code tagging: a keyword table (mock_fixtures.MASTER_CODE_HINTS); no match -> U1."""
    return {
        "items": [
            {"ref": ref, "masterCode": fx.master_code_for(f"{name} {text}")}
            for ref, name, text in _TAG_LINE.findall(_instruction(content))
        ]
    }


def mock_outline_draft(content: list[dict[str, Any]]) -> dict[str, Any]:
    """Stand-in for master-TOC section drafting: one opening line for the section, then up to two clause lines."""
    instruction = _instruction(content)
    section = instruction.split("Section:", 1)[-1].splitlines()[0].strip()
    title = re.sub(r"^[\w.]+\s+", "", section) or "this section"
    paras = [f"This section describes our approach to {title.lower()} for the project (sample text, test mode)."]
    for line in [ln for ln in instruction.splitlines() if ln.startswith("- ")][:2]:
        parts = line[2:].split(" | ")
        if len(parts) >= 2:
            paras.append(f"Clause {parts[0].strip()}: {fx.first_sentence(parts[1], 200)}")
    return {"paragraphs": paras}


_PASSAGE = re.compile(r"\[\[(L\d+)\]\][^\n]*\n(.*?)(?=\n\[\[L\d+\]\]|\Z)", re.DOTALL)
_ANSWER_PARA = re.compile(r"\[\[P\d+\]\] \(cites: ([^)]*)\)\n(.*?)(?=\n\[\[P\d+\]\]|\Z)", re.DOTALL)


def _doc(content: list[dict[str, Any]], label: str) -> str:
    head = f'<document label="{label}"'
    for block in content:
        text = str(block.get("text", ""))
        if text.startswith(head):
            return text.split("\n", 1)[1].replace("</document>", "")
    return ""


def _instruction(content: list[dict[str, Any]]) -> str:
    return next((str(c["text"]) for c in reversed(content) if c.get("type") == "text"), "")


def mock_draft(content: list[dict[str, Any]]) -> dict[str, Any]:
    """Stand-in for drafting: a realistic sample answer chosen by the requirement's topic (mock_fixtures); the first
    paragraph cites the first supplied passage, the last one has no source so the unsupported-claim flag can be seen.
    No passages -> a stated gap, never invented text."""
    passages = [m.group(1) for m in _PASSAGE.finditer(_doc(content, "LIB"))]
    if not passages:
        return {
            "paragraphs": [
                {
                    "text": "No approved library content covers this requirement yet; the answer must be written by "
                    "the section owner.",
                    "citations": [],
                }
            ],
            "gaps": ["No approved library content was found for this requirement."],
            "confidence": 10,
        }
    sample = fx.draft_for(_instruction(content))
    texts = [" ".join(m.group(2).split()) for m in _PASSAGE.finditer(_doc(content, "LIB"))]
    # One cited paragraph per supplied passage (up to 3): the topic sample first, then the passages' own wording.
    paras = [
        {"text": sample[i] if i < len(sample) else fx.first_sentence(texts[i], 300), "citations": [label]}
        for i, label in enumerate(passages[:3])
    ]
    paras.append({"text": "Details will be confirmed during the clarification phase.", "citations": []})
    return {"paragraphs": paras, "gaps": [], "confidence": 70}


_SOURCE = re.compile(r"\[\[([PQL]\d+)\]\][^\n]*\n(.*?)(?=\n\n\[\[[PQL]\d+\]\]|\Z)", re.DOTALL)


def mock_chat(content: list[dict[str, Any]]) -> dict[str, Any]:
    """Stand-in for RFP chat: one cited paragraph per source kind (tender page, requirement, library) with the
    source's first sentence, plus an uncited closing line so the "No sources" flag can be seen."""
    paras: list[dict[str, Any]] = []
    lead = {"RFP": "The tender states: ", "REQ": "The related requirement reads: ", "LIB": "Our standard offer: "}
    for doc in ("RFP", "REQ", "LIB"):
        m = _SOURCE.search(_doc(content, doc))
        if m:
            paras.append({"text": lead[doc] + fx.first_sentence(m.group(2), 300), "citations": [m.group(1)]})
    if not paras:
        return {
            "paragraphs": [
                {"text": "The tender documents and the library do not answer this question.", "citations": []}
            ],
            "found": False,
        }
    paras.append({"text": "Please check the cited pages before relying on this answer.", "citations": []})
    return {"paragraphs": paras, "found": True}


_OUTLINE_LINE = re.compile(r"^(\d+)\. (.+?) \[fill mode", re.MULTILINE)
_ANSWER_BLOCK = re.compile(r"\[\[(A\d+)\]\] ([^\n]*)\n([^\n]*)")


def mock_template_guidance(content: list[dict[str, Any]]) -> dict[str, Any]:
    """Stand-in for template analysis: one guidance line per chapter, from its title."""
    return {
        "sections": [
            {
                "ordinal": int(m.group(1)),
                "guidance": f"Describe the {m.group(2).strip().lower()} for this customer, using the approved answers "
                "and Yokogawa standard content.",
            }
            for m in _OUTLINE_LINE.finditer(_doc(content, "TEMPLATE"))
        ]
    }


def mock_synthesis(content: list[dict[str, Any]]) -> dict[str, Any]:
    """Stand-in for chapter writing: an opening sentence for the chapter's topic, then the first sentence of each
    approved answer and library passage used (up to 5)."""
    chapter = _instruction(content).split("CHAPTER:", 1)[-1].splitlines()[0].strip()
    paras = [fx.chapter_intro(chapter)]
    for _, name, text in _ANSWER_BLOCK.findall(_doc(content, "ANSWERS"))[:4]:
        paras.append(f"- {name.split(' ', 1)[-1].strip()}: {fx.first_sentence(text, 200)}")
    for _, _, text in _LIB_BLOCK.findall(_doc(content, "LIBRARY"))[:1]:
        paras.append(fx.first_sentence(text, 260))
    return {"paragraphs": paras}


_PILLAR_LINE = re.compile(r"\[(P\d+)\] (.+)")
_CRITERION_LINE = re.compile(r"Criterion: .*\(score (\d+)-(\d+)\)")


def mock_bid_fit(content: list[dict[str, Any]]) -> dict[str, Any]:
    """Stand-in for the bid / no-bid suggestion: the upper middle of each range with a neutral rationale."""
    scores = []
    lo, hi = 0, 10
    for line in _doc(content, "CRITERIA").splitlines():
        c = _CRITERION_LINE.search(line)
        if c:
            lo, hi = int(c.group(1)), int(c.group(2))
            continue
        p = _PILLAR_LINE.search(line)
        if p:
            scores.append({"pillar": p.group(1), "score": lo + round((hi - lo) * 0.6),
                           "rationale": f"The summary gives no specific evidence on {p.group(2).strip().lower()}; "
                                        "scored slightly above the middle for review."})  # fmt: skip
    return {"scores": scores}


def mock_refine(content: list[dict[str, Any]]) -> dict[str, Any]:
    """Stand-in for refinement: keeps the citations; "concise / shorter / brief" keeps the first sentence of each
    paragraph, other instructions keep the text unchanged."""
    instruction = _instruction(content).split("INSTRUCTION:", 1)[-1].strip().splitlines()[0][:80].lower()
    shorten = any(w in instruction for w in ("concise", "short", "brief", "summar"))
    paras = [
        {
            "text": fx.first_sentence(m.group(2), 400) if shorten else " ".join(m.group(2).split()),
            "citations": [c.strip() for c in m.group(1).split(",") if c.strip()],
        }
        for m in _ANSWER_PARA.finditer(_doc(content, "ANSWER"))
    ]
    return {
        "paragraphs": paras or [{"text": "Yokogawa complies with this requirement.", "citations": []}],
        "gaps": [],
        "confidence": 70,
    }


_TYPE_HINTS = {"DES-BLENDING": ("blend",), "DES-TMS": ("terminal", "tms", "loading"), "RSBM": ("dcs", "sis", "centum")}


_REASONS = {
    "missing": "No answer has been written for this requirement.",
    "requires_manual_check": "Formal constraint that can only be checked in the final document.",
    "non_compliant": "The answer states a deviation from the requirement.",
    "fully_compliant": "The answer addresses the requirement completely.",
}
_LIB_BLOCK = re.compile(r"\[\[(L\d+)\]\] ([^\n]*)\n([^\n]*)")
_REQ_BLOCK = re.compile(r"\[\[(R\d+)\]\][^\n]*\n(.*?)(?=\n\[\[R\d+\]\]|\Z)", re.DOTALL)


def mock_compliance(content: list[dict[str, Any]], schema: dict[str, Any]) -> dict[str, Any]:
    """Stand-in for the compliance assessment: answered -> fully compliant with the first (comply) code; formal
    constraints such as page limits -> manual check; "deviat" in the answer -> non-compliant with the last code."""
    item = schema.get("properties", {}).get("items", {}).get("items", {})
    codes = item.get("properties", {}).get("code", {}).get("enum", []) or [""]
    items = []
    for ref, body in _REQ_BLOCK.findall(_doc(content, "REQ")):
        req = body.split("Answer:", 1)[0].lower()
        answer = body.split("Answer:", 1)[-1].split("Linked evidence:", 1)[0].strip().lower()
        if not answer or answer == "(no answer)":
            status, risk, code = "missing", "high", codes[0]
        elif "page limit" in req or ("pages" in req and "maximum" in req):
            status, risk, code = "requires_manual_check", "medium", codes[0]
        elif "deviat" in answer:
            status, risk, code = "non_compliant", "high", codes[-1]
        else:
            status, risk, code = "fully_compliant", "low", codes[0]
        items.append(
            {
                "ref": ref,
                "status": status,
                "risk": risk,
                "reason": _REASONS[status],
                "suggestedFix": "" if status == "fully_compliant" else "State clearly how the requirement is met.",
                "code": code,
                "remark": "" if status == "fully_compliant" else "Subject to clarification.",
            }
        )
    return {"items": items}


def mock_tags(content: list[dict[str, Any]], schema: dict[str, Any]) -> dict[str, Any]:
    """Stand-in for auto-tagging: picks a vocabulary value only if it appears in the text, else "none"."""
    text = " ".join(str(c.get("text", "")) for c in content).lower()
    out: dict[str, Any] = {}
    for key, prop in schema.get("properties", {}).items():
        if prop.get("type") == "array":
            codes = prop.get("items", {}).get("enum", [])
            out[key] = [c for c in codes if any(h in text for h in _TYPE_HINTS.get(c, (c.lower(),)))]
        else:
            values = [v for v in prop.get("enum", []) if v != "none"]
            out[key] = next((v for v in values if v.lower() in text), "none")
    return out


class MockProvider:
    """Deterministic test double (dev / test only) with realistic, fictional sample output (mock_fixtures).

    The reported model is ``mock/<model the gateway would have used>``, so testers can check the per-skill model
    mapping (D-040) without any billed call.
    """

    name = "mock"

    def complete(self, call: PreparedCall) -> ProviderResult:
        props = (call.json_schema or {}).get("properties", {})
        if call.skill == "extract-rfp-requirements" and "nodes" in props:
            text = json.dumps(mock_extraction(call.content, master_codes="masterCode" in json.dumps(props)))
        elif call.skill == "rfp-generator" and "paragraphs" in props:
            text = json.dumps(mock_draft(call.content))
        elif call.skill == "chat" and "paragraphs" in props:
            text = json.dumps(mock_chat(call.content))
        elif call.skill == "rfp-refine-response" and "paragraphs" in props:
            text = json.dumps(mock_refine(call.content))
        elif call.skill == "assess-compliance" and "items" in props and call.json_schema is not None:
            text = json.dumps(mock_compliance(call.content, call.json_schema))
        elif call.skill == "template-analysis" and "sections" in props:
            text = json.dumps(mock_template_guidance(call.content))
        elif call.skill == "export-synthesise" and "paragraphs" in props:
            text = json.dumps(mock_synthesis(call.content))
        elif call.skill == "bid-fit" and "scores" in props:
            text = json.dumps(mock_bid_fit(call.content))
        elif call.skill == "tag-master-codes" and "items" in props:
            text = json.dumps(mock_master_codes(call.content))
        elif call.skill == "draft-outline-section" and "paragraphs" in props:
            text = json.dumps(mock_outline_draft(call.content))
        elif call.skill == "auto-tag" and call.json_schema is not None:
            text = json.dumps(mock_tags(call.content, call.json_schema))
        elif call.json_schema is not None:
            text = json.dumps(_placeholder(call.json_schema))
        else:
            instruction = next((c["text"] for c in reversed(call.content) if c.get("type") == "text"), "")
            text = f"Sample answer (test mode) to: {instruction[:200]}"
        chars = sum(len(c.get("text", "")) for c in call.content)
        return ProviderResult(
            model=f"mock/{call.model}",
            stop_reason="end_turn",
            text=text,
            input_tokens=chars // 4,
            output_tokens=len(text) // 4,
            cache_read_tokens=0,
            cache_write_tokens=0,
            cost_usd=0.0,
        )
