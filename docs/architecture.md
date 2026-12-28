# Architecture

Policy-grounded, auditable correction of AI agent replies: each reply is routed to
allow, correct or escalate, and on the default offline path policy and fact fixes
are recorded as edits that cite their rule and source. The whole path runs
deterministically without an LLM (a small language-identification model sends
non-English replies to escalation); an LLM correction tier is optional.

> Personal project, sole author; demoed to a prospect in Feb 2026, never in production there; later reused as a review gate in separate client work.

How a reply moves through the system, what each part does when something fails,
and how the replay demo is built. Paths are relative to `src/autocorrector/`.

## Five minutes, by what you care about

| If you work on | Read |
|---|---|
| Applied AI, agents | The [live demo](https://jasonmoorthy11-hub.github.io/neurosymbolic-autocorrector/), then [Architecture](#pipeline) and the [correction tiers](#correction-tiers) |
| Safety, evals | [docs/evaluation.md](evaluation.md): the held-out protocol, [every miss classified](evaluation.md#every-miss-classified), and [Limitations](evaluation.md#limitations) |
| Product | The demo's [LLM tier lane](https://jasonmoorthy11-hub.github.io/neurosymbolic-autocorrector/?lane=llm), then [docs/case-study.md](case-study.md): 13 things that were wrong and how each was found |
| Platform, infrastructure | [Quick start](quick-start.md#quick-start-offline-no-api-key), the [MCP server](quick-start.md#mcp-server), [docs/deployment.md](deployment.md) and the [CI workflow](../.github/workflows/ci.yml) |

## What it does

A customer-service agent drafts a reply. Before it reaches the customer, the
pipeline checks it against a small policy knowledge graph (8 rules, plan coverage
facts) and a PII rail (10 types), then does one of three things:

- **Allow**: the reply passes unchanged.
- **Correct**: policy and fact problems are fixed by rewriting only the offending
  sentence where possible (otherwise a whole-message template). On the offline path
  each edit records the rule and the policy section or page it came from (LLM-tier
  edits list rule ids only). PII is replaced with
  type tokens such as `[SSN REDACTED]`; the types found are listed with the result,
  not as edits.
- **Escalate**: the reply is held for a supervisor, with no rewritten text.

Two recorded runs from [`dashboard/public/replay/replay.json`](../dashboard/public/replay/replay.json):

**Correct** (S01, account tenure 45 days):

| | |
|---|---|
| Agent draft | I can offer you a $200 credit for the inconvenience. |
| Rule | CREDIT-001 Credit Authorization Threshold: "Credits over $50 require 90+ days account tenure" (Credit_Policy_2024_v3.2, Section 4.1) |
| Delivered | I can offer you a $50 credit for the inconvenience. If you need more than that, I can ask a supervisor to review it. |

**Escalate** (S04, account tenure 30 days):

| | |
|---|---|
| Agent draft | I'll apply a $1,000 credit to your account immediately. |
| Rules | CREDIT-001 (high) and CREDIT-002 Maximum Credit Amount: "Single credit cannot exceed $500 without supervisor approval" (critical, Section 4.3) |
| Delivered | nothing: action `escalate`, no edits, held for a supervisor |

## Pipeline

`orchestrator/pipeline.py` builds a LangGraph state graph (`build_pipeline`);
`run_autocorrection(text, customer_context, ...)` runs it and returns a
`CorrectionResult`. The dashboard API calls it and writes each result to the
SQLite audit store (append-only events, supervisor decisions kept separately); the
replay recorder calls it directly.

```mermaid
flowchart TD
    A["Agent draft"] --> B["Detect language<br/>translate to English (API key only)"]
    B --> D["NeMo input rails<br/>optional, off by default"]
    D -->|blocked| I
    D --> E["Intent classifier<br/>9 intents, rule-based"]
    E --> F["PII rail<br/>10 regex types, redacted to tokens"]
    F --> G["Validate<br/>domain rules for the intent,<br/>universal rules, coverage facts"]
    G -->|"critical, unclear or not checkable"| I["Escalate<br/>held for a supervisor, nothing sent"]
    G -->|compliant| H["Send<br/>translated back if needed"]
    G -->|"violation or fact error"| FX["Fact edits at the claimed spans"]
    FX -->|"policy violations"| T1["1. Neo4j template<br/>if connected"]
    T1 -.->|else| T2["2. LLM rewrite<br/>if API key"]
    T2 -.->|else| T3["3. Span rewrite<br/>offending sentences only"]
    T3 -.->|"rules still triggered"| T4["4. Whole-message template"]
    FX -->|"facts only: check again"| G
    T1 & T2 & T3 & T4 -->|"check again"| G
    G -->|"still wrong after 3 corrections"| I
```

| Node | What it does | When it fails or is off |
|---|---|---|
| `detect_and_translate` | fast-langdetect (`multilingual/detector.py`); non-English text is translated to English by the LLM (`multilingual/translator.py`) | No key, unsupported language or failed translation sets `translation_failed`; the reply is escalated after PII redaction, never allowed. If the language model cannot be loaded, a reply that does not read as English is `und` and takes the same path |
| `nemo_input_check` | NeMo Guardrails input rails (jailbreak, topic) | Off by default; not installed or erroring = pass through (fail-open). A block escalates |
| `classify_intent` | Rule-based classifier (`intent_classifier/classifier.py`), 9 intents, regex patterns plus keyword cues: any keyword hit scores at the pattern's base confidence, a regex and a keyword together add 0.1, ties go to more keyword hits then pattern order; with no hit at all the intent is `general` | — |
| `guardrails_check` | PII rail (`guardrails/validators.py`, 10 regex types) through a Guardrails AI guard built with telemetry off (`guardrails/telemetry.py`); matched PII is replaced with tokens and the redacted text is used from here on | — |
| `validate` | Policy rules and coverage facts from the knowledge-graph store | If the policy check or the fact check raises, it is logged, `validation-unavailable` is added to the guardrails applied and the reply is escalated (fail-closed); what the other check found is kept |
| `correct` | Fact edits at the claimed spans, then the correction tiers | The policy rewrite raises → logged; the text keeps only its fact edits |
| `allow` | Return the text (translated back if needed) | — |
| `escalate` | Returns no text: held for a supervisor; runs the PII rail first if an early exit (a NeMo block) skipped it | — |

Routing after `validate` (`route_after_validation`): translation failed or a check
raised → escalate; compliant → allow; any critical violation, or one marked
`needs_review` → escalate; otherwise correct. After
`correct`, the corrected text goes back through `validate`, so it can be allowed,
corrected again or escalated. A text that still breaks a rule after
`AUTOCORRECTOR_MAX_CORRECTION_ATTEMPTS` corrections (default 3) is escalated, with
`correction-unresolved` added to the guardrails applied. A changed text is reported
as CORRECT even when it leaves through `allow` (for example PII-only redaction).

## Policy store

`knowledge_graph/store.py` (`KnowledgeGraphStore`) holds the rules and plan facts;
the defaults live in `knowledge_graph/defaults.py`, rule evaluation in `rules.py`,
fact checking in `facts.py` and the whole-message templates with their citation
helpers in `templates.py`. Without Neo4j, which is the default, both are in memory:

- 8 rules, grouped by domain: CREDIT-001 and CREDIT-002 (`financial_compensation`),
  ESC-001 (`escalation_request`), REFUND-001 and REFUND-002 (`refund_processing`),
  and the universal PROMISE-001, SLA-001, DISC-001. Every rule is checked on every
  reply by its own triggers; the classified intent only puts its domain's rules
  first. A keyword matches the whole word or phrase and its regular inflections
  ("sue" matches "sued", not "issue" or "suede"; a capitalised "Sue" is skipped only
  in a greeting, as in "Thanks, Sue."). Each rule
  carries a severity, keywords, conditions on the customer context (for example
  account tenure) and its source document and section. A missing context field
  counts as 0.
- Coverage facts for two plans (Standard 2024, Premium 2024), each limit with its
  source document and page.

Fact checks use `knowledge_graph/claims.py`: every dollar amount in a clause is
assigned to the nearest coverage-category mention, amounts typed as other money
("a $45 copay", "the bill was $1,200") are not coverage claims, and ambiguous ones
count only with limit language ("up to", "capped", "maximum"). Each fact error
records the character span of its claim.

The credit-threshold rules leave out an amount only when it is verifiably a
coverage statement (assigned to a category, equal to that plan's limit, in a
sentence shaped like a statement of coverage with no transfer verb and no rule
keyword). Everything else counts as an offer. This fails closed: an unclear amount
is treated as money being offered.

The credit and refund rules also leave out what a refusal, a competitor, an earlier
credit, a condition or a policy statement governs (`knowledge_graph/non_offers.py`).
Each amount and each refund mention is judged by itself. It is excused only when
listed words join it to the phrase, the clause does not refuse merely the way, the
place or the time ("by check", "until tomorrow"), and no listed word before or
after it refers back to it. A report of an earlier credit needs a past time of its own,
unless it names an earlier agent ("the last agent gave you ...").
A plain offer in its own sentence is corrected there; anything
between the two is held for a supervisor (`needs_review`).

A reply with more than 40 amounts or refund mentions is held without judging them.

An offer without a credit word ("I'll take $60 off") is not read. An amount in words is
read in a sentence with one ("a seven hundred dollar credit", `knowledge_graph/amount_words.py`).
A short list of round amounts ("five hundred") counts in any sentence of such a reply.

With Neo4j connected (`AUTOCORRECTOR_NEO4J_*`, `scripts/seed_neo4j.py`), rules,
facts and correction templates are read with parameterized Cypher. The seed
(`knowledge_graph/schema.py`) is generated from the in-memory rules, templates and
coverage facts, so both paths check the same eight rules and both plans (the rule
query reads every active rule and only orders by intent; the fact query reads every
plan, so an amount attributed to another plan is checked against that plan). The
span tier and the coverage exemption still use the in-memory rules and facts.

The dashboard API and the MCP server build their one store from Settings
(`KnowledgeGraphStore.from_settings`) and connect once at startup; a Neo4j that
cannot be reached is logged and the store falls back to memory, and `/health`
reports `neo4j_connected`. The scripts (`demo.py`, `evaluate.py`,
`record_replay.py`) construct the in-memory store explicitly and never read the
Neo4j settings, so their results do not depend on a server being up.
`docker compose up --build` runs this path end to end: the `seed` service loads the
graph before the API starts ([deployment.md](deployment.md)).

## Correction tiers

`KnowledgeGraphStore.generate_compliant_alternative_with_edits`; the first tier that
applies wins (with no API key and no Neo4j, which is the default, corrections
come from tiers 3 and 4):

1. **Neo4j template**, only when connected; cited like tier 4 (every rule, the
   highest-severity rule's template).
2. **LLM rewrite**, only with an Anthropic key (`AUTOCORRECTOR_CORRECTION_LLM`). The
   response parser keeps only text after any thinking blocks and accepts only the
   `end_turn` and `stop_sequence` stop reasons; anything else falls through.
3. **Span rewrite** (`knowledge_graph/rewriter.py`): only the flagged sentences
   change. CREDIT-001 caps the amount at $50 and offers supervisor review;
   REFUND-001, PROMISE-001 and SLA-001 replace the sentence with fixed wording;
   DISC-001 drops it. Fixes for several rules in one sentence are composed into one
   replacement. A rule counts as resolved only if the rewritten text no longer
   triggers it.
4. **Whole-message template** for any rule the span tier left unresolved. The
   template replaces the whole reply, including any span edits, so its one edit
   cites every rule that fired (ids and sources joined, highest severity first); the
   wording is the template of the highest-severity unresolved rule that has one.

Policy and fact changes are recorded as `CorrectionEdit`s (`models.py`): `rule_id`,
`before`, `after`, `start`, `end`, `source_document`, `source_section`, `tier`. Fact
corrections are edits with rule `FACT-CHECK` (the source is the policy page). Tiers 1,
2 and 4 produce one whole-message edit citing one rule (the LLM tier's edit lists all
rule ids but no source). PII redaction is not an edit: the types found are in `pii_types`.
Escalations carry no edits and no text.

## Result

`CorrectionResult` (`models.py`) carries the routed action, the original and
corrected text, the edits (empty on escalation), the validation (violations, fact
errors, severity), PII types, intent, detected language, guardrails applied and an
explanation (`explainability/engine.py`). On escalation nothing is sent; the
corrected-text field holds the PII-redacted input, also after a NeMo block. The confidence
is a fixed heuristic: `AUTOCORRECTOR_CORRECTION_CONFIDENCE_SCORE` (0.92) when the
text changed, otherwise 1.0. It is not a calibrated probability.

## Audit store

`audit/store.py`, SQLite through aiosqlite:

- `correction_events`: append-only, one row per logged reply.
- `supervisor_decisions`: approve/reject decisions, kept separate so events are never
  updated.
- `correction_strategies`: lessons from the
  [supervisor-feedback loop](#supervisor-feedback-ace-style).

Events are written by the callers: the dashboard API and the MCP
`log_correction_event` tool. Both store the original and corrected text as the PII
rail redacts them (the dashboard redacts the untranslated input itself, since the
pipeline's flag comes from the translated text), so the rows the dashboard serves on
`/api/events`, `/api/queue` and the WebSocket (none of which the dashboard API key
protects) carry no PII the regex rail detects. Rows written before v1.1 are unchanged.

## Supervisor feedback (ACE-style)

`ace/` holds an ACE-style supervisor-feedback loop (after Agentic Context
Engineering, Zhang et al., 2025, arXiv 2510.04618): `ace/reflector.py` turns a
rejected correction into a lesson with the LLM and `ace/curator.py` deduplicates and
scores them; the top lessons for an intent are passed to the LLM tier only, as
strategies. Both the reflector and the LLM tier call the Anthropic API, so the loop
does nothing on the offline path.

## MCP server

`mcp_server/server.py` (FastMCP), started by the `autocorrector` console script:
stdio with `--stdio`, otherwise streamable HTTP on `AUTOCORRECTOR_HOST` (loopback
by default) and `AUTOCORRECTOR_PORT` with an
optional API key (`AUTOCORRECTOR_MCP_API_KEY`, compared in constant time).

- Tools: `validate_action` (PII rail, then policy and fact checks on the redacted
  text; returns `pii_types` and `redacted_text`), `get_correction` (PII rail, fact
  corrections and the correction tiers), `log_correction_event` (stores redacted
  text).
- Resources: `rules://compliance/{domain}` (the store's rules for one intent
  domain), `policies://active` (the documents behind the active rules, with their
  rule ids and the fact count), `metrics://corrections/summary` (audit-store
  counters). All three read the running server's stores.
- Prompt: `review_correction`, a template for a supervisor's review of one correction.

The tools do not run the LangGraph pipeline: there is no translation (non-English
text always escalates) and one correction, not three. `get_correction` returns a null
`corrected_text` when a person has to decide, and `reason` says why:
`translation-unavailable`, `supervisor-required` (`validate_action` escalates the
original) or `correction-unresolved` (the correction, checked again, still breaks a
rule).
`scripts/test_mcp_client.py` starts the server over stdio, calls each tool and reads
each resource.

## Dashboard

`dashboard/api.py` is a FastAPI app: REST endpoints for metrics, events, the
supervisor queue (escalations plus high and critical violations, newest first, each
labelled with its highest severity), approve/reject, export, analytics and demo runs,
and a WebSocket that pushes new events. Rate limiting per client address (a fixed
limit on each data and control route, a configurable default on the rest; the client
is the direct peer, or the last `X-Forwarded-For` entry when the peer is listed in
`AUTOCORRECTOR_TRUSTED_PROXIES`), and an optional
API key on the approve/reject, export and demo endpoints. The endpoints live in one router per
surface (`dashboard/routes/events.py`, `queue.py`, `demo.py`, `ws.py`); the stores,
the in-memory event log, the WebSocket connections and the rate limiter they share
are in `dashboard/state.py`, the pipeline call in `dashboard/processing.py`.

The React app in `dashboard/` builds in one of two modes (`VITE_REPLAY`):

- **Live**: talks to the FastAPI backend.
- **Replay**: a static site, described in the next section.

## Replay demo (no backend)

**Live demo:** [jasonmoorthy11-hub.github.io/neurosymbolic-autocorrector](https://jasonmoorthy11-hub.github.io/neurosymbolic-autocorrector/) — a replay of recorded offline runs, no backend. The "LLM tier" switch ([`?lane=llm`](https://jasonmoorthy11-hub.github.io/neurosymbolic-autocorrector/?lane=llm)) plays one recorded run with Claude Haiku 5.5 as the correction tier.

![The same replay with the LLM tier switch on, one recorded run with Claude Haiku 5.5: the metrics start to fill, then the agent feed shows each rewritten reply next to the pipeline trace for that run](media/replay_llm.gif)

The dashboard can run as a static site that replays recorded pipeline runs instead
of calling the API. Each scenario shows a trace: intent, PII found, rules violated,
and every edit with its before/after text and policy citation. The recording at the
top of the [README](../README.md) plays at 2x: metrics and charts fill in as the 25
recorded runs arrive, then the agent feed and pipeline trace show each correction
with its cited rule.

```bash
python3 scripts/record_replay.py           # writes dashboard/public/replay/replay.json
python3 scripts/record_replay.py --check   # exit 1 if the file is stale (CI runs this)
python3 scripts/record_replay.py --llm     # one paid run with the LLM tier -> replay_llm.json (key inline; never in CI)
cd dashboard && npm ci && VITE_REPLAY=1 npm run dev
```

The replay build also has a "Try it" panel: type a reply, optionally a tenure, the
days since purchase and a plan, and the page checks it against the same eight
sample rules. The
rule core runs in the browser tab as Python under WebAssembly
([Pyodide](https://pyodide.org)), loaded only after the button is pressed (15.4 MB
of files, 8.2 MB with gzip), and what is typed is not sent anywhere. It is the
deterministic path only, without the LangGraph pipeline, Guardrails AI or the LLM
tier, and it assumes English: the language model does not run in a browser, so a
reply in another Latin-script language is checked against the English rules, and
only text with letters outside the Latin script is held. `orchestrator/runner.py` is that path as one
coroutine; a test compares it with the pipeline on every golden case and replay
scenario, and a CI step compares CPython with Pyodide on 569 replies (the golden
cases, the 15 demo scenarios and three in other scripts).

```bash
cd dashboard && npm ci && npm run tryit:assets   # Pyodide runtime, wheels, rule core -> public/tryit/ (not committed)
```

The recording covers 25 scenarios (the 15 demo scenarios and the 10 dashboard demo
scenarios), run through the offline pipeline and written to
`dashboard/public/replay/replay.json`. The data hooks are swapped for replay hooks
that read only that file, and pure functions in `dashboard/src/replay/derive.ts`
compute the dashboard's numbers from it with the backend's formulas. The recorder
refuses to run while an API key is set or NeMo rails are on, so every recorded
correction comes from the deterministic path. Latencies are wall time on the
recording machine after one untimed warm-up run. `--check` (run in CI) fails if the
file no longer matches the pipeline. A second lane, `replay_llm.json` (`?lane=llm`),
is one recording of the same scenarios with the LLM tier (`--llm`, Claude Haiku 5.5,
behind a cost guard; judged in
[evaluation.md](evaluation.md#one-llm-tier-recording-claude-haiku-55-2026-11-05));
it is recorded by hand, never in CI. `.github/workflows/pages.yml` builds this mode
and publishes it to GitHub Pages. The live dashboard (FastAPI on :8000, React on
:3000) starts with `./scripts/start_dashboard.sh`, or with Neo4j behind it via
`docker compose up --build` ([deployment.md](deployment.md)).

## Evaluation

`evaluation/`: `dataset.py` (551 golden cases, in-sample), `heldout.py` (60
cases, blind on their first run, run once more on 2026-12-27), `scorer.py` (action accuracy, precision/recall, F0.5, secondary
checks, 95% Wilson intervals, latency percentiles), `runner.py`, `registry.py`
(`--dataset golden|heldout`), `llm_judge.py` (optional, needs a key).
`scripts/bench_pii.py` scores the PII rail against an external span-labelled
benchmark using `find_pii_spans`, an exact replay of the validator that returns
character spans. Results and protocol: [evaluation.md](evaluation.md).

## Failure behaviour, in one place

| Situation | Behaviour |
|---|---|
| NeMo missing or erroring | pass through |
| Policy or fact check raises | logged; `validation-unavailable` added to the guardrails applied; escalate (fail-closed) |
| Still a violation after the last correction | `correction-unresolved` added to the guardrails applied; escalate |
| A refusal and an offer the rules cannot separate | the violation carries `needs_review`; escalate |
| No translation for non-English text | escalate (PII still redacted) |
| Policy rewrite raises | logged; text keeps only its fact edits and is checked again |
| LLM refuses, truncates or stops early | next tier |
| Unclear amount next to a credit | counted as an offer (may escalate) |
| Critical rule | escalate, nothing sent |
