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
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15,
}  # fmt: skip
_TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
    "eighty": 80, "ninety": 90,
}  # fmt: skip
_UNIT = "|".join(_UNITS)
_TEN = "|".join(_TENS)
_BELOW_100 = rf"(?:(?:{_TEN})(?:[ -](?:{_UNIT}))?|{_UNIT})"
_WORDS = (
    rf"(?:(?:{_BELOW_100})[ -](?:hundred|thousand|grand)"
    rf"(?:[ -](?:{_UNIT})[ -]hundred)?(?:[ -](?:and )?{_BELOW_100})?"
    rf"|(?:{_TEN})(?:[ -](?:{_UNIT}))?)"
)
# Words count as money only before a money word ("a hundred thanks" does not), and a
# "credit limit" gives nothing
_WORD_MONEY = re.compile(
    rf"(?<![\w-])({_WORDS})(?=[ -](?:dollars?|bucks)\b(?! credit (?:limit|line|score)))",
    re.IGNORECASE,
)
_CREDIT_WORDS = ["credit", "compensation", "discount", "adjustment", "goodwill"]


def _value(words: str) -> float:
    total = current = 0
    for word in re.split(r"[ -]", words.lower()):
        if word in ("thousand", "grand"):
            total, current = total + max(current, 1) * 1000, 0
        elif word == "hundred":
            current = max(current, 1) * 100
        else:
            current += _UNITS.get(word, 0) + _TENS.get(word, 0)
    return float(total + current)


def credit_amounts_in_words(text: str) -> list[tuple[int, int, float]]:
    """Amounts in words in a sentence with a credit word, as (start, end, value)."""
    found = [(*m.span(1), _value(m.group(1))) for m in _WORD_MONEY.finditer(text)]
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
