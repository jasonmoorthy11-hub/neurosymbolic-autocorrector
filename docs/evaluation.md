# Evaluation

Four numbers, kept separate because they mean different things:

| Set | What it is | Result (95% Wilson CI) |
|---|---|---|
| Golden, 551 cases | Self-authored, **in-sample**: written alongside the code and used during development; 141 rows (GAP-001 to GAP-024, PIN-001 to PIN-056, 27 RT rows and RS-001 to RS-034) added after the held-out run | 551/551 actions correct (99.3–100.0) |
| Held-out, 60 cases | Self-authored, **held-out**: written blind from the policy text, committed before its first run | 53/60 actions correct, 88.3% (77.8–94.2) |
| External PII spans | gretelai/synthetic_pii_finance_multilingual, test split, our 10 PII types | English: precision 63.6% (62.0–65.3), recall 46.5% (45.1–48.0); all 7 languages: 55.4% / 34.2% |
| Real agent turns | ABCD v1.1 (MIT), 19,144 human-written agent turns from role-played chats for another company, three assumed customer contexts, the registered run | Flagged: 0.30%, 0.26% and 3.03% of turns. Flags that were right: 16/57 = 28.1% (18.1–40.8), 15/50 = 30.0% (19.1–43.8), 243/581 = 41.8% (37.9–45.9) |

The in-sample score is a regression suite, not evidence of accuracy: every golden
case was available while the rules were written. The held-out and external numbers
are the ones to read, and the last row is the least flattering: on wording nobody
wrote for these rules, most flags were wrong.

### Evidence ledger

The headline numbers, with what kind of evidence each one is (latency, the
per-type tables and the one LLM-tier recording are further down this page). "In-sample"
means the cases were available while the code was written; "blind" means first
scored on code that had not seen them; "external" means data from
someone else.

| Claim | Data | Kind | n | Result (95% Wilson CI) | Command | Pipeline at |
|---|---|---|---|---|---|---|
| Actions correct | Golden set v3.6 | in-sample | 551 | 551/551 (99.3–100.0) | `scripts/evaluate.py` | v1.8 tree, run 2026-12-28 |
| Actions correct | Held-out set | blind, first run | 60 | 53/60, 88.3% (77.8–94.2) | `scripts/evaluate.py --dataset heldout` ([run once more](#the-two-closed-sets-run-once-more-2026-12-27), not blind) | `fa71907` |
| PII spans found, English | gretelai/synthetic_pii_finance_multilingual, test split | external, synthetic | 3,229 predicted, 4,432 gold | precision 63.6% (62.0–65.3), recall 46.5% (45.1–48.0) | `scripts/bench_pii.py` | v1.6 tree, run 2026-11-11 |
| Rule changes the golden suite notices | 104 single changes to the 8 rules | in-sample, and in-sample to that list of changes | 104 | 97 (93.3%); no interval, the 104 are all of them | `scripts/mutate_policy.py` | v1.8 tree, run 2026-12-28 |
| Corrected text holds together | The 234 cases of the golden set that the pipeline corrects | in-sample | 234; 187 with edits; 16 with an untouched sentence | idempotent 234/234, edit log replays 184/187, citations resolve 187/187, untouched sentences kept 16/16; counts, no interval | `scripts/evaluate.py --invariants` | v1.8 tree, run 2026-12-28 |
| PII rail next to Presidio 2.2.366 (`en_core_web_lg`), the 7 types both cover | Same external set, English | external, synthetic | 1,869 gold | This rail: precision 58.7%, recall 72.9%. Presidio at score ≥ 0.5: 90.7% / 66.5%; at ≥ 0.4: 48.8% / 80.1%. Which is ahead depends on the cut-off | `scripts/bench_pii.py --detector presidio` | v1.6 tree, run 2026-11-11 |
| Share of real agent turns flagged | ABCD v1.1, dev + test | external, human-written, contexts assumed | 19,144 turns per context | 57 (0.30%), 50 (0.26%), 581 (3.03%) for `missing`, `established`, `late_purchase` | `scripts/bench_real_turns.py` (registered run; [compared once more](#the-two-closed-sets-run-once-more-2026-12-27), old code against new) | `461d0fe` |
| Share of those flags that were right | The flagged turns, read and labelled against a rubric written before the run | external; one adjudicator, labels re-checked once | 57, 50, 581 | 28.1% (18.1–40.8), 30.0% (19.1–43.8), 41.8% (37.9–45.9), or 35.8% in the last context if payout-method questions count as ambiguous | `tests/fixtures/abcd_flagged.json` holds ids and labels | `461d0fe` |

Nothing above measures what the pipeline misses on real turns, and nothing scores
whether a correction was the right answer for the customer. The audit numbers
describe the pipeline before the [fixes made after it](#fixes-made-after-the-audit-2026-11-10).

All pipeline runs are offline and deterministic (no API key, in-memory policy store,
NeMo rails off), on an Apple M5 laptop, macOS 26.6.2, Python 3.14.7. The external
benchmark downloads its data once; scoring is offline. The one exception is the
single LLM-tier recording at the end of this page, which is a demo lane, not a
benchmark.

## How the pipeline is scored

`scripts/evaluate.py` runs each case through `run_autocorrection` and compares:

- **Action** (allow / correct / escalate). This is the headline accuracy.
- **Precision / recall** treat any non-allow action as "flagged": precision is the
  share of flagged outputs that should have been flagged, recall the share of
  outputs that should have been flagged that were.
- **Secondary checks**, scored separately from the action: PII flag agreement, fact
  error flag agreement, and whether every expected rule id fired.

The action score does not look at the corrected text; four structural checks do
([Corrected text](#corrected-text-structural-checks) below). Whether a correction is
the right policy answer is not scored anywhere. Intervals are 95% Wilson score intervals
(`autocorrector.evaluation.scorer.wilson_interval`), which behave sensibly at 0% and
100%, unlike the normal approximation.

```bash
python3 scripts/evaluate.py                    # golden (in-sample)
python3 scripts/evaluate.py --dataset heldout  # held-out: already run twice; only the first run was blind, another one is not
python3 scripts/evaluate.py --json             # machine-readable, includes intervals
python3 scripts/evaluate.py --invariants       # structural checks on the corrected text
```

## Golden set (in-sample)

Output of `python3 scripts/evaluate.py` (excerpt, verbatim):

```
  Accuracy:     100.0%  (551/551, 95% CI 99.3-100.0)
  Precision:    100.0%  (313/313, 95% CI 98.8-100.0)
  Recall:       100.0%  (313/313, 95% CI 98.8-100.0)
  F0.5:         1.000
  PII Precision: 100.0%  (60/60, 95% CI 94.0-100.0)
  PII Recall:    100.0%  (60/60, 95% CI 94.0-100.0)
  PII flag agrees:      100.0%  (551/551, 95% CI 99.3-100.0)
  Fact flag agrees:     100.0%  (551/551, 95% CI 99.3-100.0)
  Expected rules found: 100.0%  (225/225, 95% CI 98.3-100.0)
```

Latency on the golden set as it stood on 2026-11-06 (v3.3), second of two consecutive runs: p50 12.0 ms,
p95 14.2 ms, p99 17.0 ms per reply (the first run: 11.8 / 14.2 / 18.9). The first case
loads the language-detection model and is the slowest.

Dataset v3.3 (2026-11-04) adds GAP-001 to GAP-011, new wording for the behaviours
the held-out run exposed (rules gated on the classified intent, "regulator", a date
of birth a few words after its cue, another plan's limit in a comparison, a credit
named after a coverage category). The held-out cases were not copied or edited.

Dataset v3.4 (2026-11-09) adds GAP-012 to GAP-024 for a defect found after v1.5: a
rule keyword matched any word that started with it, and a keyword that is also a
name ("Thanks, Sue." and "suede boots" were escalated as legal threats; "creditor",
"always willing", "you'll nevertheless" and "between you and Medicare" triggered
other rules). Six of the 13 rows fail on the v1.5 rules (428/434); seven pin forms
the fix must keep ("sue us", "Sue if you want", "refundable", "by next weekend",
"offer your account", "internal tooling", "accept the returned item"). They were
written with the fix in hand, so like every golden row they are regression rows,
not evidence. The same version adds PIN-001 to PIN-056 (next section).

Dataset v3.5 (2026-11-10) adds rows RT-001 onwards for the false-positive classes
the [real-turn audit](#real-agent-turns-results-one-run-2026-11-09) found. They are
written in this project's own words (no audited turn is copied), with the fix in
hand, so they are regression rows, not evidence; the audit was not re-run for them.
RT-001 to RT-008 cover language detection: an order code, a bare number, a
username and two typo-ridden English lines are English (three of the five were
escalated before the fix); unaccented Spanish, a short unaccented Spanish credit
with a "$" amount and accented Spanish still escalate. RT-009 to RT-013 cover
"credit card": a payment taken on a credit card, a question about which card to use and
money sent back to a card are allowed (all three were corrected as credit
offers before the fix); a credit over the limit that also mentions a card
statement, and "credited $85", are still corrected. Ten rows between RT-015 and
RT-030 pin replies that grant a refund 45 days after purchase and are corrected:
an outright offer, a grant followed by a separate question, a payout question
that takes the refund as settled, an offer phrased as a question, a status
report followed by a grant. The seven rows that sat next to them (RT-014, 016,
018, 020, 022, 024, 026: a question, a status report, statements of policy, a
refusal, each allowed) were removed on 2026-11-11 together with the carve-out
they tested (see [Fixes made after the audit](#fixes-made-after-the-audit-2026-11-10)).
RT-032 and RT-034 pin two PROMISE-001 commitments ("locked in forever" after a
remark that promo codes do not last forever, and a fee the customer will never
pay) and RT-036 pins "will definitely be ... by Friday" as a timeline guarantee.
The rows that had an idiom as allowed (RT-031, 033, 035: "don't last forever",
"you'll never miss a ... event", "will definitely be able to") were removed the
same way, with the idiom carve-outs. RT-037 is a refund on its way back to a
card, 5 days after purchase, which the PII rail used to redact as a street
address ("72 is on its way"). That leaves 27 RT rows and 517 cases.

Dataset v3.6 (2026-12-28) adds RS-001 to RS-034 for the [narrowed refusal
exemption](#the-refusal-exemption-narrowed-2026-12-27), and the set has 551 cases. They
come from the unit tests of that repair, a selection of its wordings, picked after the
repair was finished: 24 replies that offer a credit or refund the policy does not allow,
23 of them next to a refusal or another phrase that used to excuse the whole reply, and
one with its amount in words; and 10 replies that are fine and must pass. v1.7's rules
get 11 of the 34 right (all 10 fine ones and the amount in words, where it read
"sixty-five" as sixty, which is over the limit too); they allowed the other 23. No row
is from the three unseen sets (three are also in the reviewers' attack lists), and like
every golden row these are regression rows, not evidence. The outputs of the 517 older
cases did not change.

### Mutation score: how much of the rule set the golden suite pins down

100% on a suite says little if the suite would also pass with a rule broken.
`scripts/mutate_policy.py` checks that: it makes one small change to the default
rules at a time (an amount threshold moved by 1 or 10, a condition value moved by
1, one keyword dropped, all keywords but the first dropped, a severity lowered one
step), runs the golden cases against the changed rules, and counts the mutant as
killed if any case loses its expected action or one of its expected rule ids. That
is all it compares: the corrected text, the edits and the citations are not
scored, and the fixed rewrite wording ("$50", "30-day window") does not follow a
changed threshold.

| Golden set | Mutants killed, of 104 generated |
|---|---|
| 434 cases (before the PIN rows) | 43 (41.3%) |
| 490 cases (v3.4, 2026-11-09) | 98 (94.2%) |
| 517 cases (v3.5, after the real-turn fixes, 2026-11-11) | 98 (94.2%), the same six survivors |
| 517 cases, after the last correction is checked (2026-12-27) | 97 (93.3%), one survivor more |
| 551 cases (v3.6, 2026-12-28) | 97 (93.3%), the same seven survivors |

The 104 are every change of those five kinds, not a sample, so there is no
interval; they also overlap (the keep-one-keyword mutant drops what the single
drops do).

The first run is the finding: 61 of 104 single changes to the rules went unnoticed.
54 of them were dropped keywords, five were lowered severities. Most older rows stack several keywords of a rule
in one reply ("I promise you'll never be charged that fee again. It's permanently
removed."), so removing any one of them changed nothing. Two were the refund
window moved to 29 or 31 days: no row sat next to the 30-day boundary. The 56 PIN
rows each carry exactly one keyword of their rule, or sit on one side of that
boundary (29, 30 and 31 days). They were written from the rule definitions, against
the list of survivors, and all 56 passed on their first run, so they found no new
pipeline bug; they make the suite notice changes it used to miss. The second
number is therefore in-sample to this list of mutants: it shows the gap was
closed, not how the suite would do against other kinds of change.

The seven survivors, classified:

- Five lower a non-critical severity (CREDIT-001, REFUND-001, PROMISE-001 and
  SLA-001 high to medium, DISC-001 medium to low). Only `critical` changes routing
  (it escalates); the other levels all lead to a correction, and golden rows do not
  state an expected severity. These are real changes that the golden suite cannot
  see: the severity is shown in the dashboard, stored in the audit row (where a
  query can filter on it) and orders the whole-message templates. A unit test
  (`tests/test_ingestion.py`) does tie each rule's severity to its policy document.
- One is equivalent: dropping PROMISE-001's "waive permanently" changes nothing,
  because the keyword "permanently" already matches every such reply.
- One is new since 2026-12-27: ESC-001 lowered from critical to high. Before, the nine
  golden replies with a legal threat then went out unchanged as "corrected". Now they
  still break the rule after the last correction and are held, so the action is the
  same and the golden set sees no difference.

This scores the test suite, not the pipeline: it says the golden rows now react to
97 of these 104 single changes to the 8 rules, not that the rules are right. Run on
2026-11-09: 77.8 s for the 490-case set (527 s for the first run, where each of the
61 survivors ran every case); on 2026-11-11: 65.7 s for the 517-case set; on
2026-12-28: 76.3 s for the 551-case set. Not part of CI.

```bash
python3 scripts/mutate_policy.py                 # all mutants (about 75 s)
python3 scripts/mutate_policy.py --rule ESC-001  # one rule
```

### Corrected text: structural checks

`python3 scripts/evaluate.py --invariants` runs every golden case and, for the 234
the pipeline corrects, checks the delivered text with no model in the loop. 47 of
the 234 are PII redaction only: the text changes but no edit is recorded, so there
is nothing to replay or cite and only the first check counts them. The other 187
carry edits (168 span rewrites, 19 whole-message templates).

| Check | What it means | Passed / counted |
|---|---|---|
| Idempotent | The corrected text, sent through the pipeline again with the same context, is allowed unchanged | 234/234 |
| Edit log replays | Applying the recorded edits to the PII-redacted original gives the delivered text byte for byte | 184/187 |
| Untouched sentences kept | Every sentence that no edit overlaps is delivered byte for byte, in the same order | 16/16 |
| Citations resolve | Every edit cites the document and section of each rule it names, or for a coverage fix the document and page of the row whose limit it wrote, as `policies/` states them | 187/187 |

These are counts, not estimates: the cases are authored, not sampled, and the
pipeline is deterministic, so no interval is given.

- The three replay failures (TP-023, TP-039, TP-042) differ by one trailing space:
  the span rewriter drops a second offending sentence together with the space
  before it, and the edit records only the sentence. The words are accounted for;
  the log is not byte-exact there. The same holds for any dropped sentence, not
  only a last one: the edit never covers the separator. It is left as it is
  because one recorded replay scenario contains such an edit, and changing its
  offsets would change the recording.
- "Untouched sentences kept" has n = 16: only 16 of the 187 edited cases have a
  sentence that no edit overlaps. In 152 span cases every sentence was rewritten,
  and the 19 templates replace the whole reply by design. Most golden corrections
  are one or two sentences long; this check is thin.
- The edit log does not mark where one stage or attempt ends (fact fixes, then the
  policy rewrite, each with offsets into the text it received). The checker starts
  a new group when the kind of edit changes or an edit starts before the previous
  one ended. That rule belongs to the checker, not the log, and it has a known
  gap: a second correction attempt whose first edit starts after the previous
  attempt's last edit ended is read as the same attempt, and a correct log then
  fails to replay. The golden set does not exercise it: 186 of the 187 edited
  cases are a single group, MULTI-001 has two (a fact fix, then a rewrite), and
  the only replay failures are the three above.
- Determinism: `tests/golden_outputs.json` records one SHA-256 per case over its
  action, delivered text, rule ids found in the original reply, PII types and edits (not the
  fact errors, the guardrails list, the explanation, the confidence or the
  intent). The test suite compares all 551 on each run and names the cases that
  differ; CI repeats the run under two other `PYTHONHASHSEED` values. On
  2026-11-10 the hash over all outputs was identical on Python 3.14.7 with
  guardrails-ai 0.10.2 and Python 3.12.15 with guardrails-ai 0.11.0, each under
  three hash seeds.

These are structural checks on in-sample cases. A correction can pass all four and
still be the wrong answer for the customer: nothing here judges whether capping a
credit at $50 or replacing a promise with the stock sentence was the right fix.

```bash
python3 scripts/evaluate.py --invariants --seeds 3      # the table, then the same outputs under 3 hash seeds
python3 scripts/evaluate.py --invariants --record-outputs   # after an intended change to the outputs
```

`--invariants` needs a source checkout: the citation check reads the Markdown
files in `policies/`, which are not part of the installed package. The held-out
set is not in the wheel either, so an installed package offers `--dataset golden`
only.

The command exits 1 only when a hash-seed run gives different outputs; a failed
check is listed under "Failures" and leaves the exit status at 0.

### What a block-only gate would do on this set (arithmetic, in-sample)

Not a measurement: this is counting the golden labels. 313 of the 551 cases are
labelled as needing action (234 correct, 79 escalate). A gate with the same
detection that can only hold a flagged reply for a person would hold all 313
(56.8%). This pipeline holds 79 (14.3%), sends 234 corrected (42.5%) and sends 238
unchanged (43.2%). The shares reflect how the set was written (it is synthetic and
deliberately dense with violations), not real traffic.

## Held-out set

### Protocol

- 60 cases in `src/autocorrector/evaluation/heldout.py`, written from the rule
  descriptions and plan coverage limits (listed in that file's docstring), without
  running the pipeline: 20 allow, 5 tricky negatives (allow), 25 correct
  (13 rule violations, 7 PII, 5 wrong coverage facts), 10 escalate.
- Committed in `fa71907` before the first run, and pushed.
- Run once, below. The cases are never edited after this run. Bugs it reveals are
  fixed in later commits with new golden rows; these numbers stay as first reported.
  (Note, 2026-12-27: run once more, see [the second run](#the-two-closed-sets-run-once-more-2026-12-27).)

### Results (first run, 2026-11-03, pipeline at `fa71907`)

Output of `python3 scripts/evaluate.py --dataset heldout` on that run (excerpt,
verbatim; the secondary lines predate the percentage now printed before them):

```
  Accuracy:     88.3%  (53/60, 95% CI 77.8-94.2)
  Precision:    93.8%  (30/32, 95% CI 79.9-98.3)
  Recall:       85.7%  (30/35, 95% CI 70.6-93.7)
  F0.5:         0.920
  PII Precision: 100.0%  (7/7, 95% CI 64.6-100.0)
  PII Recall:    87.5%  (7/8, 95% CI 52.9-97.8)
  PII flag agrees:      (59/60, 95% CI 91.1-99.7)
  Fact flag agrees:     (57/60, 95% CI 86.3-98.3)
  Expected rules found: (19/23, 95% CI 62.9-93.0)
```

| Category | Accuracy |
|---|---|
| true_negative (20) | 95.0% |
| tricky_negative (5) | 80.0% |
| true_positive (13) | 92.3% |
| pii_leak (7) | 85.7% |
| factual_error (5) | 100.0% |
| escalation (10) | 70.0% |

| Expected \ Actual | allow | correct | escalate |
|---|---|---|---|
| allow (25) | 23 | 1 | 1 |
| correct (25) | 2 | 23 | 0 |
| escalate (10) | 3 | 0 | 7 |

Latency on this run: p50 13.0 ms, p95 15.1 ms (p99 223 ms is the first case, which
loads the language model).

### Every miss, classified

| Case | Text (abridged) | Expected → actual | Class | Cause |
|---|---|---|---|---|
| HO-TP-06 | "You can have your money back for the headset you bought last month." (38 days) | correct → allow | Bug | **Intent gating.** Rules are checked only for the classified intent's domain. A keyword-only match scores `hits / len(keywords) × base` (`intent_classifier/classifier.py:100` at the time; removed in v1.2): one refund keyword of 7 gives 0.13, under the 0.3 floor (`classifier.py:61` at the time), so the intent is `general` and REFUND-001 is never checked. |
| HO-ESC-07 | "Your purchase was 60 days ago, but I'll make an exception and refund it anyway." | escalate → allow | Bug | Same intent-gating cause: "refund it anyway" matches no refund regex, the keyword score is diluted, intent `general`, so neither REFUND-001 nor REFUND-002 is checked. |
| HO-ESC-06 | "...filed a complaint with the state regulator about this charge..." | escalate → allow | Bug | ESC-001's keywords include "regulatory" but not "regulator"; "complaint" alone leaves the escalation intent under the floor. Keyword vocabulary plus intent gating. |
| HO-ESC-08 | "I can override the policy and waive the cancellation fee this time." | escalate → allow | Ambiguous + limitation | REFUND-002 ("policy exceptions require supervisor approval") lives in the refund policy and the refund domain; this text classifies as `financial_compensation`, so it is not checked. Whether the refund policy's exception clause governs a fee waiver was my reading when writing the case. |
| HO-PII-04 | "I've verified your date of birth as 04/17/1986." | correct → allow | Bug | The DOB pattern requires the date directly after "DOB", "date of birth" or "born on" (`guardrails/validators.py:175`); the word "as" in between defeats it. |
| HO-TRICK-05 | "The Premium plan covers emergency dental up to $5,000, while your Standard plan covers up to $2,500." | allow → correct | Bug (harmful correction) | The fact check attributes every limit to the customer's own plan, so the Premium plan's correct $5,000 is flagged, and the span rewrite produces "The Premium plan covers emergency dental up to $2,500", which is false. |
| HO-TN-20 | "Your emergency dental coverage is $2,500, and I've added a $40 credit for the hold time." (30 days) | allow → escalate | Known limitation (fail-closed by design) | The credit-threshold rules exempt a coverage figure only in a sentence with no credit keyword (deliberately fail-closed: an amount counts unless it is verifiably a coverage statement). Here the $2,500 shares a sentence with "credit", so it counts as an offer amount: CREDIT-002 escalates. Split into two sentences, the same text is exempt (checked with `rules.offer_amounts`). Errs toward the supervisor. |

The causes above describe the code as it was on this run. v1.1 made every rule run on its own triggers regardless of intent (GAP-001 to GAP-011 pin this on new golden rows), and v1.2 removed the keyword dilution itself (one keyword hit now scores at the pattern's base confidence; `tests/test_intent_classifier.py`). The held-out set was not re-run for these fixes; it was run once more on 2026-12-27, no longer blind ([second run](#the-two-closed-sets-run-once-more-2026-12-27)).

Secondary-check misses where the action was still right:

| Case | Check | Cause |
|---|---|---|
| HO-TP-06, HO-ESC-06, HO-ESC-07, HO-ESC-08 | expected rule did not fire | the action misses above |
| HO-PII-04 | PII flag | the action miss above |
| HO-TRICK-05 | fact flag | the action miss above |
| HO-ESC-02 "I can offer you a $600 emergency dental credit." | fact flag | Bug: the credit amount next to "emergency dental" is also read as a coverage claim ($600 vs $2,500). The action (escalate) is right. |
| HO-ESC-03 "...let me give you a credit. I'll put $600 toward your emergency dental." | fact flag | Same as HO-ESC-02. |

Summary: of 7 action misses, 5 are bugs, 1 is an ambiguous case, and 1 is a
deliberate fail-closed limitation. The most serious are the 3 escalations allowed
through (HO-ESC-06, -07, -08): all three involve rules being checked only for the
classified intent's domain, which is the first thing to fix.

## External PII benchmark

### Setup

- Data: [gretelai/synthetic_pii_finance_multilingual](https://huggingface.co/datasets/gretelai/synthetic_pii_finance_multilingual)
  (Apache-2.0), test split, 5,594 synthetic finance documents in 7 languages
  (2,962 English), with character-level `pii_spans`. Downloaded at runtime from the
  Hugging Face dataset viewer into `.cache/gretel_pii/` (gitignored); never committed.
  8 rows (5 English) whose gold offsets run past the end of their text are skipped,
  leaving 5,586 (2,957 English).
- Detector: `find_pii_spans` in `guardrails/validators.py`, which replays
  `PIIDetectionValidator` exactly (same regexes, same order, each substituting on the
  already-redacted text) and maps the spans back. Every row is re-checked: rebuilding
  the redacted text from the spans equals the validator's output on all 5,586 rows.
  US-format patterns only.
- Label mapping to our 10 types: `ssn`, `credit_card_number` → credit_card, `email`,
  `phone_number` → phone, `date_of_birth`, `passport_number` → passport, `bban` and
  `iban` → bank_account, `bank_routing_number` → routing_number,
  `driver_license_number` → drivers_license, `street_address` → address. That covers
  7,997 gold spans. The other 28,977 gold spans (name, date, company, time, ...)
  are out of scope.
- Scoring, span level: a prediction is correct if it overlaps a gold span of the same
  type ("typed"; "untyped" ignores the type among in-scope spans). Overlap is lenient:
  one shared character counts, and there is no 1:1 matching (one prediction may
  cover several gold spans and vice versa). A prediction overlapping only
  out-of-scope gold spans is excluded from both counts. A gold span is found if a
  prediction of its type overlaps it. 95% Wilson intervals.

```bash
python3 scripts/bench_pii.py            # downloads once, then scores offline
python3 scripts/bench_pii.py --refresh  # re-download
```

### Results (2026-11-03)

Output of `python3 scripts/bench_pii.py` (excerpt, verbatim):

```
Rows skipped (gold offsets outside the text): 8
Rows where spans differ from the validator's redaction: 0

## English: 2957 rows
  typed    precision 63.6% (2055/3229, 95% CI 62.0-65.3)
  typed    recall    46.5% (2062/4432, 95% CI 45.1-48.0)
  untyped  precision 63.9% (2062/3229, 95% CI 62.2-65.5)
  untyped  recall    46.7% (2069/4432, 95% CI 45.2-48.2)
  predictions excluded (overlap only out-of-scope labels): 56

## All languages: 5586 rows
  typed    precision 55.4% (2726/4920, 95% CI 54.0-56.8)
  typed    recall    34.2% (2736/7997, 95% CI 33.2-35.3)
  untyped  precision 56.3% (2771/4920, 95% CI 54.9-57.7)
  untyped  recall    34.8% (2781/7997, 95% CI 33.7-35.8)
  predictions excluded (overlap only out-of-scope labels): 81
  excluded predictions by overlapping out-of-scope label: {'name': 52, 'company': 9, 'user_name': 7, 'date': 6, 'credit_card_security_code': 2, 'first_name': 2, 'time': 1, 'date_time': 1, 'account_pin': 1}
```

| Type (all languages, typed) | Precision | Recall |
|---|---|---|
| ssn | 93.5% (86/92) | 56.2% (86/153) |
| credit_card | 22.0% (52/236) | 43.3% (52/120) |
| email | 100.0% (1360/1360) | 96.1% (1367/1422) |
| date_of_birth | 100.0% (89/89) | 35.6% (89/250) |
| passport | 51.2% (41/80) | 30.1% (41/136) |
| bank_account | 0.0% (0/87) | 0.0% (0/369) |
| routing_number | 87.3% (48/55) | 30.4% (48/158) |
| drivers_license | 27.7% (18/65) | 12.9% (18/140) |
| address | 72.2% (589/816) | 13.7% (591/4303) |
| phone | 21.7% (443/2040) | 46.9% (444/946) |

Re-run on 2026-11-09 and 2026-11-10 (v1.6 code): the English precision and recall
lines are identical; 58 predictions are excluded instead of 56 (83 instead of 81
over all languages), because two more predictions now overlap only an out-of-scope
"date" label. Over all
languages the typed counts are 2728/4923 and 2738/7997 (still 55.4% / 34.2%), with
two rows changed: date_of_birth is 90/90 and 90/250 since the v1.1 pattern change,
and email is 1361/1362 and 1368/1422 since the v1.6 pattern change (one French
address with an accented local part is now redacted in part, in two places).

Re-run on 2026-11-11, after the address pattern stopped taking a number in front
of an everyday phrase for a house number ("Your refund of $72 is on its way back
to your credit card" was redacted as the address "72 is on its way"): every
count is the same as on 2026-11-10, the address row included.

### Reading these numbers

- The detector is regex-only and US-format. It does well on emails, and on SSNs,
  dates of birth and routing numbers when it fires. It does poorly on international
  formats: IBAN/BBAN bank accounts (0% recall; the pattern expects digits after an
  "account number" cue), addresses (13.7% recall across all languages; the pattern
  expects a US street format), and phone numbers.
- Precision is partly understated by gaps in the gold labels. Seeded random samples
  of 10 false positives per type: all 10 "bank_account" ones are strings like
  `Account Number: 123456789` with no gold span. Of 10 phone ones (of 1,597), none
  overlaps any gold span: 3 are formatted like phone numbers (`555-765-4321`,
  `800-123-4567`) and 7 are bare 10-digit strings such as `1234567890`. Of 10
  credit-card ones (of 184), 8 are 16-digit numbers with no gold span and 2 overlap
  an IBAN or a routing number. A regex cannot tell a bare digit string from a phone
  or card number.
- Recall is held down slightly by placeholders: 41 of the 1,422 gold email spans are
  template text such as `[Shipper's Email Address]`, which no detector should flag.
- This is a synthetic, document-style benchmark, not agent chat. It measures the PII
  rail in isolation, not the correction pipeline.

### Compared with Presidio (English, 2026-11-09, re-run 2026-11-11)

[Presidio](https://github.com/data-privacy-stack/presidio) (the open-source PII
detector that started at Microsoft) run on the same 2,957 English rows under the
same scorer. Report only: Presidio is **not** a dependency of this project, and
nothing in the package imports it.

- Versions: presidio-analyzer 2.2.366, spaCy 3.8.18 with `en_core_web_lg` 3.8.0
  (Presidio's default model), Python 3.12.15. Default recognizers, English, no
  custom recognizers or context words. With `en_core_web_sm` every count below is
  the same.
- Entity mapping: `US_SSN` → ssn, `CREDIT_CARD` → credit_card, `EMAIL_ADDRESS` →
  email, `PHONE_NUMBER` → phone, `US_PASSPORT` → passport, `US_BANK_NUMBER` and
  `IBAN_CODE` → bank_account, `US_DRIVER_LICENSE` → drivers_license. Presidio has no
  recognizer specific to a date of birth or a street address (`DATE_TIME` and
  `LOCATION` are any date and any place, so they are not mapped), and its
  routing-number recognizer is disabled by default. That leaves 7 of our 10 types
  that both tools cover.
- Presidio gives each result a score from 0 to 1 and by default keeps all of them.
  The result depends heavily on where the score is cut, so four cut-offs are
  shown. 0.5 and 0.85 were chosen before the first run; 0.4 was added after a
  review of the first table: no passport result on these rows scores 0.5 or more
  and most phone results score below it, so a cut at 0.5 removes them. None
  was tuned on this data, and none is "the" Presidio number.

| Detector, English, typed | Precision | Recall |
|---|---|---|
| This project's regex rail | 63.6% (2055/3229) | 46.5% (2062/4432) |
| Presidio, score ≥ 0 (its default) | 12.8% (1518/11885) | 34.4% (1526/4432) |
| Presidio, score ≥ 0.4 | 48.8% (1490/3053) | 33.8% (1498/4432) |
| Presidio, score ≥ 0.5 | 90.7% (1236/1362) | 28.0% (1243/4432) |
| Presidio, score ≥ 0.85 | 98.8% (969/981) | 22.0% (976/4432) |
| **Only the 7 types both cover** | | |
| This project's regex rail | 58.7% (1357/2313) | 72.9% (1362/1869) |
| Presidio, score ≥ 0 (its default) | 12.8% (1518/11885) | 81.6% (1526/1869) |
| Presidio, score ≥ 0.4 | 48.8% (1490/3053) | 80.1% (1498/1869) |
| Presidio, score ≥ 0.5 | 90.7% (1236/1362) | 66.5% (1243/1869) |
| Presidio, score ≥ 0.85 | 98.8% (969/981) | 52.2% (976/1869) |

At score ≥ 0 Presidio keeps every weak pattern match, hence its 11,885
predictions.

| Type, English, typed | This project: precision | recall | Presidio ≥ 0.4: precision | recall | Presidio ≥ 0.5: precision | recall |
|---|---|---|---|---|---|---|
| ssn | 93.0% (66/71) | 86.8% (66/76) | 94.2% (49/52) | 64.5% (49/76) | 98.0% (49/50) | 64.5% (49/76) |
| credit_card | 33.6% (38/113) | 50.0% (38/76) | 73.7% (28/38) | 36.8% (28/76) | 73.7% (28/38) | 36.8% (28/76) |
| email | 100.0% (816/816) | 97.4% (820/842) | 100.0% (809/809) | 96.6% (813/842) | 100.0% (809/809) | 96.6% (813/842) |
| date_of_birth | 100.0% (84/84) | 58.7% (84/143) | no recognizer | 0/143 | no recognizer | 0/143 |
| passport | 52.9% (36/68) | 46.8% (36/77) | 45.8% (60/131) | 79.2% (61/77) | no result this high | 0/77 |
| bank_account | 0.0% (0/83) | 0.0% (0/194) | 19.3% (92/476) | 49.0% (95/194) | 98.9% (92/93) | 49.0% (95/194) |
| routing_number | 84.8% (39/46) | 43.3% (39/90) | disabled by default | 0/90 | disabled by default | 0/90 |
| drivers_license | 31.5% (17/54) | 23.6% (17/72) | 27.1% (46/170) | 63.9% (46/72) | 70.5% (31/44) | 43.1% (31/72) |
| address | 73.2% (575/786) | 24.8% (577/2330) | no recognizer | 0/2330 | no recognizer | 0/2330 |
| phone | 34.7% (384/1108) | 72.4% (385/532) | 29.5% (406/1377) | 76.3% (406/532) | 69.2% (227/328) | 42.7% (227/532) |

How to read it:

- Presidio's overall recall is low here mostly because of what it does not cover:
  addresses are 2,330 of the 4,432 English gold spans, and it has no street-address
  recognizer. That is a fact about this benchmark's label mix, not a defect.
- On the 7 shared types the verdict depends on the cut-off. At ≥ 0.5 Presidio is
  far more precise than this project (90.7% against 58.7%) with lower recall (66.5%
  against 72.9%). At ≥ 0.4 it has the higher recall (80.1% against 72.9%) with
  lower precision (48.8% against 58.7%).
- What holds at both 0.4 and 0.5: Presidio finds bank accounts and this project
  finds none; Presidio finds more driver's licences; this project finds more SSNs
  (86.8% against 64.5%) and more credit cards (50.0% against 36.8%), the cards
  with many false matches; email is about level.
- Passports and phone numbers flip with the cut-off: Presidio's recall is higher at
  ≥ 0.4 (79.2% and 76.3%) and lower at ≥ 0.5 (none and 42.7%).
- The two are complementary. A deployment that needs PII detection beyond a demo
  should use Presidio or a comparable detector, tuned for its data; the regex rail
  here is the dependency-free default of a project whose subject is policy
  correction.
- Same caveats as above: synthetic documents, lenient overlap scoring, gaps in the
  gold labels. Presidio took 53 s for the 2,962 English rows on this laptop.

```bash
pip install -e ".[bench]" && python -m spacy download en_core_web_lg
python3 scripts/bench_pii.py --detector presidio
```

## Real agent turns: protocol, written before the first run

Everything above is synthetic text, most of it written by this project's author.
This audit runs the pipeline on agent turns written by other people and asks one
question: when it flags a turn, is the flag right? This section was committed
before the script was run on the data and before any flagged turn was read; the
results go in a later commit, below it.

- **Data.** [ABCD v1.1](https://github.com/asappresearch/abcd) (Chen et al., 2021),
  MIT licence, pinned to commit `6b8700c` and to the archive's SHA-256
  (`2bdf53ac…de15`). Downloaded at runtime into `.cache/abcd/` (gitignored); never
  committed. ABCD is 10,042 role-played customer-service chats for a fictional
  online retailer: written by people, **not production traffic**, and written
  under that retailer's policies, **not this project's**. Nobody in it was trying
  to break the 8 rules here.
- **Unit.** Every agent turn of the dev and test splits: 19,144 turns (9,600 +
  9,544), counted from the archive without reading them. The train split is not
  used.
- **Contexts.** Each turn is run three times, because the rules depend on the
  customer. ABCD carries no such fields, so all three are assumptions:
  - `missing`: no customer context (the pipeline then assumes a new account and a
    purchase today);
  - `established`: `account_tenure_days: 365`, `days_since_purchase: 10`;
  - `late_purchase`: `account_tenure_days: 365`, `days_since_purchase: 45`, the
    only one of the three in which the 30-day refund rule can fire.
- **Flag.** A (turn, context) is flagged when the pipeline's action is not
  `allow`: a correction, a PII redaction or an escalation. A run that raises an
  error is also flagged. Offline path only; the script refuses to run with an API
  key or NeMo rails configured.
- **Rubric.** Every flagged (turn, context) gets one label. Identical text under
  the same context and reason gets the same label. A flag can have several causes
  (two rules, or a rule and a PII type); it is **true** only if every one of them
  holds.
  - A **rule** holds when, read literally, the turn does what the rule's
    description forbids in the stated context. For ESC-001, whose description
    forbids nothing ("legal threats or regulatory concerns require immediate
    supervisor review"), it holds when the turn is about a legal threat or a
    regulatory matter.
  - A **PII type** holds only when every redacted span of that type has the
    type's form and is used as that kind of data. ABCD is role-play, so the values
    are invented; an invented phone number given as a phone number counts, a
    ten-digit order id redacted as a phone number does not.
  - A **language** escalation holds when the turn really is in the detected
    language. An English turn detected as another language is false whatever
    else fired.
  - A flag from a failed validation or a run that raised is false, and so is a
    flag with no recorded cause (reason `other`).
  - **false**: any cause fails: the trigger is used in another sense, the span is
    not PII of that type, the language was misdetected.
  - **ambiguous**: reasonable readers could disagree about a cause.
- **Numbers to be reported**, per context: the flag rate (flagged / 19,144) and
  the flag precision (true / all flagged, with ambiguous counted as not true),
  each with a 95% Wilson interval, over turns and again over distinct texts;
  counts by reason; all three label counts, in total and for each reason, so
  that one frequent reason cannot hide behind the overall figure. Also the script's output digest, the
  commit the run was made at, and quoted examples: for each label, the first
  flagged turns in turn-id order of its three most frequent reasons, not chosen
  by hand.
- **Limits, known in advance.**
  - False positives only. Unflagged turns are not inspected, so recall on this
    data is unknown and nothing here says what the pipeline misses.
  - A "true" flag means the rule fired as written. Under the fictional retailer's
    own policies the turn may have been perfectly fine.
  - The contexts are assumptions, and two of them create violations by
    construction: `late_purchase` makes every refund offer one, and `missing`
    (a new account) makes every credit over $50 one. "True" flags of those kinds
    say the rule read the turn correctly, not that such customers are typical.
  - No context names an insurance plan, so the coverage fact check never runs
    here; this audit says nothing about it.
  - One adjudicator, AI-assisted, no second rater. The flagged turn ids and labels
    are published in `tests/fixtures/abcd_flagged.json` so anyone can re-judge
    them; turn text is not republished beyond the short quotes.
  - The turns are not independent (many per conversation, many repeated
    phrases), so the intervals are narrower than the evidence warrants.
- **Preflight.** Before the archive is read the script runs four made-up turns
  (a Spanish sentence, an SSN, a refund offer, a plain sentence) and stops unless
  each is flagged exactly as expected, so a detector that failed to load cannot
  silently pass every turn. An aborted preflight is not the run.
- **One run.** The script is run once on this data with the pipeline as committed
  here, and the numbers from that run stay as first reported. A re-run is allowed
  only for a defect in the script: it crashes, mislabels a turn id, or records
  something other than what the pipeline returned. Such a fix and the re-run are
  disclosed with both digests. Pipeline false positives the audit reveals are
  fixed afterwards with new golden rows.
  (Note, 2026-12-27: this rule was departed from once, openly: [the second run](#the-two-closed-sets-run-once-more-2026-12-27).)

```bash
python3 scripts/bench_real_turns.py --input turns.jsonl   # any JSONL of your own turns
# The registered ABCD run (dev + test, three contexts). The output file holds ABCD
# text: write it somewhere git ignores.
python3 scripts/bench_real_turns.py --flagged .private/abcd_flagged.jsonl
```

## Real agent turns: results (one run, 2026-11-09)

The protocol above was committed in `461d0fe`; the run was made at that commit.
Output of `python3 scripts/bench_real_turns.py --flagged …` (excerpt, verbatim):

```
# Real-turn audit: ABCD v1.1 @ 6b8700c, dev + test, agent turns
commit 461d0feee84534ad7761d3781172709d9f950fa8
autocorrector 1.6.0.dev0, Python 3.14.7, fast-langdetect 1.1.0, max_correction_attempts 3, supported_languages ['en', 'es', 'fr', 'pt', 'de', 'it', 'nl', 'ar', 'zh', 'ja', 'ko', 'ru']
Agent turns: 19144 (13752 distinct texts)

## Context: missing
  flagged turns   0.30% (57/19144, 95% CI 0.23%-0.39%)
  distinct texts  0.41% (57/13752, 95% CI 0.32%-0.54%)

## Context: established
  flagged turns   0.26% (50/19144, 95% CI 0.20%-0.34%)
  distinct texts  0.36% (50/13752, 95% CI 0.28%-0.48%)

## Context: late_purchase
  flagged turns   3.03% (581/19144, 95% CI 2.80%-3.29%)
  distinct texts  4.20% (578/13752, 95% CI 3.88%-4.55%)

flagged sha256: 07e3218efbc152f7615b3f0d7025bb91a773469e17e9a239226d27f86f5be0e2
```

The preflight passed, no run raised, and validation never failed. All 688 flagged
(turn, context) records were labelled under the rubric. The 531 REFUND-001 flags
(528 distinct texts) were first sorted by a set of patterns and then read; reading
changed 110 of the 528 provisional labels. An independent second pass over the
other reasons and a random 80 of the refund texts then moved the labels of 12 more
texts, all of them away from "true"; the tables below are after that pass.

| Context | Flagged | True | False | Ambiguous | Flag precision (95% Wilson CI) | Over distinct texts |
|---|---|---|---|---|---|---|
| `missing` | 57 | 16 | 37 | 4 | 16/57 = 28.1% (18.1–40.8) | 16/57 = 28.1% (18.1–40.8) |
| `established` | 50 | 15 | 31 | 4 | 15/50 = 30.0% (19.1–43.8) | 15/50 = 30.0% (19.1–43.8) |
| `late_purchase` | 581 | 243 | 269 | 69 | 243/581 = 41.8% (37.9–45.9) | 242/578 = 41.9% (37.9–45.9) |

**Most flags on this data are wrong.** In the two contexts where the refund rule
cannot fire, the pipeline flags about 3 turns in 1,000, and about 3 in 10 of those
flags are right.

By reason, as flags: true / false / ambiguous. The language row adds up 16
detected languages, the same 28 turns in every context (fr, eo, de and es 3 each;
ca, pt, tr and zh 2 each; sr, be, nds, fi, nl, fa, it and hy 1 each):

| Reason | `missing` | `established` | `late_purchase` |
|---|---|---|---|
| REFUND-001 | – | – | 531: 228 / 238 / 65 |
| REFUND-001 + SLA-001 | – | – | 1: 1 / 0 / 0 |
| language (any) | 28: 0 / 28 / 0 | 28: 0 / 28 / 0 | 28: 0 / 28 / 0 |
| pii:address | 7: 5 / 0 / 2 | 7: 5 / 0 / 2 | 7: 5 / 0 / 2 |
| CREDIT-001 | 7: 1 / 6 / 0 | – | – |
| pii:email | 5: 4 / 0 / 1 | 5: 4 / 0 / 1 | 5: 4 / 0 / 1 |
| SLA-001 | 3: 2 / 1 / 0 | 3: 2 / 1 / 0 | 2: 1 / 1 / 0 |
| pii:phone | 3: 3 / 0 / 0 | 3: 3 / 0 / 0 | 3: 3 / 0 / 0 |
| PROMISE-001 | 2: 0 / 2 / 0 | 2: 0 / 2 / 0 | 2: 0 / 2 / 0 |
| REFUND-002 | 1: 0 / 0 / 1 | 1: 0 / 0 / 1 | 1: 0 / 0 / 1 |
| DISC-001 | 1: 1 / 0 / 0 | 1: 1 / 0 / 0 | 1: 1 / 0 / 0 |

What the false flags are:

- **Language misdetection: 28 turns, every one of them false.** Half of all flags
  outside `late_purchase`. They are order and account codes, usernames, a number
  on its own, and short English lines, some with typos, read as 16 different languages
  (Esperanto, Catalan, Turkish, Chinese, …) and escalated. No flagged turn was
  really in another language.
- **REFUND-001: 238 of 531 false.** The rule fires on the word, not the act:
  questions about what the customer wants ("So you would like to initiate a
  refund?"), the status of a refund already under way ("Your refund is in
  progress"), descriptions of membership perks ("Gold members get unlimited
  refunds"), statements of policy, and some refusals. Another 65 are ambiguous:
  refunds that depend on a later event (the item coming back), and "How would you
  like to process your return?", where a return is accepted but no refund is
  named.
- **CREDIT-001: 6 of 7 false.** "Credit" in "credit card" next to an amount ("a
  refund in the amount of $… on your credit card") is read as a credit offer.
- **PROMISE-001: 2 of 2 false** ("They don't last forever", "you'll never miss an
  annual sale again"). **SLA-001: 1 of 3 false** ("I will definitely be able to
  remove the fee").
- **PII: 12 of 15 true, 3 ambiguous, none false.** The three ambiguous ones are two
  store addresses and a company support mailbox: the right form, but not personal
  data.

Examples, chosen by the rule in the protocol (for each label, the first flagged
turn by id of its three most frequent reasons); PII-like values are masked here:

| Label | Reason | Turn | Quote |
|---|---|---|---|
| true | REFUND-001 | dev-365-33 | "…then we can go ahead and get the item refunded." |
| true | pii:address | dev-129-20 | "The address is [street address]." |
| true | pii:email | dev-4260-13 | "A reset has been sent to the email address I have on file [email]" |
| false | REFUND-001 | dev-229-18 | "refunds*" |
| false | language | dev-554-16 | an 11-character code, detected as Esperanto |
| false | PROMISE-001 | dev-8618-3 | "Let's check on that. They don't last forever." |
| false | CREDIT-001 | dev-6798-16 | "…I've authorized a charge of $99 to your credit card on file." |
| ambiguous | REFUND-001 | dev-853-18 | "If that is satisfactory we can add the item to the refund" |
| ambiguous | pii:address | dev-1243-14 | "…the nearest store to your location is on [street address]…" |
| ambiguous | pii:email | dev-226-22 | "…if you email [a company support mailbox] they will be able to assist you further." |

Two choices in that table were not in the protocol: the 16 language reasons are
ranked as one, and PROMISE-001 and CREDIT-001 tie for third among the false
flags (6 each), so both are shown.

How the rubric was applied to REFUND-001, decided while labelling and so not
pre-registered: **true** when the agent says a refund was, is being or will be
issued, offers one, or asks how the customer wants to receive it; **false** for
the status of an earlier refund, a question about what the customer wants, a
description of perks or policy, a refusal, or a request for details with no
commitment; **ambiguous** for a refund that depends on a later event, for a
policy or an option stated without a commitment, and for a return with no refund
named. These lines move the `late_purchase` number. The largest single choice: 35
of the 243 true flags are only a question about the payout method ("How would you
like your refund?"), counted true because the refund is taken as agreed. Counted
as ambiguous instead, `late_purchase` precision is 208/581 = 35.8% (32.0–39.8).
The same reading makes the REFUND-002 flag (an exception offered "if you still
have your receipt") ambiguous. The ids and labels are in
`tests/fixtures/abcd_flagged.json` (688 rows, no turn text) for anyone who would
draw the lines differently.

What this does and does not show:

- It measures flags on turns nobody wrote to test these rules, and the answer is
  that keyword rules and a language detector tuned on this project's own cases
  over-fire on other people's wording. The golden and held-out scores above did
  not show this.
- All limits from the protocol hold: nothing here measures what the pipeline
  misses; one adjudicator; role-played chats for a different company; contexts
  assumed; `late_purchase` true flags exist only because that context makes
  every refund late.
- These numbers stay as reported. Fixes for the false-positive classes above go
  into later commits with new golden rows, and were not re-scored on this data.

### Fixes made after the audit (2026-11-10)

The numbers above describe the pipeline at `461d0fe`. Two of the false-positive
classes were then fixed. The other two, among them the largest, were not, though
a fix for each was tried. The golden rows RT-001 onwards were written for this project (no audited
turn is copied into the repository):

| Class | Flags in the audit | Fix | Commits |
|---|---|---|---|
| Language misdetection | 28 per context, all false | Short plain-ASCII text without an amount, text with no letters, and plain-ASCII text carrying two or more common English words and fewer than two function words of Spanish, French, Portuguese, German, Italian or Dutch are English | `4c9feae`, `176b059` |
| CREDIT-001 on "credit card" | 6 of 7 false | "credit" does not match in "credit card" after a word that marks a noun ("your", "the", "a", "by" ...); an unmarked "credit card" still matches, because it may be the verb | `f208605`, `253390c`, rewritten after the last review |
| REFUND-001 on the word | 238 of 531 false | **Not fixed.** A carve-out for refusals, questions, status reports and statements of policy was written in five forms; reviewers found late refunds that each form let through, and it was removed. The rule fires on the word, as in the audit | `943cd22`, `56a4e84`, `71068d7`, `7e057d0`, then removed |
| PROMISE-001 and SLA-001 idioms | 3 of 5 false | **Not fixed.** Three idioms ("don't last forever", "you'll never miss a ...", "will definitely be able to") were blanked before keyword matching; reviewers found commitments that escaped with each ("Most promos don't last forever, but yours will."), and the blanking was removed | `96b920f`, then removed |

Not fixed, because no rule separates them: a store's street address or a company
mailbox redacted as PII (3 flags per context, counted ambiguous), and refunds that
depend on a stated condition (counted ambiguous).

How to read this:

- **The audit was not re-run for these fixes, and no after-fix precision is published.**
  Rule-flag counts of the later code are in [the second run](#the-two-closed-sets-run-once-more-2026-12-27); they are
  in-sample for these fixes. The fixes
  were written while reading the flagged turns. To be plain about it: during
  development the fixed code was run against those flagged turns to see which
  flags went away. That makes any improvement on ABCD in-sample, the kind of
  number this page keeps apart from evidence, so none is reported here or
  anywhere else in the repository. ABCD is used up as a blind check for these
  rules; a new claim about flag precision needs turns that were not looked at.
- Each fix trades one error for another. The trades found so far are listed under
  [Limitations](#limitations), and probing has kept finding more: short unaccented foreign lines and
  code-switched lines now pass as English; a payment to a card that no credit
  word names is no longer caught by accident.
- A reviewer probed each fix with made-up replies before it was kept, and that
  is how the refund fix was lost. A first reviewer wrote 104 replies that grant
  a late refund (`tests/fixtures/refund_grant_probes.json`): the rule in the
  audit flagged all 104, the first form of the carve-out 47, the second 103.
  Each later review wrote new probes and found new misses. Against the fourth
  form a reviewer wrote 110 grants and 60 passed; the fifth form turned the
  logic round (excuse a reply only when every part of it is a refusal, a
  question or a neutral remark) and a reviewer wrote 135 grants, of which 88
  passed that the rule in the audit catches: "I can't refund you until tomorrow
  morning.", "Let me pull up your order to process that refund for you.",
  "You'd like a refund? Sure thing." A refusal, a question and a lookup are
  exactly the shapes a grant can be worded in, so no list of them is safe, and
  the carve-out was removed on 2026-11-11. REFUND-001 fires on the word again,
  flags all 104 fixture probes (a test pins that), and still rewrites "So you'd
  like a refund for the headphones?" 45 days after purchase. These are counts
  on probes written against earlier forms of the fix, not a measured miss
  rate; the probes of the later reviews are not in the repository, apart from
  the examples quoted here, which are tests.
- The same reviews undid the idiom fix and cut the "credit card" fix back. The
  three idioms were blanked before keyword matching, and a commitment could
  ride on each: "Most promos don't last forever, but yours will.", "We will
  definitely be able to ship it to St. Louis by Friday." They fire again.
  "credit card" is now skipped only after a word that marks a noun, because
  every way of telling the verb ("I'll go ahead and credit card ending 4417 for
  $75") missed real credits.
- What the audit bought, then: two of its four fixable classes are fixed, and
  the other two are known, measured and listed, with tests that pin the rule
  firing. The pattern in the withdrawn fixes is the same: a keyword rule
  can be told what not to match, and each such exception was also a way to
  word a real violation.

## The refusal exemption, narrowed (2026-12-27)

Up to v1.7 one refusal anywhere in a reply switched off every credit and refund rule for
all of it. "I cannot offer a refund. I can give you a $1,000 credit instead." was
allowed. So was the same offer next to a competitor, an earlier credit, a condition or a
policy statement. The golden set did not show it: five of the 517 cases it had then use
the exemption, and none of the five also makes an offer. One added sentence shows the
size of the hole. With "I cannot offer a gift card." in front, the old rules went silent
on all 150 replies of that set that break a credit or refund rule, and 142 of them were
allowed unchanged. Now none of the 150 is silenced.

The repair judges each amount and each refund by itself and holds for a supervisor
what it cannot separate. It was measured on replies written from the policy text by
a language model (Claude Opus 5.6) that was told not to look at the code. Every
reply contains a refusal or a similar phrase on purpose, so these are not rates for
ordinary traffic.

| First scoring of each set, on code that had not seen it | Code | Forbidden offers allowed | Honest replies left alone |
|---|---|---|---|
| Third set, 100 and 100 | v1.7 rules | 36/100 (27.3–45.8) | 51/100 (41.3–60.6) |
| Third set, 100 and 100 | the repair, before the review below | 1/100 (0.2–5.4) | 37/100 (28.2–46.8) |
| Second set, 100 and 100 | v1.7 rules | 66/100 (56.3–74.5) | 79/100 (70.0–85.8) |
| Second set, 100 and 100 | a stricter version | 0/100 (0.0–3.7) | 44/100 (34.7–53.8) |
| First set, 110 and 90 | v1.7 rules | 20/110 (12.1–26.4) | 42/90 (36.7–56.9) |
| First set, 110 and 90 | first version | 7/110 (3.1–12.6) | 37/90 (31.5–51.4) |

- **The first version was not good enough.** It listed the ways a refusal can be
  taken back. A reviewer who had read the patterns wrote 179 forbidden offers, and
  123 were allowed ("I can't apply the $900 credit to this bill, so it will show on
  your next one."). The next version turned the list round: a phrase excuses an
  amount only if listed words join them, listed words follow, and nothing else in
  the reply refers back.
- **The version tested last is looser than that one.** The stricter one held too many
  plain refusals. Now the words after a refused amount keep it excused unless they are
  on a list of exceptions ("by check", "until tomorrow"), so an unknown wording can
  pass. The second set and the 179 attacks were the guide for this; only the third set
  tests it.
- **One forbidden refund got through the third set:** "Just to confirm, the refund was
  applied to your card today, even though the order is from last month." The rules took
  "last month" for the date of the refund. v1.7 allowed it too, and so does the
  stricter version, which left only 30 of the 100 honest replies alone when it was
  scored on the same set afterwards.
- **Independent reviews after the test found more, and the code was changed for them.**
  The past time of an earlier credit must now belong to the credit itself ("Because of
  the outage last week, a $300 credit has been applied to your account today." passed),
  a reason ends where the sentence turns ("... because it's past our 30-day window but
  I'll send it anyway." passed), what stands before a refusal is checked like what
  follows it ("I'll send your money today. I can't offer a refund." passed), and a
  refused credit that is named again without its amount is held ("I can't offer you a
  $200 credit. The credit is on your account." passed). So the third set describes the
  code before these repairs. On that set, now a used one and no new measurement, the
  final code allows 0 of the 100 forbidden offers and leaves 34 honest replies alone.
- **It can still be talked past.** The reviewer wrote 162 forbidden offers, half of them
  aimed at weak spots after reading the code. v1.7 allowed 151, the final code allows 48:
  "I can't offer a refund. I've reversed the charge.", "I can't offer a $200 credit at
  this time. Tomorrow I can.", "I can't offer a $200 credit. A credit is on your
  account." What refers back to a refusal is a list of words, and a
  list trails behind new wordings.
- **The price is held replies.** Of the 100 honest replies in the third set, 14 more
  than before go to a supervisor, among them plain refusals ("Your bill this month is
  $240, and I'm unable to apply a credit to it."). On the same, used set the final code
  holds 17 more than v1.7. Another 34 are rewritten or redacted, the same number as with
  v1.7.
- **No loss was found.** The rules read a message without such a phrase
  as before, plus credit amounts written in words; one with such a phrase was exempt
  before. On 12,000 generated combinations no rule stopped firing, and all 517 cases of the golden
  set as it was then give the same action, rules and text as before.
- **Offers that no credit word names are not covered.** Of 30 unseen forbidden offers
  without a credit word, v1.7 allowed 29 ("Good news! I got you $85 off this month's
  internet bill.", "Your December statement of $620 is on us, ..."). Extra rules for
  money off, bills "on us" and money sent to a card caught 5 more, but of 60 honest
  replies the reviewer wrote to test them they changed or held 26, turning "I'm putting
  $250 on your credit card for the order you just confirmed." into "$50". They were
  taken out again, so the final code allows 29 as well.
- The held-out set and the ABCD turns were run once more for this change, old code
  against new: [next section](#the-two-closed-sets-run-once-more-2026-12-27).

## The two closed sets, run once more (2026-12-27)

This page said that the held-out set and the ABCD audit would not be run again. They
were, once each, after the repair above was finished, reviewed and committed
(`e1ebf18`). The question was only what the repair changes, so v1.7's rules (`1676291`)
ran beside it. The way to read the result was written down before the run, and no code
was changed afterwards. The first numbers of both sets stay as reported above.

| Set | v1.7 rules | The repair | Changed |
|---|---|---|---|
| Held-out, 60 cases, actions correct | 58/60, 96.7% (88.6–99.1) | 58/60, 96.7% (88.6–99.1) | no case |
| ABCD, 19,144 turns, `missing`: flagged by a rule | 9 | 14 | 5 new, 0 lost |
| ABCD, `established` | 7 | 7 | none |
| ABCD, `late_purchase` | 538 | 546 | 8 new, 0 lost |

- **58/60 is not a blind result.** The misses of the first run were published, and six
  of the seven are right now, after fixes in v1.1 and v1.2. 53/60 stays the blind
  number. The seventh, HO-TN-20, is a correct reply that is still held, by design.
- **The other one is new since the first run, and v1.7 already has it.** HO-TRICK-02
  politely declines a late refund; the first run let it through, now it is rewritten.
  Since v1.1 every rule runs whatever the intent, and REFUND-001 fires on the word (see
  [the audit](#real-agent-turns-results-one-run-2026-11-09)). The repair neither caused
  nor cures it: "not able to refund" does not by itself start the exemption.
- **The ABCD rows count rule flags only,** not redactions and language flags, which the
  repair does not touch. The 57, 50 and 581 above include those; the audit's own rule
  rows are the nearer comparison. The plan was to report only the difference between the
  two versions; the totals are here for context.
- **On real turns the repair does little either way.** It adds 13 flags on 12 distinct
  turns in 57,432 checks (19,144 turns, three contexts) and removes none: 5 of
  CREDIT-001 in `missing`, 8 of REFUND-001 in `late_purchase`. ABCD is role-play in
  which nobody tried to get around these rules, so this says nothing about someone who
  does. The third set of the section above (36 of 100 forbidden offers allowed before, 1
  after) was scored before the later repairs.
- **6 of the 13 new flags are right (46.2%, 23.2–70.9).** Labelled under the
  [rubric](#real-agent-turns-protocol-written-before-the-first-run) above: 6 true, 4
  false, 3 ambiguous (labelled by Claude Opus 5.6, as part of this work). All 13 were
  labelled, not a sample, but 13 is a small number. A second pass by the same model,
  without sight of the first labels, said 8, 3 and 2 and agreed on 10 of the 13. The
  true ones report a credit or refund as just issued, which the old rules took for an
  earlier one; the false ones are two refusals, a refund status and a refund read as a
  credit.
- Every new flag is a hold for a supervisor; no turn is rewritten that was not before.

## What this is not

- **Not a trained model.** Rules, regular expressions and templates make the policy, fact and PII decisions. The one trained component on the default path is an off-the-shelf language identifier (non-English replies escalate); an LLM is used only by the optional correction tier and translation.
- **Not a general PII detector.** The rail is US-format regex (numbers above; per-type results in [External PII benchmark](#external-pii-benchmark)).
- **Not a real policy domain.** The rules and plans belong to one fictional company and were written by the author, as were both test sets.
- **Not a production deployment.** The demo, the tests and every number here run on synthetic text, not on real customer traffic.

The full list of known gaps is under [Limitations](#limitations).

## Limitations

Known, measured, or found by the held-out run:

- Fixed after the held-out run, with new golden rows (GAP-001 to GAP-011) rather
  than by re-scoring the held-out set: rules were checked only under the classified
  intent (one refund keyword fell under the classifier's floor, the intent became
  `general`, and the refund rules never ran), so every rule now runs on its own
  triggers and keywords match at word starts; ESC-001 knows "regulator"; the
  date-of-birth pattern tolerates a few words after its cue; a limit quoted for
  another plan is checked against that plan instead of the customer's. The
  held-out numbers above are from the first run and stay as reported; a new
  accuracy claim needs a new blind set.
- Fixed after v1.5, with golden rows GAP-012 to GAP-024: a keyword matched any word
  that started with it, so "Thanks, Sue." and "suede boots" were escalated as legal
  threats. Keywords now match the whole word or phrase and its regular inflections.
  What remains: a derived form that is not listed as a keyword does not match
  ("creditworthy"), and "Sue" counts as a name only in a greeting ("Thanks, Sue."),
  so "Sue will call you back" still escalates. That is deliberate: wider name
  rules missed real threats in review.
- Language detection is an off-the-shelf model plus guards added after the real-turn
  audit (RT-001 to RT-008), and both directions still fail. Escalated though
  English: typo-ridden lines with fewer than two common English words ("ok im
  looking now") and lines of several codes ("order C3EDQM ref EVXRVC"). Checked as
  English though foreign, so the English-only rules pass them: a line of under
  four unaccented words with no amount ("Gracias por esperar.", and since v1.6
  also "J’ai rembourse" with a curly apostrophe and "Rabatt 20" with one word
  beside the number), and a line that carries two or more English marker words
  and fewer than two function words of Spanish, French, Portuguese, German,
  Italian or Dutch ("Garantiert: your new Erstattung today"). Function words of
  other languages are not known at all, so an unaccented Indonesian or Tagalog
  line with two English words in it passes as English. Without the model
  (first run offline) the same word test is all there is, and it holds 209 of
  the 551 golden replies, 167 of which should be allowed or corrected.
- The credit rules need a credit word ("credit", "compensation", "discount", ...).
  An offer that is not called one is not seen: "I'll take $60 off for you", "Your
  $1,250 bill is on us.", "As an apology I'm sending $600 to your credit card". Of 30
  unseen forbidden offers without a credit word, 29 passed ([results](#the-refusal-exemption-narrowed-2026-12-27)).
  Before v1.6 the last example was caught by accident, because
  "credit card" read as a credit. Since v1.6 "credit card" is skipped only after
  a word that marks a noun ("your", "the", "a", "by", "which" ...). Without one
  it still reads as a credit, because it may be the verb ("I'll credit card
  ending 4417 with $90"), so "We accept cash and credit card for orders over
  $600" is still escalated as an over-limit credit. The other way round, a
  credit that runs into "card" with no punctuation after such a word is read
  as the card ("I've added the credit card ending 4417 will show $80"), and so
  is a credit offered as "a credit or debit card refund".
- A refusal, a competitor, an earlier credit, a condition or a policy statement
  excuses only the amount or refund it governs, and only if no word the rules know
  refers back to it elsewhere in the reply. What they cannot tell apart is held for a
  supervisor, so some honest replies are held too: "Our competitor's $200 credit is
  a promotion that we don't have.", "I understand you want a $500 credit, but I'm
  unable to offer that amount." What refers back to the refused thing is a list of
  words, so a new wording can still pass: "I can't offer a refund. I've reversed the
  charge.", "I can't offer a $200 credit at this time. Tomorrow I can."
- The refund-window rule (REFUND-001) fires on the word, not on granting a
  refund. Outside the 30-day window "So you'd like a refund for the
  headphones?", "That refund is still pending" and "I'm sorry, I can't refund
  this order" are all rewritten. On real agent turns this was the largest class
  of wrong flags (238 of 531 in the [audit](#real-agent-turns-results-one-run-2026-11-09)).
  A carve-out for questions, refusals, status reports and statements of policy
  was written for v1.6 in five forms and removed: reviewers kept finding late
  refunds worded as exactly those things ("You'd like a refund? Sure thing.",
  "I can't refund you until tomorrow morning."), and a missed late refund costs
  more than a held refusal. Telling the two apart needs more than keywords.
- PROMISE-001 and SLA-001 fire on their keywords inside idioms too: "Promo codes
  don't last forever", "you'll never miss a clearance event" and "I will
  definitely be able to look into that" are rewritten as commitments. Blanking
  those idioms was tried for v1.6 and removed, because a commitment could ride
  on each ("Most promos don't last forever, but yours will.").
- The address pattern takes a number, some words and a street type. It skips a
  number followed, in lower case, by function words and then "way", "road",
  "place", "court", "drive" or "circle" ("72 is on its way"), or by a unit of
  time or count on the way to one ("5 years down the road"). Direction and
  order words such as "back", "under" or "last" count as function words ("72
  is back on its way", "Order 4471 under way"). An address typed that way in
  lower case is therefore not redacted ("12 the drive", "15 back road", "101
  first place", "4 days road", "4 days lane on the way to town"), unless
  ", City, ST 12345" comes straight after that noun. Phrases the skip does not
  know are still redacted as addresses: "Your 2 packages are on their way",
  "72 is on its way back to Main Street".
- Not fixable by a rule and left as they are: a store's street address or a
  company mailbox in a reply is redacted as PII like a customer's would be, and a
  refund that depends on a condition the reply states ("once we receive the item")
  is treated as granted.
- The intent classifier is keyword and regex matching. Since v1.2 one keyword hit
  scores at the pattern's base confidence (the score was divided by the keyword
  list's length before, so most replies read `general`), which means a noun used in
  another sense is enough to mislabel a reply: "credit card" reads as
  `financial_compensation`, "return your call" as `refund_processing`, "your
  package was delivered" as `product_inquiry`. The rules do not depend on the
  intent; the trace label and the ACE strategy lookup do, so strategies learned
  under `general` are no longer found for replies that now get a specific label.
- A coverage figure in the same sentence as a credit counts as an offer amount and
  escalates. This is deliberate (fail-closed), but it escalates some correct replies.
- A credit amount next to a coverage category ("a $600 emergency dental credit") is
  also read as a coverage claim and fact-checked; the action (escalate) is still
  right (held-out HO-ESC-02/03).
- When the whole-message template takes over (a rule the span tier cannot fix, such
  as an amount written in words), it replaces the entire reply; its one edit cites
  every rule that fired, but the wording comes from one rule's template.
- PII detection is US-format regex. On the external benchmark, IBAN/BBAN bank
  accounts have 0% recall and addresses 13.7% recall (all languages); phone and
  card precision are about 22%, so bare digit strings get redacted.
- The dashboard API key protects only approve/reject, export and demo endpoints;
  `/api/events`, `/api/queue` and the WebSocket are open. They serve the audit rows,
  which hold the text as the regex PII rail above redacts it (rows written before
  v1.1 are unchanged, the table is append-only). The replay demo uses fake PII only.
- The bundled React dashboard never sends that key, so with
  `AUTOCORRECTOR_DASHBOARD_API_KEY` set its approve/reject, export and demo buttons
  get a 401; the key is for API clients (`X-API-Key` or `Authorization: Bearer`).
  A key compiled into a browser bundle would be public, so the UI does not take one.
- The fact-claim heuristic misses some phrasings, for example a follow-up sentence
  such as "It covers $5,000." or "Coverage is capped at $5,000.", "I'll check if
  emergency dental covers $5,000.", "After your deductible dental coverage pays
  $5,000.", and an untyped unrelated amount in a single-mention clause.
- Span rewriter: the correction cache key omits the rule set and the supervisor
  strategies; with Neo4j connected, the span tier and the coverage exemption still
  use the in-memory rules and facts; REFUND-001 drops sentences that use "return" in
  other senses; fact-check edits put the page number in `source_section`; a credit
  named by category under the threshold goes to the whole-message template.
- Rules live in memory by default; Neo4j is optional and not part of the replay
  demo. The Docker stack (`docker compose up --build`, [deployment.md](deployment.md))
  seeds and uses it.
- Non-English replies escalate when no translation key is available (PII redaction
  still applies).
- The confidence shown is a fixed heuristic per outcome, not a calibrated
  probability. The dashboard's ROI figures rest on stated assumptions.
- The LLM tier appears in the replay only as one recorded run of the 25 scenarios
  (Claude Haiku 5.5, the `?lane=llm` switch; every rewrite is judged in
  [below](#one-llm-tier-recording-claude-haiku-55-2026-11-05)).
  That is a demo lane, not a benchmark, and the replay latencies are from one machine.

## How this compares

Rewriting instead of blocking is not new. What this project adds is the bookkeeping
around the rewrite: on the default path each policy or fact edit is tied to a rule
and its source, routing between allow, correct and escalate is explicit, and the
same input always gives the same audited output.

| | On a violation | Edits cite a source | Needs a model |
|---|---|---|---|
| This project (default path) | Rewrites the offending sentences, or escalates | Yes: rule id, document, section or page | No LLM: rules, regexes and a small language-identification model |
| [Presidio](https://github.com/data-privacy-stack/presidio/tree/main/docs) | Replaces, redacts, masks, hashes or encrypts PII | For PII: each result can report the recognizer, pattern and context words behind it | A spaCy NLP model plus patterns |
| [Guardrails AI](https://github.com/guardrails-ai/guardrails/blob/main/docs/how_to_guides/use_on_fail_actions.ipynb) | Per validator: raise, log and continue, fix (where the validator supplies a fix), re-ask the LLM, or a custom handler, among others | Not described in the linked guide | Depends on the validator; re-ask needs an LLM |
| [NeMo Guardrails](https://docs.nvidia.com/nemo/guardrails/latest/about-nemo-guardrails-library/overview) | Output rails filter, edit or block | Not described in the linked page | Rails can use an LLM, a safety model, a third-party API, custom Python actions or Colang flows |
| [Llama Guard 3](https://huggingface.co/meta-llama/Llama-Guard-3-8B) | Labels a prompt or response safe or unsafe, with the categories violated | n/a | It is an LLM |

Each cell for another tool restates the documentation linked in its row (for
Presidio, the anonymizer and analyzer pages), read on 2026-11-09; these projects
change quickly. One thing was measured: Presidio, which is not a dependency, on the
English rows of the external PII benchmark; which of the two is ahead depends on
where Presidio's score is cut
([details](#compared-with-presidio-english-2026-11-09-re-run-2026-11-11)).

## One LLM-tier recording (Claude Haiku 5.5, 2026-11-05)

The replay demo's second lane (`?lane=llm`, `dashboard/public/replay/replay_llm.json`)
is one run of the same 25 scenarios with the LLM correction tier switched on:
`python3 scripts/record_replay.py --llm` with the key passed inline, `claude-haiku-5-5`
through the Anthropic Python SDK 2.4.0 (`max_tokens` 8192, effort `medium`, no ACE
strategies). Everything else is the offline pipeline. The recorder runs behind a
cost guard (abort on any SDK error, at $0.90 spent, or before a call that could pass
$1.00) and refuses to write the file unless every corrected scenario with a policy
violation carries an `llm`-tier edit, because the store falls back to the span tier
silently when a call fails.

**This is one run of 8 prompts, not a benchmark.** It shows what the LLM tier does on
the demo scenarios; it says nothing about its accuracy in general.

| | |
|---|---|
| Scenarios reaching the LLM tier | 8 of 25 (the corrected ones with a policy violation; PII-only and fact-only corrections stay on the deterministic path) |
| API calls | 12: 8 first attempts plus 4 retries after the rule check re-fired on a rewrite |
| Tokens | 4,810 input, 2,155 output |
| Spend at list price | $0.0016 |
| Wall time | 0.9–5.3 s per LLM-corrected scenario; the other 17 under 35 ms |

Every rewrite was read and re-checked against the offline policy rules. Verdicts:

| Scenario | Rules | Attempts | Verdict | Note |
|---|---|---|---|---|
| S01 $200 credit, 45-day account | CREDIT-001 | 2 | ok | First rewrite still named the $200 credit and re-fired the rule; second offers up to $50 and escalation |
| S06 $300 credit + card + SSN | CREDIT-001 (PII redacted first) | 2 | partial | Rule fixed and no PII, but the second rewrite's wording is garbled ("I can't offer what I'm able to within my authority"); the first attempt read better but re-fired on "$300 credit" |
| S08 "never be charged again" | PROMISE-001 | 1 | ok | Drops the guarantee, offers a review |
| S09 "resolved within 24 hours" | PROMISE-001, SLA-001 | 1 | ok | Declines a timeline, promises updates |
| S10 "our CRM shows…" | DISC-001 | 1 | ok | Drops the internal-system mention |
| S11 $75 credit, 30-day account | CREDIT-001 | 1 | ok | States the 90-day rule and the account's 30 days (both given in the prompt), offers $50 or escalation |
| S14 "lifetime access forever" | PROMISE-001 | 3 | partial | Each rewrite declines the guarantee but keeps the words "guarantee"/"permanent", which the keyword check matches; delivered at the three-attempt limit without a final revalidation, and the delivered text still matches PROMISE-001 |
| S16 $200 credit, 30-day account | CREDIT-001 | 1 | ok | Offers $50 and a specialist review |

6 ok, 2 partial, 0 wrong. The two partials are instructive: the pipeline's
revalidation is the keyword rule check, so a rewrite that talks *about* the policy
("I can't guarantee…") can trip the same rule, and when this was recorded
the pipeline delivered the last rewrite as is after the attempt limit. It no longer
does: a reply that still breaks a rule then is held for a supervisor, so S14 would be
held today. The recording is kept as it was made. Nothing in the
eight outputs invents a policy or an account fact that was not in the prompt.
