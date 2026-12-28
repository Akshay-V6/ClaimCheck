"""Compare one claim with its evidence.

Every check returns plain facts: which number disagrees, which name is missing. The scorer
turns those facts into a verdict, and the interface shows them to the reader as reasons.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .evidence import EvidenceIndex, Hit
from .polarity import check_direction, check_negation
from .quantities import Quantity, agrees, find_quantities, percent_change
from .text import NEGATIONS, STOPWORDS, Token, stem, tokenize

_OPPOSITES = """increase/decrease rise/fall grow/shrink gain/lose more/less higher/lower up/down
first/last win/lose won/lost approve/reject accept/refuse open/close profit/loss
best/worst early/late positive/negative allow/ban legal/illegal alive/dead
male/female north/south east/west above/below buy/sell import/export guilty/innocent
success/failure strong/weak improve/worsen major/minor maximum/minimum safe/dangerous
expand/contract hot/cold high/low increased/fell rose/fell rose/dropped grew/shrank grew/fell
increase/reduce increase/decline improve/decline son/daughter husband/wife mother/father
brother/sister man/woman""".split()
OPPOSITES: dict[str, set[str]] = {}
for _pair in _OPPOSITES:
    _a, _b = (stem(w) for w in _pair.split("/"))
    OPPOSITES.setdefault(_a, set()).add(_b)
    OPPOSITES.setdefault(_b, set()).add(_a)

_ABOUT_SOURCE = re.compile(
    r"(?i)\b(?:passages?|provided (?:text|information|context|data)|the (?:text|article|document)"
    r"|given (?:text|information|context)|not (?:mention|specif|provid|clear)\w*|no information"
    r"|unable to (?:answer|determine))"
)
_APPROXIMATE = re.compile(
    r"(?i)(?:\b(?:about|around|approximately|roughly|nearly|almost|some|over|under"
    r"|(?:more|less|fewer) than|at least|up to)|~)\s*$"
)
_LEAD_IN = re.compile(r"(?i)^(?:overall|in (?:summary|conclusion|addition)|additionally|however|please)\b")
_HEDGE = re.compile(r"(?i)\b(?:may|might|could|likely|possibly|perhaps|suggest\w*|appears?|seems?)\b")


@dataclass
class Finding:
    # number_conflict, number_missing, name_missing, opposite, negation, direction, derived, words_missing
    kind: str
    message: str
    start: int | None = None  # offsets into the claim text
    end: int | None = None


@dataclass
class Comparison:
    hits: list[Hit]
    findings: list[Finding] = field(default_factory=list)
    features: dict[str, float] = field(default_factory=dict)


def _nearby(tokens: list[Token], start: int, end: int, width: int = 6) -> set[str]:
    before = [t.stem for t in tokens if t.end <= start and t.is_content][-width:]
    after = [t.stem for t in tokens if t.start >= end and t.is_content][:width]
    return {s for s in before + after if not s[0].isdigit()}


def _similarity(a: str, b: str) -> float:
    """Character trigram overlap, which catches spelling variants and shared roots."""
    ga = {f" {a} "[i : i + 3] for i in range(len(a))}
    gb = {f" {b} "[i : i + 3] for i in range(len(b))}
    return 2 * len(ga & gb) / (len(ga) + len(gb)) if ga and gb else 0.0


def _names(claim: str, tokens: list[Token]) -> list[list[Token]]:
    """Runs of capitalised words. A sentence-initial word counts only if a name follows it."""
    runs: list[list[Token]] = []
    for i, t in enumerate(tokens):
        if not t.text[0].isupper() or t.text.lower() in STOPWORDS:
            continue
        if runs and runs[-1][-1] is tokens[i - 1] and claim[tokens[i - 1].end : t.start].isspace():
            runs[-1].append(t)
        else:
            runs.append([t])
    return [r for r in runs if not (len(r) == 1 and r[0] is tokens[0])]


def _check_quantities(
    claim: str, tokens: list[Token], index: EvidenceIndex, hits: list[Hit]
) -> tuple[list[Finding], dict[str, float]]:
    findings: list[Finding] = []
    counts = dict.fromkeys(
        ("num_total", "num_small", "num_unmatched", "num_offsite", "num_conflict", "num_derived"), 0.0
    )
    near = [q for h in hits[:3] for q in h.passage.quantities]
    stated = find_quantities(claim)
    # A source number the report already uses elsewhere cannot be the one it got wrong.
    used = {s for s in near for q in stated if agrees(q, s)}
    for q in stated:
        counts["num_total"] += 1
        approximate = bool(_APPROXIMATE.search(claim[: q.start]))
        if any(agrees(q, s, approximate) for s in near):
            continue
        if any(agrees(q, s, approximate) for s in index.quantities):
            counts["num_offsite"] += 1
            continue
        pair = percent_change(q, near)
        if pair:
            counts["num_derived"] += 1
            findings.append(
                Finding(
                    "derived",
                    f"{q.text} is not stated, but it matches the change from {pair[0].text} to {pair[1].text}.",
                    q.start,
                    q.end,
                )
            )
            continue
        rival = _rival(q, tokens, hits, used)
        if not rival and q.text.isalpha() and q.value <= 12:
            # "The two women" is usually a count of people already named, so note it quietly.
            counts["num_small"] += 1
            continue
        counts["num_unmatched"] += 1
        if rival:
            counts["num_conflict"] += 1
            findings.append(
                Finding(
                    "number_conflict",
                    f"The report says {q.text}; the source says {rival.text}.",
                    q.start,
                    q.end,
                )
            )
        else:
            findings.append(Finding("number_missing", f"{q.text} does not appear in any source.", q.start, q.end))
    return findings, counts


def _rival(q: Quantity, tokens: list[Token], hits: list[Hit], used: set[Quantity]) -> Quantity | None:
    """The source number that fills the same slot in a similar sentence."""
    context = _nearby(tokens, q.start, q.end)
    best, best_overlap = None, 1
    for hit in hits[:3]:
        if hit.coverage < 0.3:
            continue
        for s in hit.passage.quantities:
            if s in used or (q.kind != s.kind and {q.kind, s.kind} != {"money", "number"}):
                continue
            overlap = len(context & _nearby(hit.passage.tokens, s.start, s.end))
            overlap += 0.5 * (q.kind == s.kind and q.kind != "number")
            if overlap > best_overlap:
                best, best_overlap = s, overlap
    return best


def compare(claim: str, index: EvidenceIndex, position: float = 0.0) -> Comparison:
    tokens = tokenize(claim)
    content = [t for t in tokens if t.is_content]
    stems = {t.stem for t in content}
    hits = index.search(stems)
    result = Comparison(hits)
    best = hits[0].passage if hits else None
    window = index.neighbours(best) if best else []
    window_stems = set().union(*(p.stems for p in window)) if window else set()
    top_stems = set().union(*(h.passage.stems for h in hits[:3])) if hits else set()

    weights = {s: index.weight(s) for s in sorted(stems)}
    total = sum(weights.values()) or 1.0

    def covered(pool: set[str]) -> float:
        return sum(w for s, w in weights.items() if s in pool) / total

    findings, f = _check_quantities(claim, tokens, index, hits)

    words = [t for t in content if not t.is_number]
    missing = [t for t in words if t.stem not in index.vocabulary and t.text.lower() not in index.raw_words]
    likeness = [max((_similarity(t.stem, v) for v in index.vocabulary), default=0.0) for t in missing]
    novel = [t for t, s in zip(missing, likeness, strict=True) if s < 0.6]

    names = _names(claim, tokens)
    lost_names = []
    for run in names:
        gone = [t for t in run if t in novel]
        if gone:
            lost_names.append(run)
            text = claim[run[0].start : run[-1].end]
            findings.append(
                Finding("name_missing", f"“{text}” does not appear in any source.", run[0].start, run[-1].end)
            )

    opposite = 0
    if best and hits[0].coverage > 0.7:
        for t in content:
            clash = OPPOSITES.get(t.stem, set()) & best.stems
            nearby = _nearby(tokens, t.start, t.end, 4)
            if clash and t.stem not in window_stems and not clash & stems and nearby & best.stems:
                word = next(b.text for b in best.tokens if b.stem in clash)
                opposite += 1
                findings.append(
                    Finding("opposite", f"The report says “{t.text}”; the source says “{word}”.", t.start, t.end)
                )

    negated = [t for t in tokens if t.text.lower() in NEGATIONS]
    negation_gap = bool(best) and bool(negated) != best.negated
    close = window + [h.passage for h in hits[1:3] if h.coverage >= 0.3]
    reversals = check_direction(claim, tokens, close) + check_negation(tokens, stems, covered(window_stems), close)
    findings += [Finding(r.kind, r.message, r.start, r.end) for r in reversals]

    in_names = {id(t) for run in lost_names for t in run}
    explained = {f.start for f in findings}
    loose = [t for t in novel if id(t) not in in_names and t.start not in explained]
    if loose:
        listed = ", ".join(dict.fromkeys(t.text.lower() for t in loose[:6]))
        findings.append(Finding("words_missing", f"Not found in the sources: {listed}."))

    ordered = [t.stem for t in tokens if t.text.lower() not in STOPWORDS]
    pairs = list(zip(ordered, ordered[1:], strict=False))
    n = max(1, len(content))
    f.update(
        length=min(len(content), 40),
        cover_best=hits[0].coverage if hits else 0.0,
        cover_window=covered(window_stems),
        cover_top=covered(top_stems),
        cover_all=covered(index.vocabulary),
        spread=len({h.passage.block for h in hits[:3]}),
        margin=(hits[0].coverage - hits[1].coverage) if len(hits) > 1 else 0.0,
        bigrams=sum(map(index.has_bigram, pairs)) / max(1, len(pairs)),
        run=index.longest_run(ordered) / max(1, len(ordered)),
        missing=len(missing),
        missing_share=len(missing) / n,
        novel=len(novel),
        novel_share=len(novel) / n,
        likeness=min(likeness, default=1.0),
        names=len(names),
        names_missing=len(lost_names),
        opposite=opposite,
        reversed=len(reversals),
        negated=float(bool(negated)),
        negation_gap=float(negation_gap),
        source_negated=float(bool(best) and best.negated),
        about_source=float(bool(_ABOUT_SOURCE.search(claim))),
        lead_in=float(bool(_LEAD_IN.search(claim))),
        hedged=float(bool(_HEDGE.search(claim))),
        unrecorded=float(any("not recorded" in p.text and p.stems & stems for p in window)),
        position=position,
        source_size=min(len(index.passages), 400),
    )
    result.findings, result.features = findings, f
    return result
