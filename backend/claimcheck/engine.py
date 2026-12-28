"""Check a whole report: split it, find evidence, compare, and score."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from .checks import compare
from .evidence import EvidenceIndex, Hit, SourceBlock
from .scorer import Sensitivity, load_model
from .text import split_sentences, tokenize


def _is_claim(text: str) -> bool:
    """Headings and fragments such as "Outlook" make no claim that a source could settle."""
    tokens = tokenize(text)
    content = [t for t in tokens if t.is_content]
    return len(content) >= 3 or any(t.is_number for t in tokens) and len(content) >= 2


def _evidence(hit: Hit, stems: set[str]) -> dict[str, Any]:
    passage = hit.passage
    return {
        "source": passage.source,
        "locator": passage.locator,
        "text": passage.text,
        "coverage": round(hit.coverage, 3),
        "matches": [[t.start, t.end] for t in passage.tokens if t.is_content and t.stem in stems],
    }


def check_report(report: str, sources: list[SourceBlock], sensitivity: Sensitivity = "balanced") -> list[dict]:
    index = EvidenceIndex.build(sources)
    model = load_model()
    spans = split_sentences(report)
    results = []
    for i, span in enumerate(spans):
        result: dict[str, Any] = {
            "id": i,
            "start": span.start,
            "end": span.end,
            "text": span.text,
            "verdict": "not_a_claim",
            "risk": 0.0,
            "findings": [],
            "evidence": [],
            "opinion": None,
            "review": None,
        }
        heading = report[: span.start].rpartition("\n")[2].startswith("#")
        if not heading and _is_claim(span.text):
            comparison = compare(span.text, index, position=i / max(1, len(spans) - 1))
            verdict, risk = model.verdict(comparison, sensitivity)
            stems = {t.stem for t in tokenize(span.text) if t.is_content}
            result.update(
                verdict=verdict,
                risk=round(risk, 3),
                findings=[asdict(f) for f in comparison.findings],
                evidence=[_evidence(h, stems) for h in comparison.hits[:3] if h.coverage >= 0.12],
            )
        results.append(result)
    return results
