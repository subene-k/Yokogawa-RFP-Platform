from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Tier = Literal["heavy", "standard", "light"]

MAX_DOC_CHARS = 2_000_000


class _Model(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class DocumentIn(_Model):
    """Untrusted document text (tender pages). Always delimited and labelled in the prompt."""

    label: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_.:-]+$")
    title: str = Field(default="", max_length=300)
    text: str = Field(max_length=MAX_DOC_CHARS)


class ImageIn(_Model):
    label: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_.:-]+$")
    media_type: Literal["image/png", "image/jpeg"] = Field(alias="mediaType")
    data_b64: str = Field(alias="dataB64", max_length=10_000_000)


class CompletionRequest(_Model):
    skill: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9\-]*$")
    tier: Tier = "standard"
    business_domain: str | None = Field(default=None, alias="businessDomain", max_length=16)
    rfp_id: uuid.UUID | None = Field(default=None, alias="rfpId")
    user_id: uuid.UUID | None = Field(default=None, alias="userId")
    system: str = Field(default="", max_length=50_000)
    instruction: str = Field(min_length=1, max_length=50_000)
    documents: list[DocumentIn] = Field(default_factory=list, max_length=200)
    images: list[ImageIn] = Field(default_factory=list, max_length=20)
    json_schema: dict[str, Any] | None = Field(default=None, alias="jsonSchema")
    max_tokens: int = Field(default=16000, ge=256, le=64000, alias="maxTokens")
    restore_pii: bool = Field(default=False, alias="restorePii")


class Usage(_Model):
    input_tokens: int = Field(alias="inputTokens")
    output_tokens: int = Field(alias="outputTokens")
    cache_read_tokens: int = Field(default=0, alias="cacheReadTokens")
    cache_write_tokens: int = Field(default=0, alias="cacheWriteTokens")
    cost_usd: float = Field(alias="costUsd")


class EmbedRequest(_Model):
    """Texts to embed (library chunks or a search query). Masked like completions before leaving the gateway."""

    texts: list[str] = Field(min_length=1, max_length=64)
    purpose: Literal["document", "query"] = "document"
    business_domain: str | None = Field(default=None, alias="businessDomain", max_length=16)


class EmbedResponse(_Model):
    request_id: str = Field(alias="requestId")
    provider: str
    model: str
    dimensions: int
    vectors: list[list[float]]
    input_chars: int = Field(alias="inputChars")
    latency_ms: int = Field(alias="latencyMs")


class CompletionResponse(_Model):
    request_id: str = Field(alias="requestId")
    provider: str
    model: str
    tier: str = "standard"
    stop_reason: str = Field(alias="stopReason")
    text: str
    data: dict[str, Any] | None = None
    usage: Usage
    redactions: int
    injection_flags: list[str] = Field(alias="injectionFlags")
    latency_ms: int = Field(alias="latencyMs")
