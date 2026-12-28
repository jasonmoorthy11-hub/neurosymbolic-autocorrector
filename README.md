<!-- mcp-name: io.github.jasonmoorthy11-hub/neurosymbolic-autocorrector -->
# Neurosymbolic Autocorrector

An AI agent writes a reply to a customer. Before it is sent, this checks it against the company's rules and lets it pass, fixes the sentence that is wrong, or holds it for a person.

**[Live demo](https://jasonmoorthy11-hub.github.io/neurosymbolic-autocorrector/)** · **[How it works](docs/architecture.md)** · **[All results, misses included](docs/evaluation.md)**

<table>
<tr><td>The agent wrote</td><td>I can offer you a <b>$200</b> credit for the inconvenience.</td></tr>
<tr><td>The rule</td><td>Credits over $50 require 90+ days account tenure (this customer: 45 days)</td></tr>
<tr><td>The customer gets</td><td>I can offer you a <b>$50</b> credit for the inconvenience. If you need more than that, I can ask a supervisor to review it.</td></tr>
</table>

![The replay dashboard: each correction appears with the rule it cites](docs/media/replay.gif)

By default no generative model is involved: rules, patterns and a small language detector, about 12 ms per reply (median on my laptop), and the same input gets the same answer.

## How good is it?

| Test | Result | What it does not show |
|---|---|---|
| Blind test, written before its first run ([run once more later](docs/evaluation.md#the-two-closed-sets-run-once-more-2026-12-27), no longer blind) | right action in 53 of 60 (88 %) | Small, and I wrote it myself. Of the 7 misses, 5 let a bad reply through, 1 made a correct reply wrong and 1 was held needlessly |
| Regression suite | right action in 551 of 551 | Written alongside the code. It shows that nothing broke. It does not measure accuracy |
| Personal data in a public set of made-up finance texts (English) | finds 47 %; 64 % of what it marks is right | Misses about half, so not a general detector |
| 19,144 messages people wrote in a public role-play set | flags 0.3 to 3 %, depending on the customer assumed; 28 to 42 % of the flags are right | Fewer than half of the flags on other people's wording were right |

**Known gap:** the credit rules only see an offer that uses a word like credit, discount or compensation. In a test with 30 made-up forbidden offers that use none, 29 got through ("I got you $85 off this month's internet bill."). [All known limits](docs/evaluation.md#limitations)

**Known cost:** the last repair narrowed a hole: a refusal in a reply ("I cannot offer a refund") could hide a forbidden offer next to it. The price is more correct replies held back. Of 100 made-up honest replies that contain a refusal or a similar phrase, 32 now wait for a person (15 before), 34 are changed (as many as before) and 34 pass untouched (51 before). [What the repair changed](docs/evaluation.md#the-refusal-exemption-narrowed-2026-12-27)

The company, its plans and its rules are made up. This demo has not run in production.

Personal project, built with Claude Code under my direction. [Run it yourself](docs/quick-start.md) · [What went wrong and how I found it](docs/case-study.md) · MIT
