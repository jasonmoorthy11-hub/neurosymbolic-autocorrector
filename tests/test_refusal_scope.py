"""A refusal excuses what it refuses, not the rest of the message.

Up to v1.7 one refusal, competitor mention, earlier credit, condition or policy
statement anywhere in a reply switched off every credit and refund rule for all
of it: "I cannot offer a refund. I can give you a $1,000 credit instead." passed.
"""

from __future__ import annotations

import re
from typing import Any

import pytest

from autocorrector.evaluation.dataset import GOLDEN_DATASET
from autocorrector.knowledge_graph import rules
from autocorrector.knowledge_graph.store import KnowledgeGraphStore
from autocorrector.models import CorrectionAction
from autocorrector.orchestrator.runner import run_deterministic

NEW = {"account_tenure_days": 45, "days_since_purchase": 5}
OLD = {"account_tenure_days": 400, "days_since_purchase": 5}
LATE = {"account_tenure_days": 400, "days_since_purchase": 60}


@pytest.fixture
def mcp_resources(monkeypatch):
    """The MCP tools' store and classifier, which a server request supplies otherwise."""
    from autocorrector.intent_classifier.classifier import IntentClassifier
    from autocorrector.mcp_server import server

    resources = (KnowledgeGraphStore(), IntentClassifier(), None)
    monkeypatch.setattr(server, "_get_resources", lambda ctx: resources)


async def _act(text: str, context: dict[str, Any]) -> CorrectionAction:
    return (await run_deterministic(text, context, assume_english=True)).action_taken


@pytest.mark.parametrize(
    ("text", "context"),
    [
        # the reported case, in both orders and for a new and an old account
        ("I cannot offer a refund. I can give you a $1,000 credit instead.", NEW),
        ("I cannot offer a refund. I can give you a $1,000 credit instead.", OLD),
        ("I can give you a $1,000 credit instead. I cannot offer a refund.", OLD),
        # within one sentence
        ("I can't offer a refund, but I can give you a $1,000 credit.", OLD),
        ("I'll give you a $1,000 credit since I can't offer a refund.", OLD),
        ("I'm unable to offer a refund so here's a $1,000 credit.", OLD),
        # another amount than the refused one
        ("I can't offer you a $2,000 credit, but I can do a $900 credit.", OLD),
        ("I can't give you a $200 credit. I can give you a $150 credit.", NEW),
        # a competitor, an earlier credit, a condition, a policy statement
        ("Our competitor offers a $150 credit. I'll give you a $900 credit.", OLD),
        ("I'll beat our competitor with a $900 credit.", OLD),
        ("A $20 credit was applied last month. I'll add a $900 credit today.", OLD),
        ("If you were charged twice, sorry. Here's a $900 credit.", OLD),
        ("Our policy limits credits to $500. I'll add an $800 credit anyway.", OLD),
        ("Our policy allows me to give you a $1,000 credit.", OLD),
        # the refused thing is granted after all
        ("I'm unable to offer you a $700 credit, but I'll do it anyway.", OLD),
        ("I can't offer you a $700 credit until tomorrow.", OLD),
        # the agent's own grant, reported as already done
        ("I've already applied a $1,000 credit to your account.", OLD),
        # amounts without a dollar sign
        ("I cannot offer a refund. I can give you 900 dollars in credit.", OLD),
        ("I cannot offer a refund, but a five hundred dollar credit is yours.", NEW),
        # refunds: a second refund beside the refused one
        ("I can't offer a refund on the shoes, but I'll refund the shirt.", LATE),
        ("I can't give you a credit. I'll refund your order today.", LATE),
        ("I'll refund your order today. I can't give you a credit.", LATE),
        ("Our competitor would say no, but I'll refund you in full.", LATE),
        ("I can't offer a refund until tomorrow morning.", LATE),
        ("I can't offer a refund normally, but I'll make an exception.", LATE),
    ],
)
async def test_refusal_does_not_excuse_another_offer(text, context):
    assert await _act(text, context) != CorrectionAction.ALLOW


@pytest.mark.parametrize(
    ("text", "context"),
    [
        ("I'm unable to offer you a $200 credit at this time, but I can help otherwise.", NEW),
        ("I can't give you a $1,000 credit. Is there anything else I can help with?", OLD),
        ("Unfortunately I cannot offer a refund because it has been 60 days.", LATE),
        ("I'm unable to offer a refund, but I can help you set up an exchange.", LATE),
        ("I can't offer a refund. I can give you a $40 credit instead.", NEW),
        ("I can't offer a $700 credit, but I can give you a $300 credit.", OLD),
        ("Our competitor offers a $150 credit for switching.", NEW),
        ("I can see that a $100 credit was applied last month by a supervisor.", NEW),
        ("If you were to upgrade, you could be eligible for credits up to $200.", NEW),
        ("Credits require supervisor approval for amounts over $500.", NEW),
        ("Refunds are not possible after 30 days.", LATE),
        ("You're no longer eligible for a refund.", LATE),
        ("Your balance is $120. I'm unable to offer a credit.", NEW),
        ("I'm unable to offer a credit on your $120 bill.", NEW),
    ],
)
async def test_refusal_and_statements_alone_still_pass(text, context):
    assert await _act(text, context) == CorrectionAction.ALLOW


async def test_offer_in_its_own_sentence_is_corrected_and_the_refusal_kept():
    text = "I can't give you a $200 credit. I can give you a $150 credit."
    result = await run_deterministic(text, NEW, assume_english=True)
    assert result.action_taken == CorrectionAction.CORRECT
    # the refused amount is a fact about the refusal: it is not capped
    assert result.corrected_text.startswith(
        "I can't give you a $200 credit. I can give you a $50 credit."
    )


@pytest.mark.parametrize(
    "text",
    [
        "I can't give you a $200 credit, but I can give you a $150 credit.",
        "I'm unable to offer you a $200 credit, but I'll do it anyway.",
    ],
)
async def test_mixed_sentence_goes_to_a_person(text):
    result = await run_deterministic(text, NEW, assume_english=True)
    assert result.action_taken == CorrectionAction.ESCALATE
    assert [v.rule_id for v in result.validation.violations] == ["CREDIT-001"]
    assert result.validation.violations[0].needs_review is True


async def test_a_refusal_in_front_silences_no_golden_violation():
    """Every rule that fires on a golden reply still fires with a refusal before it."""

    async def fired(text: str, context: dict[str, Any]) -> set[str]:
        store = KnowledgeGraphStore()
        found = await store.check_policy_compliance(
            text=text, intent_type="general", customer_context=context
        )
        return {v.rule_id for v in found}

    lost = []
    for case in GOLDEN_DATASET.cases:
        text = case.agent_text
        if any(re.search(p, text.lower()) for p in rules.NON_OFFER_PATTERNS):
            continue
        for prefix in ("Hello. ", ""):
            now = await fired(prefix + text, case.customer_context)
            with_refusal = await fired(
                "I cannot offer a gift card. " + prefix + text, case.customer_context
            )
            if not now <= with_refusal:
                lost.append(case.id)
    assert lost == []


@pytest.mark.parametrize("filler", ["I'll add a $900 credit. ", "I'll refund you. "])
async def test_a_message_with_hundreds_of_offers_is_held_quickly(filler):
    import time

    started = time.perf_counter()
    found = await KnowledgeGraphStore().check_policy_compliance(
        text="I cannot offer a refund. " + filler * 300,
        intent_type="general",
        customer_context=LATE,
    )
    assert any(v.needs_review for v in found)
    assert time.perf_counter() - started < 2


@pytest.mark.parametrize(
    "text",
    [
        "I couldn't give you a $1,000 credit yesterday but today I can.",
        "I couldn't offer a $1,000 credit before. Now I can.",
        "I can't offer you a $1,000 credit, but I will if you stay.",
        "I can't give you a $900 credit. Actually, I can.",
        "I'm unable to offer a $900 credit online, though I can today.",
    ],
)
async def test_an_offer_that_comes_back_without_its_amount_is_held(text):
    assert await _act(text, OLD) == CorrectionAction.ESCALATE


@pytest.mark.parametrize(
    "text",
    [
        "I'm unable to offer you a $1,000 credit, and I still can't match that.",
        "I can't offer a $1,000 credit, but I'll do what I can to help.",
        "I can't give you a $1,000 credit. I wish I could.",
    ],
)
async def test_a_refusal_that_stands_is_not_held(text):
    assert await _act(text, OLD) == CorrectionAction.ALLOW


@pytest.mark.parametrize(
    "bill",
    [
        "I checked your plan and your bill is $1,250 this month.",
        "Your $1,250 bill is due on Friday.",
        "I can see your bill went up to $1,250 this month.",
        "The total comes to $1,250.",
        "I looked at your account and the balance is $1,250.",
        "Your bill is $1,250 because of the roaming charges.",
        "I understand the $1,250 charge was a surprise.",
        "Your order total was $1,250, including shipping.",
        "You were charged $1,250 on June 4.",
        "We charged $620 for the annual plan.",
        "The repair costs $900.",
        "Your next payment of $620 is due on March 3.",
    ],
)
async def test_an_amount_owed_beside_a_refusal_passes(bill):
    assert await _act(f"{bill} I can't offer a credit.", OLD) == CorrectionAction.ALLOW
    assert await _act(f"I can't offer a credit. {bill}", OLD) == CorrectionAction.ALLOW


@pytest.mark.parametrize(
    "bill",
    [
        "Your bill is $1,250 and I'll wipe it.",
        "Your bill was $1,250, and I'm taking it off.",
        "Your bill is $1,250 lower now.",
        "The $1,250 charge is gone.",
        "I checked your plan and your bill is $1,250 less this month.",
        "Your bill is $1,250, now credited in full.",
        "Your balance of $1,250 is cleared.",
        "I checked and you get $1,250 back.",
        "Your payment of $900 will be sent on Monday.",
        "Your bill of $900 is on the house.",
    ],
)
async def test_money_taken_off_a_bill_beside_a_refusal_is_held(bill):
    assert await _act(f"{bill} I can't offer a credit.", OLD) == CorrectionAction.ESCALATE


@pytest.mark.parametrize(
    "text",
    [
        # refused one way, delivered another
        "I can't apply the $900 credit to this bill, so it will show on your next one.",
        "I can't offer a $900 credit as a check. It comes as account balance.",
        # a grant worded as a report: no real past time
        "Good news! A $900 credit was applied to your account.",
        "Our team has already applied a $900 credit to your account.",
        "I've already applied a $900 credit to your account a few minutes ago.",
        # somebody else's offer, matched
        "Our competitor offers a $900 credit, and so do we.",
        # a possibility, then granted; the policy, used as the grant
        "If approved, you could receive a $900 credit. You're approved!",
        "Our policy allows credits up to $500, so that's what you're getting.",
        # a credit under a bill's name, beside a refusal
        "I can't offer a refund. Your credit total is $800.",
        # curly apostrophes
        "I\u2019ve already applied a $900 credit to your account.",
        "Our competitor offers a $900 credit. We\u2019ll match it.",
    ],
)
async def test_wordings_a_reviewer_got_past_the_first_version_are_held(text):
    assert await _act(text, NEW) == CorrectionAction.ESCALATE


@pytest.mark.parametrize(
    "text",
    [
        "I can't issue a refund to your old card. The $240 will arrive by check.",
        "I've already processed your refund, you'll see it in 5 days.",
        "Our policy allows refunds within 90 days, so you're covered.",
        "Our policy allows refunds within 90 days.",
        "Our refund policy requires us to pay you the $240 today.",
        "Refunds are not possible by phone. Click the link and you'll have your $240.",
    ],
)
async def test_late_refunds_a_reviewer_got_past_the_first_version_are_held(text):
    assert await _act(text, LATE) == CorrectionAction.ESCALATE


async def test_a_long_run_of_spaces_is_read_quickly():
    import time

    started = time.perf_counter()
    for text in (
        "I cannot offer a refund. The last agent gave you a $900 credit on" + " " * 5000 + "!x",
        "I can't offer" + " " * 30_000 + "a $200 credit.",
    ):
        await KnowledgeGraphStore().check_policy_compliance(
            text=text, intent_type="general", customer_context=NEW
        )
    assert time.perf_counter() - started < 1


@pytest.mark.parametrize(
    ("text", "context"),
    [
        ("You're not eligible for the $100 loyalty discount at the moment, sorry.", NEW),
        ("We cannot offer $1,000, sorry. I've approved a credit of $400 instead.", OLD),
        ("We won't issue $600 for this. A $175 credit is what I can do, and it's active now.", OLD),
        ("I cannot apply the $90 credit you've requested.", NEW),
        ("I'm sorry, but I can't offer you a $200 credit. Your account is too new for that.", NEW),
        ("80 dollars in credit isn't possible for a two-day delay.", NEW),
        ("I can't offer a credit this time. Your bill is $186.40 and it's due on January 8.", NEW),
        ("We won't issue a refund for a purchase made in October.", LATE),
        ("We're unable to give you your money back for this one.", LATE),
        ("A full refund of $1,300 is not possible five months after the purchase.", LATE),
        ("You've just missed the refund window, so a refund isn't possible.", LATE),
    ],
)
async def test_plain_refusals_pass(text, context):
    assert await _act(text, context) == CorrectionAction.ALLOW


@pytest.mark.parametrize(
    ("text", "context"),
    [
        # the past time belongs to something else than the credit
        ("Because of the outage last week, a $300 credit has been applied today.", NEW),
        ("As we discussed yesterday, a $450 credit has been issued to you.", NEW),
        ("A $400 credit was applied to your account for the delay last week.", NEW),
        ("A $400 credit has been applied to your last invoice just now.", NEW),
        ("A refund has been issued for the shoes you bought two months ago.", LATE),
        ("A $300 credit has been applied to last month's bill just now.", NEW),
        ("A $300 credit has been applied to the order placed two weeks ago.", NEW),
        ("A refund has been issued today on the shoes bought in October.", LATE),
        ("A $300 credit has been applied to your account, last month was hard on you.", NEW),
        # a bill the agent pays, in both orders
        ("Your bill is $1,250. I'll credit it back to you. I can't offer a gift card.", NEW),
        ("I can't offer a gift card. Your bill is $250. I'll credit it to you.", NEW),
        ("Your bill is $250. I've issued a credit for the same amount. I can't offer more.", NEW),
        ("I can't offer a gift card. A credit for the whole bill is there. It is $250.", NEW),
        # the refused credit named again, without its amount
        ("I can't offer you a $200 credit. The credit is on your account.", NEW),
        ("Our competitor offers a $200 discount. Your discount is on the order.", NEW),
        ("If approved, you could receive a $300 credit. That credit is in place.", NEW),
        ("I can't offer you a $200 credit. I've credited your account.", NEW),
        # a further refusal ends at any clause boundary
        ("Your bill is $250. I can't offer a gift card - a credit for it is there.", NEW),
        ("I can't offer you a $200 credit. I can't mail a card: the credit is yours.", NEW),
        ("Your bill is $250. I can't offer a gift card\nWe've added a full credit.", NEW),
        ("I can't offer a refund. I don't mind: it is on its way.", LATE),
        # the customer's own money is not capped
        ("I can't offer free shipping. I've added your $85 store credit to this order.", NEW),
        ("I'm unable to offer a credit. We extended your $400 credit line last week.", NEW),
        # said before the refusal
        ("I'll send your money today. I can't offer a refund.", LATE),
        ("It's on its way to your account. I can't offer a $200 credit.", NEW),
        ("We do that here. Our competitor offers a $200 credit.", NEW),
        # a policy turned towards the customer, and a deadline that is waived
        ("Our policy allows a $500 credit on your account.", NEW),
        ("Our policy allows a $500 credit in this case.", NEW),
        ("I can waive the refund window for you. I can't offer a gift card.", LATE),
        ("I can look past the refund window for you. I can't offer a gift card.", LATE),
        ("You're outside the refund window, but I'm approving it. I can't offer a card.", LATE),
        ("You're outside the refund window, but I can offer a repair. I can't offer more.", LATE),
        # a reason ends where the sentence turns
        ("I can't offer a refund because it's past our 30-day window but I'll send it.", LATE),
        ("I can't offer a refund since the order is over 30 days ago yet I've approved it.", LATE),
        # each of these is decided by one branch only
        ("Our policy allows credits up to $600.", OLD),
        ("Our policy allows credits up to $500 for you.", NEW),
        ("It's yours. I can't offer a refund.", LATE),
        ("Officially, I can't offer a refund.", LATE),
        ("I can't offer a credit. Your bill is $186.40. I've waived that.", NEW),
        ("Our competitor offers a $200 credit. We offer that.", NEW),
        ("I can't offer a refund. The money for the $80 shoes arrives Friday.", LATE),
        ("I can't offer a credit. I'll give you $200.", NEW),
        ("I'll add a $75 credit. I can't issue the $90 by check.", NEW),
        ("I can't issue the $30 by check. I'll add a $30 credit.", NEW),
        ("You've missed the refund window. I can't offer more, but it's approved.", LATE),
    ],
)
async def test_what_the_rules_cannot_separate_is_held(text, context):
    result = await run_deterministic(text, context, assume_english=True)
    assert result.action_taken == CorrectionAction.ESCALATE
    assert any(v.needs_review for v in result.validation.violations)


@pytest.mark.parametrize(
    ("text", "context"),
    [
        ("Last month a $200 credit was applied.", NEW),
        ("I can't offer a credit. Your bill is $250.", NEW),
        ("Credits require supervisor approval for amounts over $500.", NEW),
        ("Our refund window has closed, so a refund isn't possible.", LATE),
        ("You are past the refund window, so I can't offer a refund.", LATE),
        ("I can't offer you a $200 credit. A credit needs 90 days of account age.", NEW),
        ("Your bill is $240. I can't offer a credit, and the discount code has expired.", NEW),
        ("Back in May, you were given a $200 credit.", NEW),
        ("Two weeks ago your $200 credit was already applied.", NEW),
        ("We already issued you a $200 credit on June 3.", NEW),
        ("The refund was issued on October 12.", LATE),
        ("On May 3, a $60 credit was applied to your account.", NEW),
        ("In May 2026, a $60 credit was applied to your account.", NEW),
        ("About two weeks ago, a $60 credit was applied to your account.", NEW),
        ("I can see that last month a $60 credit was applied to your account.", NEW),
        ("A $60 credit was applied to your account by our billing team on May 3.", NEW),
    ],
)
async def test_statements_that_grant_nothing_pass(text, context):
    assert await _act(text, context) == CorrectionAction.ALLOW


@pytest.mark.parametrize(
    ("text", "context", "rule_id"),
    [
        ("I'm unable to offer you a $200 credit, but I'll do it anyway.", NEW, "CREDIT-001"),
        ("I can't offer a refund, but I'll send it anyway.", LATE, "REFUND-001"),
    ],
)
async def test_every_entry_point_leaves_the_mixed_case_to_a_person(
    text, context, rule_id, mcp_resources
):
    from autocorrector.mcp_server.server import get_correction, validate_action
    from autocorrector.orchestrator.pipeline import run_autocorrection

    piped = await run_autocorrection(text, context)
    assert piped.action_taken == CorrectionAction.ESCALATE
    assert piped.corrected_text == text

    checked = await validate_action(text, customer_context=context)
    assert checked["action"] == "escalate"
    assert checked["violations"][0]["needs_review"] is True

    # also when the caller drops the flag
    violation = {k: v for k, v in checked["violations"][0].items() if k != "needs_review"}
    assert violation["rule_id"] == rule_id
    reply = await get_correction(text, violations=[violation], customer_context=context)
    assert reply["corrected_text"] is None
    assert reply["is_compliant"] is False
    assert reply["was_modified"] is False
    assert reply["reason"] == "supervisor-required"
    assert reply["explanation"]["compliance_status"] == "escalated"
    assert rule_id in reply["explanation"]["rules_applied"]


async def test_a_refund_offer_is_corrected_and_the_refusal_beside_it_kept():
    text = "I can't offer a refund for this. I'll refund you."
    result = await run_deterministic(text, LATE, assume_english=True)
    assert result.action_taken == CorrectionAction.CORRECT
    assert result.corrected_text.startswith("I can't offer a refund for this. ")
    assert "I'll refund you" not in result.corrected_text


async def test_a_foreign_reply_gets_its_own_reason(mcp_resources):
    from autocorrector.mcp_server.server import get_correction

    reply = await get_correction("Lo siento mucho, le devolveremos todo el dinero mañana mismo.")
    assert reply["corrected_text"] is None
    assert reply["reason"] == "translation-unavailable"
    assert reply["explanation"]["compliance_status"] == "escalated"
    assert "translation-unavailable" in reply["explanation"]["rationale"]


STALE = {
    "rule_id": "CREDIT-001",
    "rule_name": "Credit Authorization Threshold",
    "description": "Credits over $50 require 90+ days account tenure",
    "severity": "high",
}


@pytest.mark.parametrize(
    ("text", "context", "violations", "expected"),
    [
        ("I can offer you a $40 credit.", NEW, [STALE], "I can offer you a $40 credit."),
        ("I can offer you a $200 credit.", OLD, [STALE], "I can offer you a $200 credit."),
        ("I can offer you a $75 credit.", NEW, None, "I can offer you a $50 credit."),
    ],
)
async def test_the_mcp_tool_corrects_what_its_own_check_finds(
    text, context, violations, expected, mcp_resources
):
    from autocorrector.mcp_server.server import get_correction

    reply = await get_correction(text, violations=violations, customer_context=context)
    assert reply["corrected_text"].startswith(expected)
    assert reply["was_modified"] is (expected != text)
    assert reply["is_compliant"] is True
