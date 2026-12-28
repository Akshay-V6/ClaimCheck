"""Find quantities in text and decide whether two of them agree."""

from __future__ import annotations

import re
from dataclasses import dataclass

_WORDS = {
    "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30,
    "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}  # fmt: skip
_FRACTIONS = {"½": 0.5, "¼": 0.25, "¾": 0.75}
# Phrases whose numbers are not claims: a rating's maximum, or an idiom.
_IDIOM = re.compile(r"(?i)\b(?:seven|7) days (?:a|per) week|\b24/7|\b24 hours a day")
_OUT_OF = re.compile(r"(?i)(?:\bout of (?:a possible )?|\d\s?/\s?)$")
# "one" is left out: it is a pronoun far more often than a quantity.
_UNITS = {"one": 1, **{k: v for k, v in _WORDS.items() if v < 10}}
_SCALES = {
    "hundred": 1e2, "thousand": 1e3, "k": 1e3, "lakh": 1e5, "lakhs": 1e5, "million": 1e6,
    "mn": 1e6, "m": 1e6, "crore": 1e7, "crores": 1e7, "billion": 1e9, "bn": 1e9, "b": 1e9,
    "trillion": 1e12,
}  # fmt: skip

_number_words = "|".join(sorted(_WORDS, key=len, reverse=True))
_QUANTITY = re.compile(
    rf"""(?ix)
    (?P<clock>\b\d{{1,2}}:\d{{1,2}}(?!\d)(?:\s*(?P<half>[ap]\.?m\b\.?))?)
    |(?P<hour>\b\d{{1,2}})\s*(?P<hour_half>[ap]\.?m\b\.?)
    |(?P<currency>[$€£₹]\s?|\b(?:usd|inr|eur|gbp|rs\.?)\s?)?
     (?P<digits>(?<![\w.])(?<![a-z]-)\d+(?:,\d{{2,3}})*(?:\.\d+)?(?![\d]))
     (?:\s?(?P<fraction>[½¼¾]|(?<=\d)\s\d/\d\b))?
     (?:(?:st|nd|rd|th)\b)?
     (?:[\s-]?(?P<scale>hundred|thousand|lakhs?|million|crores?|billion|trillion|mn|bn|[kmb])\b)?
     \s?(?P<percent>%|percent\b|per\ cent\b|percentage\ points?\b)?
    |\b(?P<word>(?:{_number_words})(?:[-\s](?:{"|".join(_UNITS)}))?)\b
     (?:[\s-](?P<word_scale>hundred|thousand|lakhs?|million|crores?|billion|trillion)\b)?
     \s?(?P<word_percent>percent\b|per\ cent\b)?
    """
)


@dataclass(frozen=True)
class Quantity:
    value: float
    kind: str  # percent | money | year | time | number
    step: float  # smallest unit the writer expressed, so 1.2 million has a step of 100,000
    start: int
    end: int
    text: str


def _clock(hours: int, minutes: int, half: str | None) -> float:
    if half:
        hours = hours % 12 + (12 if half.lower().startswith("p") else 0)
    return hours * 60 + minutes


def find_quantities(text: str) -> list[Quantity]:
    found = []
    idioms = [m.span() for m in _IDIOM.finditer(text)]
    for m in _QUANTITY.finditer(text):
        raw = m.group()
        start = m.start() + len(raw) - len(raw.lstrip())
        end = m.start() + len(raw.rstrip())
        if any(a <= start < b for a, b in idioms) or _OUT_OF.search(text[:start]):
            continue
        step = 1.0
        if m["clock"]:
            hours, minutes = re.match(r"(\d+):(\d+)", raw).groups()
            value, kind = _clock(int(hours), int(minutes), m["half"]), "time"
        elif m["hour"]:
            value, kind = _clock(int(m["hour"]), 0, m["hour_half"]), "time"
        elif m["digits"]:
            digits = m["digits"].replace(",", "")
            scale = _SCALES.get((m["scale"] or "").lower(), 1.0)
            decimals = len(digits.split(".")[1]) if "." in digits else 0
            part = (m["fraction"] or "").strip()
            extra = _FRACTIONS.get(part, 0.0)
            if "/" in part and part[-1] != "0":
                extra = int(part[0]) / int(part[-1])
            value, step = (float(digits) + extra) * scale, scale * 10**-decimals
            is_year = len(m["digits"]) == 4 and scale == 1 and not decimals and not extra
            if m["percent"]:
                kind = "percent"
            elif m["currency"]:
                kind = "money"
            elif is_year and 1000 <= value <= 2100:
                kind = "year"
            else:
                kind = "number"
        else:
            parts = re.split(r"[-\s]", m["word"].lower())
            value = float(sum(_WORDS.get(p, _UNITS.get(p, 0)) for p in parts))
            step = _SCALES.get((m["word_scale"] or "").lower(), 1.0)
            value *= step
            kind = "percent" if m["word_percent"] else "number"
        found.append(Quantity(value, kind, step, start, end, text[start:end]))
    return found


def comparable(a: Quantity, b: Quantity) -> bool:
    if a.kind == b.kind:
        return True
    return {a.kind, b.kind} in ({"money", "number"}, {"year", "number"}, {"percent", "number"})


def agrees(claim: Quantity, source: Quantity, approximate: bool = False) -> bool:
    """True when the claim is the source value, possibly rounded.

    Rounding is allowed in one direction only. "1.2 million" agrees with 1,234,567, but a
    report that says 1,234,567 when the source says 1.2 million has invented precision.
    """
    if not comparable(claim, source):
        return False
    if claim.kind == "time" or source.kind == "time":
        return claim.kind == source.kind and claim.value == source.value
    gap = abs(claim.value - source.value)
    if gap < 1e-9 * max(1.0, abs(source.value)):
        return True
    if claim.step > source.step and gap <= claim.step / 2 * (1 + 1e-9):
        return True
    return approximate and claim.kind != "year" and gap <= 0.05 * abs(source.value)


def percent_change(claim: Quantity, pool: list[Quantity]) -> tuple[Quantity, Quantity] | None:
    """Find two source values whose change equals the claimed percentage, if any."""
    if claim.kind != "percent":
        return None
    values = [q for q in pool if q.kind in ("money", "number") and q.value > 0][:12]
    for i, old in enumerate(values):
        for new in values[i + 1 :]:
            if old.kind != new.kind:
                continue
            for a, b in ((old, new), (new, old)):
                change = abs(b.value - a.value) / a.value * 100
                if change > 0 and abs(change - claim.value) <= claim.step / 2:
                    return a, b
    return None
