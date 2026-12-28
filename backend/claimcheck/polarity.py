"""Catch claims that reverse a source: "rose" for a fall, "approved" for "did not approve"."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .evidence import Passage
from .quantities import agrees, find_quantities
from .text import NEGATIONS, Token, stem

_UP = {stem(w) for w in "rise rose risen increase grow grew grown gain climb jump surge improve up higher".split()}
_DOWN = {stem(w) for w in "fall fell fallen decrease decline drop shrink shrank reduce slip down lower".split()}
_PREVIOUS = re.compile(
    r"(?i)^[^.;\d]{0,40}\b(?:compared (?:with|to)|against|versus|vs\.?|up from|down from|from)\b[^.;\d₹$€£]{0,25}$"
)
_FIELD = re.compile(r"(?:^|; )([^:;]{2,60}): (yes|no)\b(?=;|$)", re.IGNORECASE)
_DIRECT = {"not", "n't", "never"}
_AUXILIARIES = {"did", "does", "do", "has", "have", "had"}
_BREAKS = {"only", "yet", "just", "all", "if", "necessarily", "always"}
MIN_COVERAGE = 0.85  # a reversal means little unless the source is otherwise saying the same thing


@dataclass(frozen=True)
class Reversal:
    kind: str  # direction | negation
    message: str
    start: int
    end: int


def negated_stems(tokens: list[Token]) -> dict[str, Token]:
    """Words directly negated by "not", "n't" or "never", mapped to the negation.

    Only stopwords may stand between the two, so "did not approve" counts and
    "not only the staff" or "not yet clear whether they approve" does not.
    """
    found = {}
    for i, t in enumerate(tokens):
        if t.text.lower() not in _DIRECT:
            continue
        for following in tokens[i + 1 : i + 3]:
            if following.text.lower() in _BREAKS:
                break
            if following.is_content:
                found[following.stem] = t
                break
    return found


def check_direction(claim: str, tokens: list[Token], passages: list[Passage]) -> list[Reversal]:
    """Compare "rose to X" with a source that gives X next to its earlier value."""
    found = []
    for q in find_quantities(claim):
        before = [t for t in tokens if t.end <= q.start][-4:]
        word = next((t for t in reversed(before) if t.stem in _UP | _DOWN), None)
        if not word or not re.search(r"(?i)\bto\b", claim[word.end : q.start]):
            continue
        claimed_up = word.stem in _UP
        subject = {t.stem for t in tokens if t.is_content and t.end <= word.start}
        for p in passages:
            for now, earlier in zip(p.quantities, p.quantities[1:], strict=False):
                if now.kind != earlier.kind or not agrees(q, now) or now.value == earlier.value:
                    continue
                if not _PREVIOUS.match(p.text[now.end : earlier.start]) or not subject & p.stems:
                    continue
                if (now.value > earlier.value) != claimed_up:
                    change = "a rise" if now.value > earlier.value else "a fall"
                    message = (
                        f"The report says “{word.text}”; the source shows {change} from {earlier.text} to {now.text}."
                    )
                    found.append(Reversal("direction", message, word.start, word.end))
                    break
    return found


def check_negation(tokens: list[Token], stems: set[str], coverage: float, passages: list[Passage]) -> list[Reversal]:
    ours = negated_stems(tokens)
    any_negative = any(t.text.lower() in NEGATIONS for t in tokens)
    affirmed: set[str] = set()
    for p in passages:
        theirs = negated_stems(p.tokens)
        affirmed |= {t.stem for t in p.tokens if t.is_content and t.stem not in theirs}
    for p in passages:
        for s, negation in negated_stems(p.tokens).items():
            word = next((t for t in tokens if t.stem == s), None)
            if not word or any_negative or s in affirmed or coverage < MIN_COVERAGE or len(stems) < 5:
                continue
            # Only "did not approve" against a plain "approved". Looser patterns misfired on RAGTruth.
            i, j = p.tokens.index(negation), tokens.index(word)
            plain = not word.text.endswith("ing") and (j == 0 or tokens[j - 1].text.lower() != "to")
            if i == 0 or p.tokens[i - 1].text.lower() not in _AUXILIARIES or not plain:
                continue
            target = next(t for t in p.tokens if t.stem == s and t.start > negation.start)
            first = max(0, p.tokens.index(negation) - 1)
            quoted = p.text[p.tokens[first].start : target.end]
            message = f"The report says “{word.text}”; the source says “{quoted}”."
            return [Reversal("negation", message, word.start, word.end)]
        for label, value in _FIELD.findall(p.text):
            words = {stem(w) for w in re.findall(r"[A-Za-z]+", label)}
            if not words <= stems or len(stems & p.stems) < 3:
                continue
            clash = bool(words & ours.keys()) if value.lower() == "yes" else not any_negative
            if clash:
                word = next(t for t in tokens if t.stem in words)
                return [Reversal("negation", f"The source records “{label}: {value}”.", word.start, word.end)]
    return []
