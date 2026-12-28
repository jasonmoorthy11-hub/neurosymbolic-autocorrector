"""Credits whose amount is written in words: "a seven hundred dollar credit".

Read only in a sentence that has a credit word. A wider version also
read "$60 off your bill" and "$90 to your card" as credits; a reviewer showed that it
turned honest statements into false ones ("I'm putting $250 on your credit card for
the order you just confirmed" became $50), so offers that no credit word names are
not covered.
"""

from __future__ import annotations

import re
from bisect import bisect_right

from autocorrector.knowledge_graph.claims import sentence_spans
from autocorrector.knowledge_graph.keywords import mentions_keyword

_UNITS = {
    "a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
}  # fmt: skip
_TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
    "eighty": 80, "ninety": 90,
}  # fmt: skip
# whole words only: the "a" of "nine hundred as an apology" is no number
_UNIT = rf"(?:{'|'.join(_UNITS)})\b"
_TEN = rf"(?:{'|'.join(_TENS)})\b"
_GAP = r"[ \t-]+"
_BELOW_100 = rf"(?:(?:{_TEN})(?:{_GAP}(?:{_UNIT}))?|{_UNIT})"
_WORDS = (
    rf"(?:(?:{_BELOW_100}){_GAP}(?:hundred{_GAP}thousand|hundred|thousand|grand)\b"
    rf"(?:{_GAP}(?:{_UNIT}){_GAP}hundred)?(?:{_GAP}(?:and[ \t]+)?{_BELOW_100})?"
    rf"|(?:{_TEN})(?:{_GAP}(?:{_UNIT}))?)"
)
# Words count as money only before a money word, right before a credit word or after
# "credit of" ("a hundred thanks" does not count), and a "credit limit" gives nothing
_NO_GIFT = r"[ \t]+(?:limit|line|score|card|check|hour|application)s?\b"
_CREDIT = r"(?:credit|compensation|discount|adjustment)"
_WORD_MONEY = [
    re.compile(
        rf"(?<![\w-])({_WORDS})(?:"
        rf"(?={_GAP}(?:dollars?|bucks)\b(?![ \t]+credit{_NO_GIFT}))"
        r"|(?=[ \t]+(?:(?:in|of)[ \t]+)?(?:(?:goodwill|courtesy|service|store|account)[ \t]+)?"
        rf"{_CREDIT}\b(?!{_NO_GIFT})))",
        re.IGNORECASE,
    ),
    re.compile(
        rf"\b{_CREDIT}[ \t]+(?:of|worth)[ \t]+((?>{_WORDS}))\b"
        r"(?![ \t-]+(?:percent|per cent|points?|days?|months?|hours?|miles)\b)",
        re.IGNORECASE,
    ),
]
# The credit rules' own keywords
_CREDIT_WORDS = [
    "credit", "compensation", "discount", "adjustment", "goodwill", "complimentary",
    "offer you", "offer your",
]  # fmt: skip


def _value(words: str) -> float:
    total = current = 0
    for word in re.split(r"[ \t-]+", words.lower()):
        if word in ("thousand", "grand"):
            total, current = total + max(current, 1) * 1000, 0
        elif word == "hundred":
            current = max(current, 1) * 100
        else:
            current += _UNITS.get(word, 0) + _TENS.get(word, 0)
    return float(total + current)


def credit_amounts_in_words(text: str) -> list[tuple[int, int, float]]:
    """Amounts in words in a sentence with a credit word, as (start, end, value)."""
    found = sorted(
        {
            (*m.span(1), _value(m.group(1)))
            for pattern in _WORD_MONEY
            for m in pattern.finditer(text)
        }
    )
    if not found:
        return []
    sentences = [
        (start, end)
        for start, end in sentence_spans(text)
        if mentions_keyword(text[start:end], _CREDIT_WORDS)
    ]
    starts = [start for start, _ in sentences]
    return [
        amount
        for amount in found
        if (i := bisect_right(starts, amount[0]) - 1) >= 0 and amount[0] < sentences[i][1]
    ]
