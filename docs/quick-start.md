# Run it yourself

[![CI](https://github.com/jasonmoorthy11-hub/neurosymbolic-autocorrector/actions/workflows/ci.yml/badge.svg)](https://github.com/jasonmoorthy11-hub/neurosymbolic-autocorrector/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](../LICENSE)

## Quick start (offline, no API key)

Python 3.12 to 3.14 (CI runs 3.12 and 3.14). Python 3.15 is refused at install:
one dependency of `guardrails-ai` does not build there yet. If `python3` is newer,
create the environment with `python3.14 -m venv .venv`.

```bash
git clone https://github.com/jasonmoorthy11-hub/neurosymbolic-autocorrector.git
cd neurosymbolic-autocorrector
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,langgraph,guardrails]"   # or: uv venv && uv pip install -e ".[dev,langgraph,guardrails]"

python3 scripts/demo.py       # 15 scenarios, step by step and through the full pipeline
python3 scripts/evaluate.py   # golden set
```

`".[all,dev]"` adds the Neo4j driver. An Anthropic key in `AUTOCORRECTOR_ANTHROPIC_API_KEY`
enables the LLM correction tier and translation; nothing below needs one.

The first reply the language detector has to read (four or more words, or a
shorter one with an accented letter or an amount) makes `fast-langdetect`
download its model once (`lid.176.bin`, 131 MB, into `FTLANG_CACHE` or the
system temp directory). Without a network that download fails and is tried
again on each such reply. A reply is then read as English only if it is plain
ASCII, carries two or more of 45 common English words, and those words
are at least a fifth of it; any other reply is marked `und` (undetermined) and
escalated. That is strict on purpose: while the model is missing, 193 of the
517 golden replies (37%) are held, ordinary English among them ("Your previous
refund has already been completed."), and no foreign reply is checked against the English
rules beyond the cases listed under [Limitations](evaluation.md#limitations).

The MCP server alone needs no extras: `pip install -e .` and `autocorrector
--stdio`. It then runs the PII patterns directly instead of inside a Guardrails
AI guard, with the same redacted text. The other parts are extras:
`[langgraph,guardrails]` for the pipeline (it imports both), `[dashboard]` for
the dashboard API (it brings those two with it), `[llm]` for the Anthropic
correction tier and translation (a key without it is ignored with a warning),
`[neo4j]`. `[dev]` includes `[dashboard]` and `[llm]`, so the
command above installs what the tests, the dashboard and the scripts use, apart
from `scripts/seed_neo4j.py` (`[neo4j]`) and the Presidio comparison (`[bench]`).

## MCP server

The package installs an `autocorrector` command that serves three tools
(`validate_action`, `get_correction`, `log_correction_event`), three resources
(`rules://compliance/{domain}`, `policies://active`, `metrics://corrections/summary`)
and one prompt (`review_correction`) over the Model Context Protocol.

```bash
autocorrector --stdio                                    # stdio transport
autocorrector                                            # streamable HTTP on 127.0.0.1:AUTOCORRECTOR_PORT (default 8000, which the dashboard API also uses: change one to run both; AUTOCORRECTOR_HOST=0.0.0.0 to listen on every interface); AUTOCORRECTOR_MCP_API_KEY enables auth
claude mcp add autocorrector -- autocorrector --stdio    # add to Claude Code
npx @modelcontextprotocol/inspector autocorrector --stdio
python3 scripts/test_mcp_client.py                       # client check over stdio: calls each tool, reads each resource
```

The MCP tools redact PII, check policy and facts and apply corrections, but they do
not translate: non-English text always escalates there.

To register the server in a project, put this in a `.mcp.json` file at the project
root (the repo does not ship one):

```json
{"mcpServers": {"autocorrector": {"command": "autocorrector", "args": ["--stdio"]}}}
```

## Configuration

Environment variables (prefix `AUTOCORRECTOR_`) or a `.env` file; see `.env.example`.

| Variable | Default | Description |
|----------|---------|-------------|
| `AUTOCORRECTOR_ANTHROPIC_API_KEY` | (empty) | Enables the LLM correction tier and translation |
| `AUTOCORRECTOR_CORRECTION_LLM` | `claude-opus-5-5` | Model for LLM corrections |
| `AUTOCORRECTOR_DEFAULT_LLM` | `claude-sonnet-5-5` | Model for translation |
| `AUTOCORRECTOR_NEO4J_URI` | (empty) | Neo4j connection URI (optional); when set, the dashboard API and MCP server connect at startup and fall back to memory if it is unreachable |
| `AUTOCORRECTOR_NEO4J_USER` / `_PASSWORD` | (empty) | Neo4j credentials |
| `AUTOCORRECTOR_NEO4J_DATABASE` | `neo4j` | Database the store and the seed script use |
| `AUTOCORRECTOR_NEMO_RAILS_ENABLED` | `false` | NeMo input rails. Needs the `[nemo]` extra (`nemoguardrails` and `langchain-openai`) and an OpenAI key in `OPENAI_API_KEY`: `configs/nemo/config.yml` runs the rails on OpenAI `gpt-3.5-turbo`. The tests cover it with mocks only, and the evaluation and the replay recordings run with it off, so this path is not verified end to end here |
| `AUTOCORRECTOR_GUARDRAILS_TELEMETRY` | `false` | Guardrails AI telemetry, off unless opted in |
| `AUTOCORRECTOR_MAX_CORRECTION_ATTEMPTS` | `3` | Correct-then-revalidate rounds |
| `AUTOCORRECTOR_MCP_API_KEY` | (empty) | Auth for the MCP HTTP transport |
| `AUTOCORRECTOR_DASHBOARD_API_KEY` | (empty) | Auth for dashboard approve/reject, export and demo endpoints |
| `AUTOCORRECTOR_AUDIT_DB_PATH` | `autocorrector_audit.db` | SQLite audit store |
| `AUTOCORRECTOR_CORS_ORIGINS` | `["http://localhost:3000"]` | Allowed CORS origins |
| `AUTOCORRECTOR_TRUSTED_PROXIES` | `[]` | Reverse proxies (addresses or CIDRs) whose `X-Forwarded-For` names the client for dashboard rate limiting; empty means the header is never read |
| `AUTOCORRECTOR_HOST` | `127.0.0.1` | Address the MCP HTTP server binds; `0.0.0.0` to listen on every interface |
| `AUTOCORRECTOR_PORT` | `8000` | Port of the MCP HTTP server (the `autocorrector` command). The dashboard API's port is uvicorn's `--port` (8000 in `scripts/start_dashboard.sh` and the Docker image) |

## Development

```bash
python3 -m pytest --ignore=tests/test_neo4j_integration.py   # the 16 Neo4j tests wipe their database and need an opt-in (docs/deployment.md)
ruff check src tests scripts && ruff format --check src tests scripts
cd dashboard && npm test                                      # vitest
```

CI ([`.github/workflows/ci.yml`](../.github/workflows/ci.yml)) runs the tests, lint and
the replay drift check offline on Python 3.12 and 3.14, and lints, tests and builds
the dashboard (the build in both live and replay modes, and the try-it core under
Pyodide against CPython). It also runs the 16 Neo4j
integration tests against a disposable Neo4j service and builds both Docker images.
No secrets are used.

## Project structure

```
src/autocorrector/
├── intent_classifier/   rule-based intent detection (9 types)
├── guardrails/          PII rail (10 types), Guardrails AI wrappers, NeMo input rails
├── knowledge_graph/     policy rules + coverage facts (in-memory, optional Neo4j), correction tiers, span rewriter;
│                        ingestion.py and retriever.py are experimental and not on the correction path
├── orchestrator/        LangGraph pipeline
├── multilingual/        language detection + LLM translation
├── ace/                 supervisor-feedback reflector and curator
├── audit/               SQLite audit store (append-only events, separate decisions)
├── dashboard/           FastAPI REST + WebSocket
├── mcp_server/          MCP tools and resources
├── evaluation/          golden and held-out sets, Wilson scoring, runner, LLM judge
└── explainability/      human-readable correction reasoning
dashboard/               React 19 + TypeScript dashboard (live or replay)
scripts/                 demo, evaluate, bench_pii, record_replay, MCP client check
docs/                    quick start, evaluation, architecture, case study, deployment
```

## License

MIT, see [LICENSE](../LICENSE).
