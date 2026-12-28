"""Nothing leaves uncorrected and unchecked: the last rewrite is validated too.

Up to v1.7 the reply went out "as is" once the correction attempts were used up,
even when a rewrite had failed, changed nothing or brought a new violation.
"""

from __future__ import annotations

from typing import Any

import pytest

from autocorrector.intent_classifier.classifier import IntentClassifier
from autocorrector.knowledge_graph.rewriter import RewriteResult
from autocorrector.knowledge_graph.store import KnowledgeGraphStore
from autocorrector.models import CorrectionAction, CorrectionResult
from autocorrector.orchestrator import pipeline
from autocorrector.orchestrator.pipeline import run_autocorrection
from autocorrector.orchestrator.runner import run_deterministic

NEW_CUSTOMER = {"account_tenure_days": 30}
OVER_LIMIT = "I can offer you a $75 credit for your trouble."


def _store(rewrites: list[str | None]) -> tuple[KnowledgeGraphStore, list[str]]:
    """A store whose n-th rewrite is the n-th text (None raises); the last one repeats."""
    store, seen = KnowledgeGraphStore(), []

    async def scripted(original_text: str, *_: Any, **__: Any) -> RewriteResult:
        step = rewrites[min(len(seen), len(rewrites) - 1)]
        seen.append(original_text)
        if step is None:
            raise RuntimeError("no correction available")
        return RewriteResult(text=step)

    store.generate_compliant_alternative_with_edits = scripted  # type: ignore[method-assign]
    return store, seen


async def _run(path: str, rewrites: list[str | None]) -> tuple[CorrectionResult, list[str]]:
    store, seen = _store(rewrites)
    if path == "pipeline":
        result = await run_autocorrection(
            OVER_LIMIT, NEW_CUSTOMER, kg_store=store, classifier=IntentClassifier()
        )
    else:
        result = await run_deterministic(OVER_LIMIT, NEW_CUSTOMER, kg_store=store)
    return result, seen


@pytest.mark.parametrize("path", ["pipeline", "runner"])
@pytest.mark.parametrize(
    "rewrites",
    [
        [None],
        [OVER_LIMIT],
        ["I can offer you a $60 credit.", "I can offer you a $70 credit."],
        ["Sorry.  I'll add a $60 credit.", "I'll add a $70 credit.", "I guarantee a refund."],
    ],
    ids=["rewrite fails", "rewrite changes nothing", "still over", "last one breaks another rule"],
)
async def test_reply_still_in_violation_after_the_last_attempt_is_held(path, rewrites):
    result, seen = await _run(path, rewrites)
    assert len(seen) == 3
    assert result.action_taken == CorrectionAction.ESCALATE
    assert "correction-unresolved" in result.guardrails_applied
    assert result.edits == []
    # a hold hands the person the agent's reply, not a failed rewrite
    assert result.corrected_text == OVER_LIMIT


@pytest.mark.parametrize("path", ["pipeline", "runner"])
async def test_third_rewrite_that_is_clean_still_goes_out(path):
    clean = "I can offer you a $50 credit."
    result, seen = await _run(
        path, ["I can offer you a $70 credit.", "I can offer you a $60 credit.", clean]
    )
    assert len(seen) == 3
    assert result.action_taken == CorrectionAction.CORRECT
    assert result.corrected_text == clean
    assert "correction-unresolved" not in result.guardrails_applied


@pytest.mark.parametrize("path", ["pipeline", "runner"])
async def test_one_allowed_attempt_is_checked_too(path, monkeypatch):
    store, seen = _store(["I can offer you a $60 credit."])
    if path == "pipeline":
        monkeypatch.setattr(pipeline, "_max_correction_attempts", lambda: 1)
        result = await run_autocorrection(
            OVER_LIMIT, NEW_CUSTOMER, kg_store=store, classifier=IntentClassifier()
        )
    else:
        result = await run_deterministic(OVER_LIMIT, NEW_CUSTOMER, kg_store=store, max_attempts=1)
    assert len(seen) == 1
    assert result.action_taken == CorrectionAction.ESCALATE


async def test_the_mcp_tool_returns_no_text_that_still_breaks_a_rule(monkeypatch):
    from autocorrector.mcp_server import server

    violation = {
        "rule_id": "CREDIT-001",
        "rule_name": "Credit Authorization Threshold",
        "description": "Credits over $50 require 90+ days account tenure",
        "severity": "high",
    }
    for rewrite, expected in (
        ("I can offer you a $70 credit.", None),
        ("I can offer you a $50 credit.", "I can offer you a $50 credit."),
    ):
        store, _ = _store([rewrite])
        monkeypatch.setattr(
            server, "_get_resources", lambda ctx, s=store: (s, IntentClassifier(), None)
        )
        reply = await server.get_correction(
            OVER_LIMIT, violations=[violation], customer_context=NEW_CUSTOMER
        )
        assert reply["corrected_text"] == expected
        assert reply["is_compliant"] is reply["was_modified"] is (expected is not None)
        assert reply["reason"] == (None if expected else "correction-unresolved")
