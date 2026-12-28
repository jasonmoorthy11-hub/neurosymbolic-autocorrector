# Changelog

One entry per release tag (`vX.Y`; the version's patch number stays 0); each line
under a release is that tag's own message.
The version number lives in `src/autocorrector/__init__.py` (`__version__`), which
the package metadata, the dashboard API and `/health` read.

## [1.8] - 2026-12-28

- A refusal no longer switches off the credit and refund rules for the whole
  reply. "I cannot offer a refund. I can give you a $1,000 credit instead." passed;
  so did the same with a competitor, an earlier credit, a condition or a policy
  statement in it. Each amount and each refund is now judged by itself
  (`knowledge_graph/non_offers.py`). What the rules cannot separate is held for a
  supervisor (`needs_review` on the violation).
- An amount written in words is read in a sentence with a credit word ("a seven
  hundred dollar credit"); before, only a short list of round amounts was
  (`knowledge_graph/amount_words.py`).
- A reply that still breaks a rule after the last correction is held
  (`correction-unresolved`). It was sent without another check. The MCP tool
  `get_correction` checks its result too: `corrected_text` is null when it still
  breaks a rule, and also when `validate_action` escalates the original.
  `reason` says why, and `is_compliant` is true when the returned text is compliant. It corrects what its own check finds,
  not the list the caller passes, which could change a reply that was fine.
- The held-out set and the ABCD turns were run once more, old rules against new: no
  held-out case changed; on ABCD 13 new flags, none lost (`docs/evaluation.md`).
- Golden set v3.6: 34 rows for the refusal repair (RS-001 to RS-034), 551 cases in
  all. The v1.7 rules get 11 of the 34 right. The 517 older cases keep their outputs.
- Dashboard development tooling: cross-spawn 7.1.2, typescript-eslint 8.77.0
  (with minimatch 11.0.21) and parse5 8.1.1, which clears every `npm audit`
  finding. None of these packages is in the built dashboard.
- es-toolkit 1.54.0 (used by the charts), which repairs a high-severity advisory
  (GHSA-mc5p-3gj7-h877) in versions before 1.53.1.

## [1.7] - 2026-11-16

- The replay demo has a "Try it" panel: a typed reply is checked in the browser
  tab by the rule core running as Python under WebAssembly (Pyodide 314.0.8,
  loaded after a button press: 15.4 MB of files, 8.2 MB with gzip; about 10 s to
  the first result on a throttled "Fast 4G" connection, about 1 s on a local
  one). Nothing typed leaves the page. It assumes English, because the language
  model does not run in a browser, and holds only text with letters outside
  the Latin script. The form sends a tenure, days since purchase and a plan.
  The runtime is not committed: the build copies it from the pinned `pyodide`
  package and downloads six wheels, each checked against the sha256 in
  Pyodide's lockfile. CI compares CPython with Pyodide on all 517 golden cases,
  the 15 demo scenarios and three replies in other scripts.
- `orchestrator/runner.py`: the deterministic path (language check, intent, PII
  redaction, policy and fact checks, span and template corrections,
  revalidation, escalation) as one coroutine, `run_deterministic`, that imports
  only pydantic and cachetools besides the package. A test compares its result
  with the LangGraph pipeline's on all 517 golden cases and the 25 replay
  scenarios. With `assume_english=True` it skips language detection and holds
  only text with letters outside the Latin script (which includes signs such
  as µ and Ω).
- Language detection without its model no longer reads everything as English.
  On a first run with no network the 131 MB model cannot be downloaded, and a
  French or Spanish reply was then checked against the English-only rules,
  which pass it. Now a reply is English only if it is plain ASCII, carries two
  or more common English words and those words are at least a fifth of it;
  anything else is `und` and is escalated (pipeline: `translation-unavailable`;
  MCP tools: escalate). One warning is logged. Nothing changes when the model
  returns a result. The cost, while the model is missing: 193 of the 517 golden
  replies are held (162 of them should be allowed or corrected), for example
  "Your previous refund has already been completed." The MCP `validate_action`
  tool now detects the language once per call, not twice.
- Installed with no extras (`pip install .`), the package now gives a working
  MCP server. `autocorrector --help` failed there with `ModuleNotFoundError:
  guardrails`, because the server imported the Guardrails AI wrapper at start.
  The PII patterns and span functions moved to `guardrails/pii.py`, which
  imports nothing outside the standard library; the server runs them inside a
  Guardrails AI guard when the `[guardrails]` extra is installed and directly
  when it is not. The redacted text is the same either way (checked on every
  golden case). `guardrails/validators.py` still exports the four public names
  (`PII_TYPES`, `detect_pii_types`, `find_pii_spans`, `redact_spans`); the
  pattern table itself is `pii._PII_PATTERNS`. A guardrails-ai that is present
  but fails on import, whatever it raises, also falls back to the plain
  patterns, with one warning.
- The base install is what the MCP server needs (41 packages on Python 3.14,
  pip included, down from 62). FastAPI, slowapi and `uvicorn[standard]` moved to a new
  `[dashboard]` extra, and the Anthropic and OpenAI clients to a new `[llm]`
  extra. `[dashboard]` brings `[langgraph]` and `[guardrails]` with it, because
  the API runs the pipeline. `[dev]` and `[all]` include both new extras, so `pip install -e
  ".[dev,langgraph,guardrails]"` and the Docker image install what they did
  before. An Anthropic key without `[llm]` is ignored with a warning: the LLM
  tier and translation are skipped, and a foreign reply is escalated.
- The wheel no longer contains the held-out set (`evaluation/heldout.py`); the
  repository and the sdist still do. `evaluation/registry.py` offers the golden
  set alone when the file is absent. `scripts/check_wheel.py` checks a built
  wheel (server and entry point in, held-out set and tests out, no optional
  package among the base requirements), and a CI job builds the wheel, installs
  it with no extras and runs `autocorrector --help` and the MCP client against it.
- Prepared for publishing, nothing published: `server.json` for the MCP
  registry (schema 2025-12-11; stdio, PyPI package, "8 sample policy rules of a
  fictional company"), the `mcp-name` marker in the README, `readme` and
  project URLs in the package metadata, and `.github/workflows/publish.yml`,
  which runs only when started by hand and can upload only once a PyPI trusted
  publisher is registered for it. It builds a tag only, and stops unless the
  built version is a final release that the tag names. The command also
  installs under the project name (`neurosymbolic-autocorrector`), which is the
  name `uvx neurosymbolic-autocorrector` looks for.
- Dashboard build and lint tooling updated within its current major versions
  (vite 7.3.8 and the packages `npm audit fix` moves, among them esbuild 0.27
  to 0.28 and one new development package, `@humanfs/types`); `npm audit` then
  reports no high-severity finding. Seven moderate ones remain in the linter's
  dependency chain (minimatch under typescript-eslint).

## [1.6] - 2026-11-11

Known weaknesses found since v1.5, fixed here unless a line says "Not fixed":

- A rule keyword matched any word that started with it, and a keyword that is also a
  name: "Thanks, Sue. Your order shipped this morning." and "Those suede boots are
  back in stock." were escalated as legal threats (ESC-001); "creditor", "always
  willing", "you'll nevertheless" and "between you and Medicare" triggered other
  rules. Keywords now match the word or phrase itself plus regular inflections.
  "Sue" is read as a name only in a greeting ("Thanks, Sue.", "Hi Sue, …");
  anywhere else it still escalates, so "Sue will call you back" is still held. Wordings the prefix match used to catch are now keywords of their own
  ("refundable", "by next weekend", "offer your", "internal tooling", "internal
  processing", "accept/process the returned"); other derived forms no longer
  match. `scripts/audit_keywords.py` lists what each keyword matches in a
  dictionary. v1.5 gets 428 of the first 434 cases in golden set v3.4 right; the 13
  new rows (GAP-012 to GAP-024) are in-sample regression rows. Coverage categories
  in fact checks are matched the same way ("specialist copayment" is now an
  alias so it is still checked). A seeded Neo4j
  database needs `scripts/seed_neo4j.py` run again to get the new keywords.
- The email pattern was quadratic on long text with dots or dashes and no "@": a
  40,000-character reply took about 3.7 s in the PII rail, now about 5 ms. A
  slowdown, not a hang. A redacted address now includes punctuation attached to
  its front (".john@example.com"). On the external PII benchmark the English
  output is identical; over all languages one French address is now redacted in
  part instead of missed (two more predictions, one of them correct), which leaves
  every headline percentage as it was.
- `docs/case-study.md` quoted the golden set as 410/410 without saying that was the
  set at the time of the held-out run; a test now checks the places that state the
  current golden-set size against the dataset.
- The golden suite noticed only 43 of 104 single changes to the rules: most rows
  stack several keywords of a rule, and no row sat next to the 30-day refund
  boundary. `scripts/mutate_policy.py` measures this; 56 rows (PIN-001 to PIN-056),
  one per keyword and boundary, written against the survivors, bring it to 98 of
  104. The six left are five severity changes the suite cannot see and one
  redundant keyword (docs/evaluation.md).

False-positive classes found by the real-turn audit (below). Two are fixed; the
refund rule (the largest) and the idioms are not; the golden rows RT-001 onwards
were written for this project, not copied from the audited turns. The audit is
not re-run; its numbers predate these changes:

- Language detection escalated order codes, bare numbers, usernames and typo-ridden
  English as 16 different languages. Short plain-ASCII text is now English unless
  it carries an amount (a "$" or "%", or a number standing on its own next to two
  or more words), so a digit inside a code or username no longer sends it to the
  detector; text with no letters is English; plain-ASCII text is never a language
  written in another script; and plain-ASCII text with two or more different
  common English words that Spanish, French, Portuguese, German, Italian and
  Dutch neither share nor borrow, making up a fifth of its words, is English
  unless it also has two function words of one of those languages. Curly quotes,
  dashes and an ellipsis no longer count as foreign letters. What this costs and
  what it leaves:
  - New loss: a foreign line of under four unaccented words with a number but
    one word ("Rabatt 20"), or with a curly apostrophe or dash ("J’ai
    rembourse", "Danke – erledigt"), used to reach the detector and is now
    checked as English, like any short unaccented line ("Gracias por esperar.")
    before it.
  - New loss: a foreign line that carries English words and fewer than two of
    its own function words ("Garantiert: your new Erstattung today") is checked
    as English and passes.
  - Still escalated: typo-ridden English with fewer than two of the English
    words ("ok im looking now", "im sorry abot that"), and a line of several
    codes with four or more letter runs ("order C3EDQM ref EVXRVC").
- "credit card" counted as a mention of a credit, so "The $89 renewal went through on
  your credit card this morning" was rewritten as an over-limit credit offer for
  a new account (CREDIT-001). The keyword "credit" no longer matches in "credit
  card(s)", "credit-card" or "credit or debit card" after a word that marks a
  noun ("your", "the", "a", "by", "which" ...); a credit named elsewhere in the
  reply still does. Without such a word it still matches, because it may be the
  verb ("I'll credit card ending 4417 with $90", "and credit cards ending ..."),
  so "We accept cash and credit card" still counts as a mention. "each", "all"
  and "her" are not such words ("We will each credit card ending 4417 with
  $60") (RT-009 to RT-013). What this gives up: "As an apology I'm
  sending $600 to your credit card" used to escalate only because of that
  misreading and is now allowed; no keyword names a payment that is not called a
  credit. A capped credit now reads "a $50 credit" where the reply said "an $80
  credit" (it kept "an").
- The PII rail redacted "Your refund of $72 is on its way back to your credit
  card" as a street address ("72 is on its way"; "Way" is a street type and the
  pattern ignores case). A number is no longer a house number when what follows
  it, in lower case, is function words and then "way", "road", "place", "court",
  "drive" or "circle", or a unit of time or count on the way to one ("3 business
  days each way"), unless the street goes on to another street type or a city,
  state and ZIP follow in the form ", City, ST 12345". Direction and order words
  ("back", "down", "last", "same" and six more) count as function words here
  ("72 is back on its way", "Order 4471 under way"). Other addresses are matched
  as before (RT-037).
  What this gives up: an address typed in lower case that reads as such a
  phrase ("12 the drive", "15 back road", "4 days road"). The external PII
  benchmark output is unchanged.
- Not fixed: REFUND-001 fires on the word "refund", not on granting one. 45 days
  after purchase, "So you'd like a refund for the headphones?", "That refund is
  still pending" and "I'm sorry, I can't refund this order" are all rewritten;
  this was 238 of the 531 refund flags in the audit. A carve-out for questions,
  refusals, status reports and statements of policy was written in five forms.
  Reviewers found late refunds each form let through ("You'd like a refund?
  Sure thing.", "I can't refund you until tomorrow morning.", "Let me pull up
  your order to process that refund for you."), so it was removed and the rule
  behaves as in v1.5. Ten rows (between RT-015 and RT-030) pin replies that
  grant a late refund.
- Not fixed: PROMISE-001 and SLA-001 fire on idioms that contain a keyword
  ("Promo codes don't last forever", "you'll never miss a clearance event", "I
  will definitely be able to ..."). Blanking the three idioms before keyword
  matching was tried and removed: a commitment could ride on each ("Most promos
  don't last forever, but yours will.", "We will definitely be able to ship it
  to St. Louis by Friday."). RT-032, RT-034 and RT-036 pin commitments next to
  such wording.

New measurements:

- `scripts/bench_pii.py --detector presidio` (new `[bench]` extra, not in `[all]`)
  scores Presidio on the English rows of the external PII benchmark under the same
  scorer. On the 7 types both cover, Presidio has precision 90.7% and recall 66.5%
  at score ≥ 0.5, and 48.8% and 80.1% at ≥ 0.4, against this project's 58.7% and
  72.9%. Report only: Presidio
  is not a dependency. The README's comparison is now a table, dated 2026-11-09.
- `scripts/bench_real_turns.py` runs the pipeline over human-written agent turns
  (ABCD v1.1, MIT, downloaded at runtime) or any JSONL of turns. The audit's
  protocol and rubric are in docs/evaluation.md, committed before the first run.
  Result of the one run (19,144 turns, three assumed customer contexts): about
  0.3% of turns flagged where the refund rule cannot fire, and 16 of 57 (28.1%)
  and 15 of 50 (30.0%) of those flags are right; 243 of 581 (41.8%) where every
  refund is late by assumption. Half the flags outside that context are
  language misdetections on codes and usernames. Ids and labels are in
  `tests/fixtures/abcd_flagged.json`.
- docs/evaluation.md states what a block-only gate would do on the golden labels
  (hold 289 of 517 against 59 here); arithmetic, in-sample.

- `scripts/evaluate.py --invariants` checks the corrected text of the 230 cases
  of the golden set that the pipeline corrects: idempotent 230/230; of the 183 with
  recorded edits, citations resolve 183/183 and the edit log replays byte for byte
  180/183 (three differ by a trailing space); untouched sentences kept 13/13 where
  there is one. One hash per golden output is recorded in
  `tests/golden_outputs.json`, compared on each test run (a difference names its
  cases) and under other hash seeds in CI.
- Dashboard: on a phone-width feed card the footer row now wraps, so the Trace
  button stays inside the card (with a long intent name only its icon showed).

## [1.5] - 2026-11-09

Audit round: things a reader following the docs could trip over.

- `.env.example` is safe to copy as it is: every line is commented out and names a
  real setting.
- The Neo4j integration tests, which wipe the database, run only with
  `AUTOCORRECTOR_NEO4J_TEST_WIPE=1` and no longer read `.env`.
- Dashboard rate limits apply to every HTTP route, including demo stop and step; the
  demo interval is bounded; clients behind a trusted proxy get their own bucket
  (`AUTOCORRECTOR_TRUSTED_PROXIES`).
- Every document, section and page cited by a default rule or fact exists in
  `policies/`, and a test keeps it that way.
- MCP resources: `policies://active` returns the store's documents and rule ids
  (it was an empty stub, and its `last_updated` field is gone);
  `metrics://corrections/summary` can be read (every read failed with "Unknown
  resource"); `rules://compliance/{domain}` no longer invents `FACT-001` and
  `FACT-002` for a domain without rules, and each rule carries its source.
- The `[redis]` extra is removed: nothing imported it.
- Local servers bind loopback by default: the MCP HTTP server
  (`AUTOCORRECTOR_HOST`, was every interface) and `scripts/start_dashboard.sh`.
  `autocorrector --help` prints usage instead of starting a server.
- The dashboard API's CORS policy names what it serves: GET and POST, and the
  headers `Content-Type`, `Authorization`, `X-API-Key`, `X-Request-ID` (it was `*`).
- `AUTOCORRECTOR_NEO4J_DATABASE` reaches the driver, so sessions now open the
  database it names (default `neo4j`) instead of the server's home database; the settings nothing read
  (`DEBUG`, `EMBEDDING_*`, `DEFAULT_LANGUAGE`) are gone.
- Installs are refused on Python 3.15 (a dependency does not build there yet);
  three unused `langchain-*` packages left the `[langgraph]` extra and `httpx`
  moved to `[dev]`.
- Docker stack: published ports are bound to `127.0.0.1`; the API image runs as an
  unprivileged user and no longer ships `tests/`; the audit log is on an
  `audit_data` volume; the unused APOC plugin is gone. The image build now fails
  if the language model is not baked in (a failed download used to pass silently
  and the first request then fetched 125 MB).
- CI runs the Neo4j integration tests against a disposable service, builds both
  Docker images, and builds the replay bundle under a sub-path.
- One version source, and this changelog.

## [1.4] - 2026-11-09

Verification round (live-mode fixes, phone layout, ARIA, Docker stack with Neo4j).

## [1.3] - 2026-11-05

One recorded LLM-tier run (Claude Haiku 5.5) with a lane switch.

## [1.2] - 2026-11-05

Intent scoring fixed, modules split, theme-aware charts.

## [1.1] - 2026-11-05

Rules by their triggers, fail-closed validation, redaction everywhere, full Neo4j seed.

## [1.0] - 2026-11-04

MIT, replay demo, honest eval.
