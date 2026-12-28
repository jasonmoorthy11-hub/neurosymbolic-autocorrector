"""Neurosymbolic Autocorrection MCP Server.

Exposes validation and correction as MCP tools an AI agent can call on its
output before delivering it. A lighter path than the LangGraph pipeline: the
tools do not translate (non-English text escalates), and `get_correction` checks
its one correction again instead of correcting up to three times.

Tools (each runs the PII rail on its text fields first, so no raw PII from the
agent text is returned or stored; caller-supplied violations are kept verbatim):
    validate_action  - Check an agent's proposed action/output against policy rules
    get_correction   - Get a corrected version of non-compliant output
    log_correction_event - Record a correction event for audit trail

Resources (each reads the running server's stores):
    rules://compliance/{domain}   - Active compliance rules per domain
    metrics://corrections/summary - Correction statistics from the audit store
    policies://active             - Policy documents behind the active rules

Prompt:
    review_correction             - Template for a supervisor's review of a correction
"""

from __future__ import annotations

import functools
import hmac
import json
import logging
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from mcp.server.fastmcp import Context, FastMCP
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from autocorrector.audit.store import AuditStore
from autocorrector.config import get_settings
from autocorrector.explainability.engine import ExplainabilityEngine
from autocorrector.guardrails.pii import detect_pii_types, redact_pii
from autocorrector.intent_classifier.classifier import IntentClassifier
from autocorrector.knowledge_graph.claims import apply_fact_corrections
from autocorrector.knowledge_graph.store import KnowledgeGraphStore
from autocorrector.models import (
    CorrectionAction,
    CorrectionEvent,
    CustomerContext,
    DetectedIntent,
    FactCheckResult,
    IntentType,
    PolicyViolation,
    Severity,
    ValidationResult,
)
from autocorrector.multilingual.detector import detect_language

logger = logging.getLogger(__name__)


# --- Lifespan: manage shared resources ---


@asynccontextmanager
async def app_lifespan(server: FastMCP) -> AsyncIterator[dict]:
    """Initialize and teardown shared resources (KG, classifiers, etc.)."""
    logger.info("Starting Neurosymbolic Autocorrector...")

    settings = get_settings()
    kg_store = KnowledgeGraphStore.from_settings(settings)
    intent_classifier = IntentClassifier()
    audit_store = AuditStore(db_path=settings.audit_db_path)

    try:
        await kg_store.connect()
        await audit_store.connect()
        logger.info("Knowledge graph and audit store connected")
        yield {
            "kg": kg_store,
            "classifier": intent_classifier,
            "audit_store": audit_store,
        }
    finally:
        await audit_store.close()
        await kg_store.close()
        logger.info("Autocorrector shut down")


# --- MCP Server ---


mcp = FastMCP(
    "Neurosymbolic Autocorrector",
    lifespan=app_lifespan,
    json_response=True,
    stateless_http=True,
)


# --- Helper functions ---


def _get_resources(ctx: Context) -> tuple[KnowledgeGraphStore, IntentClassifier, AuditStore]:
    lifespan = ctx.request_context.lifespan_context
    return lifespan["kg"], lifespan["classifier"], lifespan["audit_store"]


@functools.cache
def _pii_guard_builder() -> Callable[[], Any] | None:
    """``build_pii_guard``, or None when guardrails-ai cannot be imported.

    Decided once per process: the ``[guardrails]`` extra may be absent, or the name
    may resolve to something that is not guardrails-ai and fail on import.
    """
    try:
        from autocorrector.guardrails.telemetry import build_pii_guard
    except Exception as error:  # absent, shadowed, or broken on import: same answer
        absent = isinstance(error, ModuleNotFoundError) and error.name == "guardrails"
        # Absent is the plain no-extras install; anything else is worth a warning
        logger.log(
            logging.INFO if absent else logging.WARNING,
            "guardrails-ai is not importable (%r); the PII patterns run directly",
            error,
        )
        return None
    return build_pii_guard


def _redact_pii(text: str) -> tuple[str, list[str]]:
    """Run the PII rail: return the redacted text and the PII types found.

    With guardrails-ai importable the patterns run inside its guard; without it
    they run directly. The redacted text is the same either way.
    """
    build_guard = _pii_guard_builder()
    if build_guard is None:
        return redact_pii(text)
    result = build_guard().validate(text)
    if result.validated_output and result.validated_output != text:
        return result.validated_output, detect_pii_types(text)
    return text, []


async def _run_validation(
    text: str,
    intent: DetectedIntent,
    customer_ctx: CustomerContext,
    kg: KnowledgeGraphStore,
    language: str | None = None,
) -> ValidationResult:
    """Run the full validation pipeline: policy check + fact check.

    ``language`` is the caller's ``detect_language(text)`` when it already has it.
    """
    violations: list[PolicyViolation] = []
    fact_errors: list[FactCheckResult] = []

    # Policy rules are English-only and these tools do not translate, so
    # non-English text is escalated rather than silently allowed.
    if (language or detect_language(text)) != "en":
        return ValidationResult(
            is_compliant=False,
            action=CorrectionAction.ESCALATE,
            severity=Severity.HIGH,
        )

    # 1. Policy compliance check via knowledge graph
    policy_results = await kg.check_policy_compliance(
        text=text,
        intent_type=intent.intent_type.value,
        customer_context=customer_ctx.model_dump(exclude_none=True),
    )
    violations.extend(policy_results)

    # 2. Fact verification against knowledge graph
    fact_results = await kg.verify_facts(
        text=text,
        customer_context=customer_ctx.model_dump(exclude_none=True),
    )
    fact_errors.extend([f for f in fact_results if not f.is_accurate])

    # Determine action based on violations
    if not violations and not fact_errors:
        return ValidationResult(
            is_compliant=True,
            action=CorrectionAction.ALLOW,
            severity=Severity.LOW,
        )

    severity_order = {Severity.LOW: 0, Severity.MEDIUM: 1, Severity.HIGH: 2, Severity.CRITICAL: 3}
    max_severity = Severity.LOW
    for v in violations:
        if severity_order.get(v.severity, 0) > severity_order.get(max_severity, 0):
            max_severity = v.severity

    # Something was found (the clean case returned above): escalate or correct
    if max_severity == Severity.CRITICAL or any(v.needs_review for v in violations):
        action = CorrectionAction.ESCALATE
    else:
        action = CorrectionAction.CORRECT

    return ValidationResult(
        is_compliant=False,
        action=action,
        violations=violations,
        fact_errors=fact_errors,
        severity=max_severity,
    )


async def _generate_correction(
    text: str,
    validation: ValidationResult,
    intent: DetectedIntent,
    customer_ctx: CustomerContext,
    kg: KnowledgeGraphStore,
) -> str:
    """Generate a corrected version of the text using KG facts."""
    if validation.is_compliant:
        return text

    corrected = text

    # Apply fact corrections (deterministic — replace wrong values with KG values)
    corrected = apply_fact_corrections(corrected, validation.fact_errors)

    # Apply policy corrections via KG-grounded rewriting
    if validation.violations:
        corrected = await kg.generate_compliant_alternative(
            original_text=corrected,
            violations=[v.model_dump() for v in validation.violations],
            intent_type=intent.intent_type.value,
            customer_context=customer_ctx.model_dump(exclude_none=True),
        )

    return corrected


# --- MCP Tools ---


@mcp.tool()
async def validate_action(
    text: str,
    action_type: str | None = None,
    customer_context: dict[str, Any] | None = None,
    session_id: str | None = None,
    agent_id: str | None = None,
    ctx: Context | None = None,
) -> dict[str, Any]:
    """Validate an AI agent's proposed output against policy rules and factual accuracy.

    Checks the agent's text against the policy knowledge graph for:
    - Policy compliance (authorization levels, spending limits, procedures)
    - Factual accuracy (plan details, pricing, coverage amounts)
    - Intent-appropriate behavior (escalation protocols, disclosure requirements)

    Returns validation result with action recommendation: ALLOW, CORRECT, or ESCALATE.
    """
    kg, classifier, _ = _get_resources(ctx)

    if ctx:
        await ctx.info(f"Validating agent output ({len(text)} chars)")

    # 0. PII rail: everything downstream sees the redacted text
    text, pii_types = _redact_pii(text)

    # 1. Classify intent
    if action_type:
        try:
            intent_type = IntentType(action_type)
        except ValueError:
            intent_type = IntentType.GENERAL
        intent = DetectedIntent(intent_type=intent_type, confidence=1.0, extracted_entities={})
    else:
        intent = classifier.classify(text)

    if ctx:
        await ctx.info(f"Intent: {intent.intent_type.value} (confidence: {intent.confidence:.2f})")

    # 2. Build customer context
    customer_ctx = CustomerContext(**(customer_context or {}))

    # 3. Validate
    language = detect_language(text)
    validation = await _run_validation(text, intent, customer_ctx, kg, language)

    if ctx:
        if language != "en":
            await ctx.warning(f"Language '{language}': escalate (translation-unavailable)")
        elif validation.is_compliant:
            await ctx.info("Output is compliant — ALLOW")
        else:
            await ctx.warning(
                f"Found {len(validation.violations)} violations, "
                f"{len(validation.fact_errors)} fact errors — {validation.action.value}"
            )

    return {
        "is_compliant": validation.is_compliant,
        "action": validation.action.value,
        "severity": validation.severity.value,
        "violations": [v.model_dump() for v in validation.violations],
        "fact_errors": [f.model_dump() for f in validation.fact_errors],
        "intent": {
            "type": intent.intent_type.value,
            "confidence": intent.confidence,
        },
        "detected_language": language,
        "reason": "translation-unavailable" if language != "en" else None,
        "pii_detected": bool(pii_types),
        "pii_types": pii_types,
        "redacted_text": text,
    }


@mcp.tool()
async def get_correction(
    text: str,
    violations: list[dict[str, Any]] | None = None,
    fact_errors: list[dict[str, Any]] | None = None,
    customer_context: dict[str, Any] | None = None,
    intent_type: str = "general",
    ctx: Context | None = None,
) -> dict[str, Any]:
    """Get a corrected version of non-compliant agent output.

    Checks the text like validate_action and generates a policy-compliant,
    factually accurate alternative that preserves the conversational tone and
    intent. ``violations`` and ``fact_errors`` are accepted from an earlier
    validate_action call, but the tool's own check decides what is corrected: a
    list made for another text or customer would change a reply that is fine.

    Returns the corrected text with an explainability report. ``corrected_text`` is
    null when the reply needs a person, and ``reason`` says why:
    "translation-unavailable" (not English), "supervisor-required" (validate_action
    escalates the original) or "correction-unresolved" (the correction, which is
    checked again, still breaks a rule).
    """
    kg, classifier, _ = _get_resources(ctx)

    if ctx:
        await ctx.info("Generating correction...")

    # PII rail first: neither the original nor the correction may carry raw PII
    text, pii_types = _redact_pii(text)

    # Build typed models from input
    try:
        it = IntentType(intent_type)
    except ValueError:
        it = IntentType.GENERAL

    intent = DetectedIntent(intent_type=it, confidence=1.0)
    customer_ctx = CustomerContext(**(customer_context or {}))

    # A malformed list is still the caller's error
    for violation in violations or []:
        PolicyViolation(**violation)
    for fact_error in fact_errors or []:
        FactCheckResult(**fact_error)

    # A reply that validate_action escalates is a person's to decide: no rewrite
    language = detect_language(text)
    found = await _run_validation(text, intent, customer_ctx, kg, language=language)
    corrected_text, reason = text, None
    if language != "en":
        reason = "translation-unavailable"
    elif found.action == CorrectionAction.ESCALATE:
        reason = "supervisor-required"
    elif not found.is_compliant:
        rewrite = await _generate_correction(text, found, intent, customer_ctx, kg)
        # Never hand back a rewrite that still breaks a rule: check it like the original
        if (await _run_validation(rewrite, intent, customer_ctx, kg)).is_compliant:
            corrected_text = rewrite
        else:
            reason = "correction-unresolved"
    # Relative to the redacted original: a PII-only change shows in pii_detected, not here
    was_modified = corrected_text != text

    # Build explainability report
    explanation = ExplainabilityEngine.build_report(
        original_text=text,
        corrected_text=corrected_text,
        intent=intent,
        violations=found.violations,
        fact_errors=found.fact_errors,
        confidence=get_settings().correction_confidence_score if was_modified else 1.0,
        held_for=reason,
    )

    if ctx:
        if was_modified:
            await ctx.info(f"Correction applied (id: {explanation.correction_id})")
        else:
            await ctx.info(f"Not corrected: {reason}" if reason else "No modification needed")

    return {
        "original_text": text,
        "corrected_text": None if reason else corrected_text,
        "is_compliant": reason is None,
        "reason": reason,
        "was_modified": was_modified,
        "confidence": explanation.confidence,
        "explanation": explanation.model_dump(mode="json"),
        "pii_detected": bool(pii_types),
        "pii_types": pii_types,
    }


@mcp.tool()
async def log_correction_event(
    original_text: str,
    corrected_text: str,
    was_modified: bool,
    action_taken: str,
    intent_type: str = "general",
    violations: list[dict[str, Any]] | None = None,
    confidence: float = 1.0,
    agent_id: str | None = None,
    session_id: str | None = None,
    latency_ms: float | None = None,
    ctx: Context | None = None,
) -> dict[str, str]:
    """Log a correction event to the audit trail.

    Records every validation and correction action for compliance auditing,
    supervisor review, and system performance monitoring.
    """
    _, _, audit_store = _get_resources(ctx)

    try:
        action = CorrectionAction(action_taken)
    except ValueError:
        action = CorrectionAction.ALLOW

    try:
        it = IntentType(intent_type)
    except ValueError:
        it = IntentType.GENERAL

    # The audit row is append-only and served by the dashboard: store redacted text only
    original_text, _ = _redact_pii(original_text)
    corrected_text, _ = _redact_pii(corrected_text)

    event = CorrectionEvent(
        event_id=str(uuid.uuid4()),
        agent_id=agent_id,
        session_id=session_id,
        original_text=original_text,
        corrected_text=corrected_text,
        was_modified=was_modified,
        action_taken=action,
        intent=DetectedIntent(intent_type=it, confidence=confidence),
        violations=[PolicyViolation(**v) for v in (violations or [])],
        confidence=confidence,
        latency_ms=latency_ms,
    )

    await audit_store.log_event(event)
    logger.info(f"Correction event logged: {event.event_id} (action={action.value})")

    if ctx:
        await ctx.info(f"Event {event.event_id} logged to audit trail")

    return {"event_id": event.event_id, "status": "logged"}


# --- MCP Resources ---


@mcp.resource("rules://compliance/{domain}")
async def get_compliance_rules(domain: str) -> str:
    """Active compliance rules the store holds for a domain (none is a valid answer:
    coverage facts, for example, are checked by the fact verifier, not by rules)."""
    lifespan = _lifespan_context()
    kg: KnowledgeGraphStore = lifespan["kg"] if lifespan else KnowledgeGraphStore()
    rules = await kg.get_rules_by_domain(domain)
    return json.dumps({"domain": domain, "rules": rules}, indent=2)


def _lifespan_context() -> dict[str, Any] | None:
    """The running server's shared stores, or None outside a request (a direct call).

    The resources take no `ctx` parameter on purpose: FastMCP registers a resource
    function that has any parameter, a `ctx` included, as a template, and a
    template without URI parameters can never be read.
    """
    try:
        return mcp.get_context().request_context.lifespan_context
    except (LookupError, ValueError):
        return None


@mcp.resource("metrics://corrections/summary")
async def get_correction_metrics() -> str:
    """Correction statistics summary from the audit store."""
    lifespan = _lifespan_context()
    if lifespan:
        audit_store: AuditStore = lifespan["audit_store"]
        return json.dumps(await audit_store.get_metrics(), indent=2)

    # Outside a request there is no audit store to read
    return json.dumps(
        {
            "total_validations": 0,
            "total_corrections": 0,
            "corrections_by_type": {},
            "average_confidence": 0.0,
            "average_latency_ms": 0.0,
        },
        indent=2,
    )


@mcp.resource("policies://active")
async def get_active_policies() -> str:
    """The policy documents behind the store's active rules, with their rule ids."""
    lifespan = _lifespan_context()
    kg: KnowledgeGraphStore = lifespan["kg"] if lifespan else KnowledgeGraphStore()
    return json.dumps(await kg.get_active_policies(), indent=2)


# --- Prompts ---


@mcp.prompt()
def review_correction(original: str, corrected: str, explanation: str) -> str:
    """Template for supervisor review of a correction."""
    return f"""Please review this autocorrection:

ORIGINAL OUTPUT:
{original}

CORRECTED OUTPUT:
{corrected}

EXPLANATION:
{explanation}

Questions to consider:
1. Is the correction appropriate and accurate?
2. Does it preserve the conversational tone?
3. Should any rules be adjusted based on this case?"""


# --- Authentication Middleware ---


class MCPAuthMiddleware(BaseHTTPMiddleware):
    """API key authentication middleware for the MCP HTTP transport.

    Checks for a valid API key in Authorization: Bearer <key> or X-API-Key header.
    Only applies to requests to the /mcp path. If mcp_api_key is empty (dev mode),
    authentication is disabled.
    """

    def __init__(self, app, api_key: str = ""):
        super().__init__(app)
        self.api_key = api_key

    async def dispatch(self, request: Request, call_next):
        # Skip auth if no key configured (dev mode)
        if not self.api_key:
            return await call_next(request)

        # Only authenticate /mcp path
        if not request.url.path.startswith("/mcp"):
            return await call_next(request)

        # Timing-safe compares on bytes (str compare_digest rejects non-ASCII)
        expected = self.api_key.encode()

        # Check Authorization: Bearer <key>
        auth_header = request.headers.get("authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:]
            if hmac.compare_digest(token.encode(), expected):
                return await call_next(request)

        # Check X-API-Key header
        api_key_header = request.headers.get("x-api-key", "")
        if hmac.compare_digest(api_key_header.encode(), expected):
            return await call_next(request)

        return JSONResponse(
            status_code=401,
            content={"detail": "Invalid or missing API key"},
        )


# --- Entry point ---


def main(argv: list[str] | None = None) -> None:
    """Run the MCP server: stdio with `--stdio`, otherwise streamable HTTP."""
    import argparse

    from autocorrector.logging_config import setup_logging

    parser = argparse.ArgumentParser(
        prog="autocorrector",
        description=(
            "Neurosymbolic Autocorrector MCP server. Without --stdio it serves "
            "streamable HTTP on AUTOCORRECTOR_HOST:AUTOCORRECTOR_PORT "
            "(default 127.0.0.1:8000); AUTOCORRECTOR_MCP_API_KEY enables auth."
        ),
    )
    parser.add_argument("--stdio", action="store_true", help="serve over stdio instead of HTTP")
    args = parser.parse_args(argv)

    setup_logging()

    transport = "stdio" if args.stdio else "streamable-http"

    settings = get_settings()

    logger.info(f"Starting MCP server (transport={transport})")
    if transport == "stdio":
        mcp.run(transport="stdio")
    else:
        # Apply auth middleware for HTTP transport
        if settings.mcp_api_key:
            logger.info("MCP authentication enabled")

        starlette_app = mcp.streamable_http_app()
        starlette_app.add_middleware(MCPAuthMiddleware, api_key=settings.mcp_api_key)

        import uvicorn

        uvicorn.run(starlette_app, host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
