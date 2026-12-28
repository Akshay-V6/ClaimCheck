"""Sentence splitting and tokenising. Every span keeps its character offsets."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

import snowballstemmer

_stemmer = snowballstemmer.stemmer("english")

STOPWORDS = frozenset(
    """a an the this that these those there here it its he she they them his her their we us our you
    your i me my who whom whose which what when where why how is are was were be been being am do does
    did done has have had having will would shall should can could may might must of in on at by for
    with from to into onto as and or but if then than so such also both either each any all some more
    most other others own same too very just only about over under again further once while during
    through between because until against up down out off s t d ll m o re ve y including include
    includes included according""".split()
)

NEGATIONS = frozenset(
    """no not never none nobody nothing neither nor cannot without n't false unable fail failed fails
    lack lacks lacked denied denies deny refused refuse""".split()
)

_ABBREVIATIONS = frozenset(
    """mr mrs ms dr prof sr jr st vs etc inc ltd co corp no fig eq approx dept est gen gov sen rep
    e.g i.e u.s u.k a.m p.m jan feb mar apr jun jul aug sep sept oct nov dec""".split()
)

_TOKEN = re.compile(r"[A-Za-z]+?(?=n't\b)|n't\b|[A-Za-z]+(?:[-'’](?!t\b)[A-Za-z]+)*|\d[\d,]*(?:\.\d+)?")
_BOUNDARY = re.compile(r"[.!?]+[\"'”’)\]]*(?=\s)|\n+")
_BULLET = re.compile(r"^(?:[-*•–]|\d{1,2}[.)]|#{1,6})\s+")


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    text: str


@dataclass(frozen=True)
class Token:
    text: str
    stem: str
    start: int
    end: int

    @property
    def is_number(self) -> bool:
        return self.text[0].isdigit()

    @property
    def is_content(self) -> bool:
        return self.text.lower() not in STOPWORDS and len(self.stem) > 1


@lru_cache(maxsize=200_000)
def stem(word: str) -> str:
    word = word.lower().replace("’", "'")
    if word.endswith("'s"):
        word = word[:-2]
    return _stemmer.stemWord(word)


def tokenize(text: str) -> list[Token]:
    tokens = []
    for match in _TOKEN.finditer(re.sub(r"(?i)n’t\b", "n't", text)):
        raw = match.group()
        # "non-profit" and "nonprofit" style compounds are compared part by part.
        if "-" in raw:
            offset = match.start()
            for part in raw.split("-"):
                tokens.append(Token(part, stem(part), offset, offset + len(part)))
                offset += len(part) + 1
        else:
            tokens.append(Token(raw, stem(raw), match.start(), match.end()))
    return tokens


def split_sentences(text: str) -> list[Span]:
    """Split text into sentences, bullets and headings without losing offsets."""
    spans: list[Span] = []
    start = 0

    def push(end: int) -> None:
        chunk = text[start:end]
        left = start + len(chunk) - len(chunk.lstrip())
        stripped = chunk.strip()
        bullet = _BULLET.match(stripped)
        if bullet:
            left += bullet.end()
            stripped = stripped[bullet.end() :]
        if any(c.isalnum() for c in stripped):
            spans.append(Span(left, left + len(stripped), stripped))

    for match in _BOUNDARY.finditer(text):
        if match.group()[0] == ".":
            before = re.search(r"([A-Za-z.]+|\d+)$", text[start : match.start()])
            word = before.group().lower() if before else ""
            is_initial = len(word) == 1 and word.isalpha() and text[match.start() - 1].isupper()
            is_list_number = word.isdigit() and text[start : match.start()].strip() == word
            if word in _ABBREVIATIONS or is_initial or is_list_number:
                following = text[match.end() :].lstrip(" ")[:1]
                # "at 5 p.m. The" ends a sentence; "Dr. Rao" does not.
                if not (word in {"a.m", "p.m", "etc", "inc", "ltd"} and following.isupper()):
                    continue
        push(match.end())
        start = match.end()
    push(len(text))
    return spans
