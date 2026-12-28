"""Index source passages and find the ones that bear on a claim."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import cached_property

from .quantities import Quantity, find_quantities
from .text import NEGATIONS, STOPWORDS, Token, split_sentences, tokenize


@dataclass
class Passage:
    """One sentence of a source, with enough detail to highlight it in place."""

    source: str
    locator: str  # "page 3", "row 12" or "" when the format has no natural position
    text: str
    block: int  # passages from the same paragraph or page share a block
    index: int = 0  # position among all passages

    @cached_property
    def tokens(self) -> list[Token]:
        return tokenize(self.text)

    @cached_property
    def stems(self) -> set[str]:
        return {t.stem for t in self.tokens if t.is_content}

    @cached_property
    def quantities(self) -> list[Quantity]:
        return find_quantities(self.text)

    @cached_property
    def negated(self) -> bool:
        return any(t.text.lower() in NEGATIONS for t in self.tokens)


@dataclass
class SourceBlock:
    source: str
    text: str
    locator: str = ""


@dataclass
class Hit:
    passage: Passage
    coverage: float  # share of the claim's information found in this passage
    score: float


@dataclass
class EvidenceIndex:
    passages: list[Passage]
    vocabulary: set[str] = field(default_factory=set)
    raw_words: set[str] = field(default_factory=set)

    @classmethod
    def build(cls, blocks: list[SourceBlock]) -> EvidenceIndex:
        passages = [
            Passage(b.source, b.locator, span.text, i) for i, b in enumerate(blocks) for span in split_sentences(b.text)
        ]
        for i, passage in enumerate(passages):
            passage.index = i
        return cls(passages)

    def __post_init__(self) -> None:
        self._postings: dict[str, list[int]] = defaultdict(list)
        self._bigrams: set[tuple[str, str]] = set()
        sequence: list[str] = []
        for i, passage in enumerate(self.passages):
            for s in passage.stems:
                self._postings[s].append(i)
            stems = [t.stem for t in passage.tokens if t.text.lower() not in STOPWORDS]
            self._bigrams.update(zip(stems, stems[1:], strict=False))
            sequence += [*stems, ""]
            self.raw_words.update(t.text.lower() for t in passage.tokens)
        self.vocabulary = set(self._postings)
        self._sequence = " " + " ".join(sequence) + " "
        self.quantities = [q for p in self.passages for q in p.quantities]
        self.stem_counts = Counter({s: len(p) for s, p in self._postings.items()})

    def weight(self, stem: str) -> float:
        """Rare words identify a passage; common ones barely narrow it down."""
        seen = len(self._postings.get(stem, ()))
        return math.log(1 + (len(self.passages) + 1) / (seen + 0.5))

    def has_bigram(self, pair: tuple[str, str]) -> bool:
        return pair in self._bigrams

    def longest_run(self, stems: list[str]) -> int:
        """Length of the longest stretch of the claim that appears word for word."""
        best = 0
        for i in range(len(stems)):
            while i + best < len(stems) and f" {' '.join(stems[i : i + best + 1])} " in self._sequence:
                best += 1
        return best

    def search(self, stems: set[str], limit: int = 5) -> list[Hit]:
        # Sorted, because set order changes between runs and would reorder tied passages.
        weights = {s: self.weight(s) for s in sorted(stems)}
        total = sum(weights.values()) or 1.0
        matched: dict[int, float] = defaultdict(float)
        for s, w in weights.items():
            for i in self._postings.get(s, ()):
                matched[i] += w
        hits = []
        for i, gained in matched.items():
            length = len(self.passages[i].stems)
            hits.append(Hit(self.passages[i], gained / total, gained / total / (1 + 0.01 * length)))
        hits.sort(key=lambda h: (-round(h.score, 9), h.passage.index))
        return hits[:limit]

    def neighbours(self, passage: Passage) -> list[Passage]:
        """The passage with the sentences either side of it, within the same block."""
        i = passage.index
        return [p for p in self.passages[max(0, i - 1) : i + 2] if p.block == passage.block]
