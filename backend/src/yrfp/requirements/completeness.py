"""Completeness check after extraction (deterministic, no AI; Emplay "N sentences with shall/must may be missing").

Every sentence in the extracted files that states an obligation (shall / must / required / mandatory / is to be)
is compared with the extracted and manual requirement texts. A sentence that no requirement covers becomes an
open finding the user can add as a section or dismiss. Dismissed or added findings are remembered by fingerprint
and not raised again on the next extraction.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from yrfp.models import DocumentPage, ExtractionFinding, Rfp, RfpFile, Section

OBLIGATION = re.compile(r"\b(shall|must|required|mandatory|is to be|are to be)\b", re.IGNORECASE)
_SPLIT = re.compile(r"(?<=[.;!?])\s+|\n+")
MAX_FINDINGS = 500
COVERAGE = 0.8  # share of a sentence's words found in one requirement for it to count as covered


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def fingerprint(sentence: str) -> str:
    return hashlib.sha256(" ".join(_words(sentence)).encode()).hexdigest()


def obligation_sentences(text: str) -> list[str]:
    out = []
    for raw in _SPLIT.split(text or ""):
        s = re.sub(r"\s+", " ", raw).strip()
        if 20 <= len(s) <= 600 and OBLIGATION.search(s):
            out.append(s)
    return out


class Coverage:
    """Index of requirement texts, answering "is this sentence already covered by a requirement?"."""

    def __init__(self, texts: list[str]) -> None:
        self.sets = [set(_words(t)) for t in texts if t]
        self.joined = " | ".join(" ".join(_words(t)) for t in texts if t)
        self.index: dict[str, set[int]] = defaultdict(set)
        for i, words in enumerate(self.sets):
            for w in words:
                if len(w) > 3:
                    self.index[w].add(i)

    def covers(self, sentence: str) -> bool:
        words = _words(sentence)
        if not words:
            return True
        if " ".join(words) in self.joined:
            return True
        distinct = set(words)
        long_words = sorted((w for w in distinct if len(w) > 3), key=lambda w: len(self.index.get(w, ())))
        candidates: set[int] = set()
        for w in long_words[:3]:
            candidates |= self.index.get(w, set())
        need = COVERAGE * len(distinct)
        return any(len(distinct & self.sets[i]) >= need for i in candidates)


def check(db: Session, rfp: Rfp, files: list[RfpFile]) -> int:
    """Recompute open findings for an RFP. Returns the number of open findings."""
    texts = [
        f"{name} {text}"
        for name, text in db.execute(
            select(Section.name, Section.requirement_text).where(Section.rfp_id == rfp.id, Section.deleted_at.is_(None))
        ).all()
    ]
    coverage = Coverage(texts)
    resolved = set(
        db.execute(
            select(ExtractionFinding.fingerprint).where(
                ExtractionFinding.rfp_id == rfp.id, ExtractionFinding.status != "open"
            )
        ).scalars()
    )
    db.execute(delete(ExtractionFinding).where(ExtractionFinding.rfp_id == rfp.id, ExtractionFinding.status == "open"))
    seen: set[str] = set()
    count = 0
    for f in files:
        pages = db.execute(
            select(DocumentPage.page_no, DocumentPage.text)
            .where(DocumentPage.file_id == f.id)
            .order_by(DocumentPage.page_no)
        ).all()
        for page_no, text in pages:
            for sentence in obligation_sentences(text):
                fp = fingerprint(sentence)
                if fp in seen or fp in resolved or coverage.covers(sentence):
                    continue
                seen.add(fp)
                db.add(ExtractionFinding(rfp_id=rfp.id, file_id=f.id, page_no=page_no, text=sentence, fingerprint=fp))
                count += 1
                if count >= MAX_FINDINGS:
                    db.flush()
                    return count
    db.flush()
    return count
