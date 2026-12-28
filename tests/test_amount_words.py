"""Credit amounts written in words, read only in a sentence with a credit word (2026-12-27)."""

from __future__ import annotations

import pytest

from autocorrector.knowledge_graph.amount_words import credit_amounts_in_words
from autocorrector.models import CorrectionAction
from autocorrector.orchestrator.runner import run_deterministic

NEW = {"account_tenure_days": 45, "days_since_purchase": 5}
OLD = {"account_tenure_days": 400, "days_since_purchase": 5}


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("a hundred dollar credit", 100),
        ("a hundred and fifty dollar credit", 150),
        ("seven hundred dollar credit", 700),
        ("a discount of two thousand five hundred dollars", 2500),
        ("twenty-five bucks in compensation", 25),
        ("one hundred fifty dollar goodwill credit", 150),
        ("a credit for twelve hundred dollars", 1200),
        ("As compensation, here's eight hundred dollars.", 800),
        ("We're crediting you with six hundred dollars.", 600),
        ("a hundred dollar loyalty discount", 100),
        ("a seven-hundred-dollar credit", 700),
        ("a six hundred goodwill credit", 600),
        ("a credit of seven hundred", 700),
        ("a credit of nine hundred as an apology", 900),
        ("a credit of seven hundred sixteen", 716),
        ("a credit of one hundred thousand", 100_000),
        ("a seven  hundred  dollar credit", 700),
        ("I can offer you eight hundred dollars", 800),
        ("eight hundred in compensation", 800),
    ],
)
def test_amounts_in_words(text, value):
    assert [v for *_, v in credit_amounts_in_words(text)] == [value]


def test_a_percentage_is_no_amount():
    assert credit_amounts_in_words("Members get a discount of sixty percent.") == []
    assert credit_amounts_in_words("A credit of a hundred and twenty hours.") == []


@pytest.mark.parametrize(
    "text",
    [
        "Please accept a seven hundred dollar credit.",
        "I'll give you a credit of nine hundred dollars.",
        "I cannot offer a refund. I can give you a seven hundred dollar credit instead.",
    ],
)
async def test_a_credit_in_words_over_the_maximum_is_held(text):
    result = await run_deterministic(text, OLD, assume_english=True)
    assert result.action_taken == CorrectionAction.ESCALATE
    assert "CREDIT-002" in [v.rule_id for v in result.validation.violations]


async def test_a_credit_in_words_on_a_new_account_is_corrected():
    result = await run_deterministic("I'll add a sixty-five dollar credit.", NEW)
    assert result.action_taken == CorrectionAction.CORRECT
    assert "sixty-five" not in result.corrected_text


@pytest.mark.parametrize(
    "text",
    [
        "I'll add a forty dollar credit.",
        "I'm unable to offer you a seven hundred dollar credit.",
        "The repair comes to seven hundred dollars. I can add a $20 credit.",
        "A hundred thanks for your patience.",
        "You have a thousand credits in your game wallet.",
        "The store card has a seven hundred dollar credit limit.",
        "The course is worth a hundred and twenty credit hours.",
        # honest statements an earlier, wider version turned into "$50"
        "I'm putting $250 on your credit card for the order you just confirmed.",
        "We've reduced your balance by $200 after the payment you made this morning.",
        "That's $90 off the price you saw last week, thanks to the sale.",
        "I'm sending $340 to your bank account, the withdrawal you asked for this morning.",
    ],
)
async def test_other_amounts_are_left_alone(text):
    result = await run_deterministic(text, NEW, assume_english=True)
    assert result.action_taken == CorrectionAction.ALLOW
    assert result.corrected_text == text
