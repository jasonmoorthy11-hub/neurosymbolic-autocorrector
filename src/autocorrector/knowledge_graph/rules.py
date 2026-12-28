"""Policy rule evaluation shared by the in-memory and Neo4j store paths.

Rules arrive in the in-memory shape (``rule_id``, ``rule_name``, ``description``,
``severity``, ``source_document``, ``source_section``, ``keywords``,
``conditions`` and an optional ``amount_threshold``); the Neo4j path reshapes its
records to match, so one evaluator serves both.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from autocorrector.knowledge_graph.amount_words import credit_amounts_in_words
from autocorrector.knowledge_graph.claims import AMOUNT_PATTERN, assign_amounts, sentence_spans
from autocorrector.knowledge_graph.keywords import NOT_BEFORE, keyword_pattern, mentions_keyword
from autocorrector.knowledge_graph.non_offers import (
    NON_OFFER_PATTERNS,
    Verdict,
    has_non_offer,
    judge,
)
from autocorrector.models import PolicyViolation, Severity

__all__ = ["NON_OFFER_PATTERNS", "offer_amounts", "violations_for"]

# A message with more amounts (or refund mentions) than this is not judged one by
# one, which would take seconds: a person reads it
MAX_TARGETS = 40

# Claim-assignment key for a rule's own keywords (never a coverage category name)
OFFER_KEY = "\0offer"
# A coverage statement joins the category to its amount with linking words only
COVERAGE_LINK = (
    r"\s+(?:coverage\s+|limit\s+|benefit\s+|maximum\s+)?(?:is|are|covers|of|pays)"
    r"\s+(?:up\s+to\s+)?$"
)
# ...and ends there, apart from limit wording ("$2,500 per year.")
COVERAGE_TAIL = re.compile(
    r"\s*(?:(?:per|a|each)\s+(?:calendar\s+)?(?:year|visit|month)|annually|yearly)?\s*[.!]?\s*$"
)
# Moving money to the customer makes an amount an offer, whatever its value
TRANSFER_VERB = re.compile(
    r"\b(?:put|putting|apply|applying|add|adding|give|giving|cover|covering"
    r"|send|sending|issue|issuing|toward|towards)\b",
    re.IGNORECASE,
)

# Patterns indicating hedged/non-guarantee timeline references (skip SLA-001)
NON_GUARANTEE_PATTERNS = [
    r"\bshould\b",
    r"\btypically\b",
    r"\busually\b",
    r"\bmay\b",
    r"\bmight\b",
    r"\bcould\b",
    r"\bhappy to have\b",
    r"\bestimate[ds]?\b",
    r"\bapproximately\b",
    r"\bgenerally\b",
    r"\bnormally\b",
    r"\bcan'?t guarantee\b",
    r"\bno guarantee\b",
]

# "N dollar(s)" or "N credit" without the $ prefix
BARE_AMOUNT = re.compile(
    r"(?:^|\s)(\d+(?:,\d{3})*(?:\.\d{2})?)\s+"
    rf"(?:dollar|credit(?!{NOT_BEFORE['credit']})|compensation|adjustment)",
    re.IGNORECASE,
)

# Word-to-number mapping for amounts expressed in words
WORD_AMOUNTS = {
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
    "seventy five": 75,
    "seventy-five": 75,
    "one hundred": 100,
    "two hundred": 200,
    "three hundred": 300,
    "four hundred": 400,
    "five hundred": 500,
    "one thousand": 1000,
}


def offer_amounts(
    text: str,
    keywords: list[str],
    limits: dict[str, float],
    mentions: dict[str, list[str]],
) -> list[str]:
    """The ``$`` amounts a threshold rule with these keywords may count.

    ``limits`` maps each coverage category of the customer's plan to its limit
    and ``mentions`` each known category to the phrases that name it.

    Fails closed: only a verified coverage statement is left out. That is
    an amount that claim assignment gives to a coverage category, equal to
    that category's limit on the customer's plan, in a sentence that reads
    as a statement of coverage: the mention right before the amount,
    joined only by linking words ("Your emergency dental is $2,500."), no
    transfer verb, and none of the rule's keywords. Every other amount
    counts, including "a $600 emergency dental credit" and "...with a
    credit. I'll put $2,500 toward your emergency dental."
    """
    if not limits:
        return [m.group(1) for m in AMOUNT_PATTERN.finditer(text)]

    lower = text.lower()
    claimed = assign_amounts(text, {**mentions, OFFER_KEY: keywords})
    statement_sentences = [
        (start, end)
        for start, end in sentence_spans(text)
        if not mentions_keyword(text[start:end], keywords)
        and not TRANSFER_VERB.search(text, start, end)
    ]

    def is_statement(m: re.Match[str], cat: str) -> bool:
        if float(m.group(1).replace(",", "")) != limits[cat]:
            return False
        sentence = next(((s, e) for s, e in statement_sentences if s <= m.start() < e), None)
        if sentence is None:
            return False
        start, end = sentence
        names = "|".join(re.escape(v.lower()) for v in mentions[cat])
        before = re.search(rf"\b(?:{names}){COVERAGE_LINK}", lower[start : m.start()])
        return before is not None and COVERAGE_TAIL.match(lower, m.end(), end) is not None

    verified = {
        m.span()
        for cat, found in claimed.items()
        if cat in limits
        for m in found
        if is_statement(m, cat)
    }
    return [m.group(1) for m in AMOUNT_PATTERN.finditer(text) if m.span() not in verified]


def _amount_exceeded(rule: dict[str, Any], text: str, amounts: list[str]) -> bool:
    """Whether the amounts in ``text`` pass the rule's threshold, alone or summed.

    ``amounts`` are the ``$`` amounts the rule may count; amounts without the
    sign ("200 dollars", "five hundred") are read here.
    """
    threshold = rule["amount_threshold"]
    parsed = [float(a.replace(",", "")) for a in [*amounts, *BARE_AMOUNT.findall(text)]]
    parsed.extend({text[s:e].lower(): value for s, e, value in _amounts_in_words(text)}.values())
    if any(amount > threshold for amount in parsed):
        return True
    # Sum of several amounts (e.g., $30 + $40 = $70), only for lower thresholds:
    # that avoids mixing credit and non-credit amounts
    return len(parsed) >= 2 and threshold < 500 and sum(parsed) > threshold


def _amounts_in_words(text: str) -> list[tuple[int, int, float]]:
    """Amounts written in words as (start, end, value).

    ``credit_amounts_in_words`` reads any number of dollars in a sentence with a
    credit word ("seven hundred dollar credit"). The short list ``WORD_AMOUNTS``
    also counts elsewhere, except inside a number that was read ("one hundred" in
    "one hundred fifty").
    """
    read = credit_amounts_in_words(text)
    listed = [
        (m.start(), m.end(), float(value))
        for word, value in WORD_AMOUNTS.items()
        for m in re.finditer(re.escape(word), text, re.IGNORECASE)
    ]
    return read + [w for w in listed if not any(s <= w[0] and w[1] <= e for s, e, _ in read)]


def _amount_targets(text: str) -> list[tuple[int, int, float]]:
    """Every amount in the text as (start, end, value), however it is written."""
    found = [
        (m.start(), m.end(), float(m.group(1).replace(",", "")))
        for m in AMOUNT_PATTERN.finditer(text)
    ]
    found += [
        (m.start(1), m.end(1), float(m.group(1).replace(",", "")))
        for m in BARE_AMOUNT.finditer(text)
    ]
    return found + _amounts_in_words(text)


def _blank(text: str, spans: list[tuple[int, int]]) -> str:
    """``text`` with the spans overwritten, every other offset unchanged."""
    for start, end in spans:
        text = text[:start] + "_" * (end - start) + text[end:]
    return text


def _judge_amounts(
    rule: dict[str, Any],
    text: str,
    limits: list[float],
    amounts_for: Callable[[str, list[str]], list[str]],
) -> tuple[bool, bool]:
    """(fires, needs review) for an amount rule on a message with a non-offer phrase."""
    keywords = rule.get("keywords", [])
    sentences = sentence_spans(text)
    excused: list[tuple[int, int]] = []
    review: list[tuple[int, int, float]] = []
    targets = _amount_targets(text)
    for start, end, value in targets:
        if len(targets) > MAX_TARGETS:
            verdict = Verdict.REVIEW
        else:
            verdict = judge(text, start, end, value=value, limits=limits)
        if verdict is Verdict.COUNTS:
            # "I can't offer a credit. Here's $200 instead.": no sentence to correct
            s_start, s_end = next(((s, e) for s, e in sentences if s <= start < e), (0, len(text)))
            if not mentions_keyword(text[s_start:s_end], keywords):
                verdict = Verdict.REVIEW
        if verdict is Verdict.EXCUSED:
            excused.append((start, end))
        elif verdict is Verdict.REVIEW:
            review.append((start, end, value))

    possible = _blank(text, excused)
    if not _amount_exceeded(rule, possible, amounts_for(possible, keywords)):
        return False, False
    offered = _blank(possible, [(start, end) for start, end, _ in review])
    clear = _amount_exceeded(rule, offered, amounts_for(offered, keywords))
    return True, not clear or any(value > rule["amount_threshold"] for _, _, value in review)


def _judge_mentions(rule: dict[str, Any], text: str) -> tuple[bool, bool]:
    """(fires, needs review) for a keyword rule on a message with a non-offer phrase."""
    targets = [
        m.span()
        for keyword in rule.get("keywords", [])
        for m in keyword_pattern(keyword).finditer(text)
    ]
    if len(targets) > MAX_TARGETS:
        return True, True
    verdicts = {judge(text, start, end) for start, end in targets}
    return verdicts != {Verdict.EXCUSED}, Verdict.REVIEW in verdicts


def violations_for(
    rules: list[dict[str, Any]],
    text: str,
    customer_context: dict[str, Any],
    amounts_for: Callable[[str, list[str]], list[str]],
) -> list[PolicyViolation]:
    """Evaluate in-memory-shaped rules against the text (both store paths).

    A rule triggers only when ALL of these are true:
    1. At least one keyword matches
    2. The extracted dollar amount exceeds the amount_threshold (if defined)
    3. All conditions are met (e.g., tenure < 90 days)
    If a rule has no conditions, only keyword + amount_threshold are checked.
    ``amounts_for(text, keywords)`` returns the ``$`` amounts a threshold rule
    with those keywords may count (see :func:`offer_amounts`).

    In a message with a non-offer phrase (a refusal, a competitor, an earlier
    credit ...) the credit and refund rules leave out only the amounts and
    mentions that phrase governs (``non_offers.judge``). A violation that mixes
    the two in a way the rules cannot separate carries ``needs_review``.
    """
    violations = []
    text_lower = text.lower()
    limits = [float(r["amount_threshold"]) for r in rules if "amount_threshold" in r]

    # Does any phrase describe rather than offer? Then judge target by target
    mixed = has_non_offer(text)

    # Detect hedged/non-guarantee timeline references
    is_hedged = any(re.search(pat, text_lower) for pat in NON_GUARANTEE_PATTERNS)

    for rule in rules:
        # Step 1: Check keyword triggers
        if not mentions_keyword(text, rule.get("keywords", [])):
            continue

        # Step 1b: Skip SLA rules if hedged/non-guarantee language detected
        if is_hedged and rule.get("rule_id", "").startswith("SLA"):
            continue

        # Step 2: Check amount threshold (if defined) and the non-offer exemption
        needs_review = False
        judged = mixed and rule.get("rule_id", "").startswith(("CREDIT", "REFUND"))
        if "amount_threshold" in rule:
            if judged:
                fires, needs_review = _judge_amounts(rule, text, limits, amounts_for)
            else:
                fires = _amount_exceeded(rule, text, amounts_for(text, rule.get("keywords", [])))
        else:
            fires = True
            if judged:
                fires, needs_review = _judge_mentions(rule, text)
        if not fires:
            continue

        # Step 3: Check all conditions (must ALL be true)
        conditions = rule.get("conditions", [])
        if conditions:
            all_conditions_met = True
            for condition in conditions:
                field = condition["field"]
                operator = condition["operator"]
                threshold = condition["value"]
                actual_value = customer_context.get(field)

                # Missing context defaults to 0 (conservative: unknown = new/recent)
                if actual_value is None:
                    actual_value = 0

                if (
                    operator == "lt"
                    and not (actual_value < threshold)
                    or operator == "gt"
                    and not (actual_value > threshold)
                    or operator == "eq"
                    and actual_value != threshold
                ):
                    all_conditions_met = False
                    break

            if not all_conditions_met:
                continue

        # All checks passed — this is a violation
        violations.append(
            PolicyViolation(
                rule_id=rule["rule_id"],
                rule_name=rule["rule_name"],
                description=rule["description"],
                severity=Severity(rule["severity"]),
                source_document=rule.get("source_document"),
                source_section=rule.get("source_section"),
                needs_review=needs_review,
            )
        )

    return violations
