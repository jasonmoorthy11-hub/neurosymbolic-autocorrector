"""What a refusal, a competitor, an earlier credit or a policy statement excuses.

The credit and refund rules skip wording that offers nothing: "I'm unable to
offer you a $200 credit", "Our competitor offers $150". Up to v1.7 one such
phrase anywhere switched those rules off for the whole message, so "I cannot
offer a refund. I can give you a $1,000 credit instead." passed.

Now each *target* (an amount for a credit rule, a keyword for a refund rule) is
judged by itself:

- ``EXCUSED``: a non-offer phrase governs this target, and nothing else in the
  message could deliver it.
- ``COUNTS``: its own sentence plainly offers it. The rule reads it as usual.
- ``REVIEW``: anything between the two. The rule fires and a person decides.

Three steps, and a target that fails one goes to ``REVIEW``. Only listed words may
join the phrase to its target ("cannot offer you more than $900" is not a refusal
of $900). The clause may not refuse merely the way, the place or the time ("I can't
issue the $240 by check"). The rest of the message may not refer back to it ("I
can't apply it to this bill, so it will show on your next one"). The first step
fails closed. The other two are lists of words, so a wording they do not know can
pass. The first version had only such lists, and a reviewer walked 123 of 179
forbidden grants past it.

The exemption applies only to a message where one of ``NON_OFFER_PATTERNS``
matches, as before, so this narrows the old exemption and can only add flags.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from enum import Enum

from autocorrector.knowledge_graph.claims import sentence_spans

# Patterns indicating the agent is NOT actively making an offer
NON_OFFER_PATTERNS = [
    r"(?:unable|cannot|can'?t|won'?t|wouldn'?t|couldn'?t)\s+(?:to\s+)?(?:offer|provide|give|apply|issue)",
    r"\bcompetitor",
    r"(?:already|previously)\s+(?:applied|issued|given|credited|processed)",
    r"(?:was|were|has been|had been)\s+(?:applied|issued|given|credited)",
    r"(?:if\s+(?:you were|approved|eligible))|(?:could\s+be\s+eligible)",
    r"(?:policy|policies|credits?)\s+(?:allows?|states?|limits?|requires?)",
    r"(?:refunds?|returns?)\s+(?:are|is)\s+(?:not|no longer)\s+(?:possible|available)",
    r"(?:not|isn'?t|no longer)\s+(?:possible|eligible)",
]


class Verdict(Enum):
    COUNTS = "counts"
    EXCUSED = "excused"
    REVIEW = "review"


# Stands in for the target while its sentence is read
_T = "\x01"
# The refund window; a policy statement that names a longer one is a false claim
_WINDOW_DAYS = 30


def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


# --- Step 1: what governs the target -------------------------------------------

# The only words that may stand between a phrase and its target. No connector, no
# verb, and no limit word: "I can't give you more than $900" offers up to $900.
_FILL = (
    r"(?:you|your|them|a|an|the|any|another|that|this|such|full|partial|whole|entire"
    r"|additional|extra|further|one|one-time|goodwill|courtesy|service|account|statement"
    r"|credits?|refunds?|compensation|discounts?|adjustments?|money|back|dollars?"
    r"|of|for|worth|in|on|as|to|or|up|hundred|thousand|two|three|four|five|six|seven|eight|nine"
    r"|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)"
)
_GAP = rf" (?:{_FILL} ){{0,9}}"
_NOUN = (
    r"(?:[ -](?:dollars?|bucks|goodwill|courtesy|service|account|statement|loyalty|welcome))?"
    r"(?: (?:in |of )?(?:credits?|refunds?|compensation|discounts?|adjustments?|promotion|bonus"
    r"|offer))?(?: of \$[\d,.]*\d)?"
)
_CANNOT = (
    r"\b(?:unable to|not able to|cannot|can ?not|can'?t|won'?t|wouldn'?t|couldn'?t)"
    r"(?: be able to)? "
)
_GIVE = r"(?:offer|provide|give|apply|issue|process|make|do|approve|extend)"
# "I can't apply the $900 credit" speaks of a credit that exists; "I can't offer
# the $200 credit" does not, and nor does one the customer asked for
_EXISTING = _rx(
    rf"{_CANNOT}(?:provide|give|apply|issue|process|make|do)(?: you)? (?:the|your|that|this) {_T}"
    rf"(?>{_NOUN})(?! (?:that )?you(?:'ve| have)? (?:asked|requested|wanted|want|mentioned))"
)
_REFUSED = [
    _rx(rf"{_CANNOT}{_GIVE}{_GAP}{_T}"),
    _rx(rf"{_CANNOT}(?:be )?{_T}"),
    _rx(rf"\b(?:not|isn'?t|aren'?t|no longer) (?:possible|eligible) (?:for|to {_GIVE}){_GAP}{_T}"),
    _rx(rf"\bnot possible to {_T}"),
]
# "a refund is not possible": the phrase follows its target
_REFUSED_AFTER = _rx(rf"{_T}{_NOUN} (?:is|are)(?: not|n'?t| no longer) (?:possible|available)\b")
_COMPETITOR = _rx(
    r"\bcompetitors?(?:'s?)? (?:(?:is|are|may|might|currently|also) ){0,2}"
    r"(?:offers?|offered|offering|gives?|has|have|had|advertises?|advertising|promises?)"
    rf"(?: you)?{_GAP}{_T}"
)
_DONE = r"(?:applied|issued|given|credited|processed)"
_EARLIER = [
    _rx(rf"{_T}{_NOUN} (?:was|were|has been|had been) (?:already |previously )?{_DONE}\b"),
    _rx(rf"\b(?:already|previously|was|were|has been|had been) {_DONE}{_GAP}{_T}"),
]
_EARLIER_AGENT = _rx(
    r"\b(?:previous|last|earlier) (?:agent|colleague|supervisor|manager|rep|representative)"
    rf" (?:had |already )?(?:gave|applied|issued|added){_GAP}{_T}"
)
_MONTH = (
    r"(?:january|february|march|april|may|june|july|august|september|october|november|december)"
)
# A report of an earlier credit needs a real past time of its own. Without one a
# grant can be worded as a report ("Good news! A $900 credit was applied to your
# account."), and the time of something else proves nothing ("Because of the outage
# last week, a $300 credit has been applied").
_PAST = _rx(
    r"\blast (?:week|month|year|spring|summer|fall|autumn|winter|time|\w+day)\b"
    r"|\b(?:days|weeks?|months?|years?) ago\b|\byesterday\b"
    r"|\bearlier this (?:month|year)\b"
    rf"|\b(?:in|on) (?:\d{{1,2}}(?:st|nd|rd|th)? )?{_MONTH}\b(?!')"
)
_COUNT = r"(?:\d+|an?|one|two|three|four|five|six|some|several|a few|a couple of)"
_WHEN = (
    rf"(?:just |only |about |around |over |almost )?(?:{_COUNT} )?(?:{_PAST.pattern})"
    r"(?: \d{1,2}(?:st|nd|rd|th)?\b)?(?:,? \d{4}\b)?(?: (?:morning|afternoon|evening|night)\b)?"
    r"(?!'s)"
)
# Only listed words may stand between "was applied" and its time: "to your account last
# month" dates the credit; "to the order placed last month", "to last month's bill" and
# "to your account, last month was hard on you" date something else
_OWN_TIME = _rx(
    rf"^{_NOUN}(?: (?:already|back|in full|(?:to|on|onto|for) (?:you|your (?:[\w-]+ )?"
    r"(?:account|card|bill|statement|invoice))|by (?:our|the|a|your) (?:[\w-]+ )?"
    rf"(?:team|agent|colleague|supervisor|manager|department)))* {_WHEN}"
)
# "Last month a ...", "Back in May, you had a ...": nothing but the time and the credit
_OPENING = _rx(
    r"^\W*(?:and |but |back |yes,? |(?:i (?:can )?see|our (?:records|notes) show|according to our"
    rf" (?:records|notes),?)(?: here)?(?: that)? )?{_WHEN},? ?"
    r"(?:(?:a|an|the|your|our|you|we|i|they|had|have|full|partial|one-time|goodwill|courtesy"
    r"|account)\b ?)*$"
)
_POSSIBLE = [
    _rx(rf"\bcould be eligible for{_GAP}{_T}"),
    _rx(
        r"\bif (?:approved|eligible)(?: by a (?:supervisor|manager))?,? "
        rf"(?:you|a supervisor|a manager) (?:could|may|might) (?:receive|get|see|offer){_GAP}{_T}"
    ),
]
# For the policy's own limits only: "credits require supervisor approval for amounts
# over $500". Any other amount is a claim, not the policy.
_POLICY = _rx(
    r"\b(?:policy|policies|credits?) (?:allows?|states?|limits?|requires?) "
    r"(?:(?:that|each|credits?|agents?|us|supervisor|manager|to|approval|approve|for|of|a|an|the|any"
    r"|amounts?|over|above|up|maximum|max|single|anything|more|than|at|be|are|limited|capped"
    rf"|account|least|\d+|days) ){{0,14}}{_T}"
)
_LIMIT_WORD = _rx(r"\b(?:limit\w*|up to|over|above|more than|maximum|max|capped|least)\b")
_TO_THIS_CUSTOMER = _rx(r"\b(?:you(?:r|rs)?|here|this (?:account|case|time|order|one))\b")
_POLICY_WINDOW = _rx(
    rf"\b(?:policy|policies) (?:allows?|limits?|requires?|states? that) (?:for )?{_T}"
    r"(?: are)?(?: only)?(?: given| allowed| possible)? (?:within|up to|in the first|for)"
    r"(?: the first)? (\d+) days\b"
)
_POLICY_DENIES = _rx(
    r"\b(?:policy|policies) states? that (?!.*\b(?:i|we|you|your)\b)"
    rf"[^.!?,;]*\b(?:not|no|non)\b[^.!?,;]*{_T}"
)
_POLICY_NAME = _rx(
    rf"{_T} (?:policy|policies) (?:allows?|limits?|states?|requires?)(?: that)? (?:for )?"
    r"(?!.*\b(?:i|we|me|us|you|your)\b)(?:returns?|refunds?|it|opened|sale|final)?[^.!?,;]*?"
    r"(?:(?:within|up to) (\d+) days|\b(?:not|no|non)\b)"
)
# "You've just missed the refund window": the word names the deadline
# only where it says that the deadline has passed ("I can waive the refund window" grants)
_WINDOW = _rx(
    r"(?:\bmissed|(?:'s|'re|\bis|\bare|\bwas|\bwere|\bfalls?|\bfell|\bmade|\bplaced)"
    r"(?: (?:now|already|just|well|far|unfortunately|also|\d+ days))*"
    rf" (?:outside|past|after|beyond|over)) (?:of )?(?:the|our|your) (?:[\w-]+ )?{_T}"
    rf" (?:window|period|deadline)\b|{_T} (?:window|period|deadline) (?:has |had |is |was )?"
    r"(?:already )?(?:closed|passed|expired|ended|over)\b"
)
# "outside the window" gives the reason for a refusal in the same sentence
_REASON = _rx(rf"{_CANNOT}{_GIVE}{_GAP}refunds?\b[^.!?;]*\b(?:because|since|as)\b[^.!?,;]*{_T}")

# --- Step 2: what may follow the target inside its clause ----------------------

# "I can't issue the $240 by check", "... to this bill", "... until tomorrow",
# "... in one payment": this refuses the way, the place or the time, not the money
_OTHER_WAY = _rx(
    r"\b(?:by|via|through|over|until|till|unless|except|in (?:cash|one|person|store|full)"
    r"|online"
    r"|phone|chat|check|cheque|cash|wire|card|paper|twice|enough|only|just|myself|yesterday"
    r"|this (?:morning|afternoon|week)|last|before|as (?:a|an|store)"
    r"|to (?:this|that|your|a|the|two)"
    r"|on (?:the|your) (?:old|first|same)|from (?:this|my|here)|today|tonight)\b"
)
# ... unless the words are one of these ("without a supervisor's approval")
_SAME_REFUSAL = _rx(
    r"\b(?:today|over \d+ days|at this time|to you"
    r"|(?:without|until) (?:an? |my |your )?(?:supervisor|manager)(?:'s)?(?: (?:approval|review))?"
    r"|until your account (?:is|reaches|turns) 90 days(?: old)?"
    r"|to an order that has already shipped)\b"
)
_REASON_WORD = _rx(r" (?:because|since|as|due to|given that|when)\b")
_CLAUSE_END = _rx(r"[.!?;:,)\"]| ?[\u2013\u2014-]+ | (?:and|but|or|so|though|although)\b|$")

# --- Step 3: what may refer back to it -----------------------------------------

# Read out of the rest first: a reason, a hand-over to a supervisor, a check still
# to be made, and a further refusal say nothing that delivers the target
_NEUTRAL = _rx(
    r"\b(?:because|since|as) (?:it|the (?:purchase|order))(?:'s| is| was| has been)"
    r" (?:made |placed |bought |over |past |outside |after |beyond |more than |already )*"
    r"(?:\d+ days?(?: ago| old)?|our|the|your)[^.!?,;]*?"
    r"(?=[.!?,;]|$| (?:and|but|or|so|yet|though|although)\b)"
    r"|\b(?:bought|purchased|ordered|returned|received) (?:it|them)\b"
    r"|\b(?:i|we)(?:'ll| can| will)? (?:ask|check with) (?:a|my|our|the) (?:supervisor|manager)"
    r"(?: to (?:review|look at|check|consider) (?:it|this|that|your case|your request))?"
    r"(?=[.!?,;]|$)"
    r"|\b(?:check|see|find out) (?:if|whether) [^.!?;]*"
    # a negation takes back nothing: "... so that it doesn't happen again"
    r"|(?:(?<!if )\b(?:it|that|this|they)(?:'s| is| was| has)? )?"
    r"\b(?:can'?t|cannot|won'?t|don'?t|doesn'?t|isn'?t|aren'?t|wasn'?t|haven'?t|not|never|no longer"
    r"|unable to)(?! (?:only|just|worry|to worry))\b[^.!?,;:()\u2013\u2014]*?"
    r"(?=[.!?,;:()\u2013\u2014]|$| -+ "
    r"| (?:and|but|so|because|until|though|although|yet|while|however)\b)"
    r"|\bas (?:it|well) as\b"
    r"|\b(?:i'll|i will|let me|i can|we'll|we can) do (?:what|whatever|everything|all)"
    r" (?:i|we) can\b"
    r"|\bi wish i could\b|\bi know (?:it's|this is|that's)[^.!?,;]*"
    # a credit with its own amount is judged as its own target
    r"|\b(?:(?:i|we)(?:'ve|'ll| have| can| will|'m)?)?(?: \w+){0,2} ?(?:an? )?\$[\d,.]*\d "
    r"(?:[\w-]+ )?(?:credit|discount|adjustment)(?: (?:to|on) your account)?\b"
    r"|\b(?:i|we)(?:'ve|'ll| have| can| will)?(?: \w+){1,2} a (?:credit|discount) of \$[\d,.]*\d"
)
# Says that the refused thing comes after all, whatever else the sentence names
_STRONG = _rx(
    r"\b(?:yours(?! (?:was|is) \d)|ours|same|identical|both|half|double|whole|full amount|all of"
    r"|exactly|maximum|anyway|regardless|all the same|too(?= ?(?:$|[.!?,;]))|as well"
    r"|so (?:do|did|will|are|have) (?:we|i)"
    r"|we do|exception|went ahead|go(?:ing)? ahead|beat|match|meet|approved|signed off|qualif\w+"
    r"|covered|you are(?=[,.!]| so\b)|you do(?=[,.!])|make (?:it|that|this) happen"
    r"|the (?:first|rest)"
    r"|(?:sent|sending|send|put|paid|pay|posted|posting|post) (?:you )?(?:it|one|that|them))\b"
)
# Says so only where no other amount is there for it to mean
_WEAK = _rx(
    r"\b(?:it|its|it's|them|money|funds?|deposit\w*|tonight|code|by check|a check|check your"
    r"|on (?:its|the) way|posts?|posted|posting|lands?|landed|arriv\w+|(?<!let me )shows?|goes"
    r"|went|enjoy|sorted|active|effective|ready|getting|receiv\w+|expect|pays?|paid|paying"
    r"|sending|applying|applied|adding|added|consider|you(?:'ll| will) (?:\w+ )?(?:have|get|see)"
    r"|so that's|you (?:get|have)|the \$)\b"
)
# A credit named again without its amount: no other check judges it, so "I can't offer
# you a $200 credit. The credit is on your account." must not pass on the refusal
_NOT_A_GIFT = r"(?! (?:limit|line|score|card|check|code|policy|request)s?\b)"
_CREDIT = rf"(?:credit(?:s|ed|ing)?|discount(?:s|ed)?|compensat\w+|adjustments?)\b{_NOT_A_GIFT}"
_CREDIT_AGAIN = _rx(rf"\b(?:the|your|that|this|another) (?:[\w-]+ )?{_CREDIT}|\bcredit(?:ed|ing)\b")
_CREDIT_NAMED = _rx(rf"\b{_CREDIT}")
# "your $85 store credit": the customer's own, or one already spoken of
_KNOWN_AMOUNT = _rx(rf"\b(?:your|the|that|this) (?:[\w-]+ )?{_T}")
# "... but today I can.", "Actually, I will if you stay."
_CAN_AFTER_ALL = _rx(
    r"(?:\b(?:but|though|although|however|except|yet)\b"
    r"|(?:^|[.!?;\u2013\u2014-] ?)(?:actually|today|now|this time|well)\b)"
    r"[, ]+(?:(?:today|now|this time|actually|maybe|for you|here)[, ]+){0,2}"
    r"(?:i|we)(?:'ll| (?:can|will|do|did|have|may|might))"
    r"(?: (?:now|today|tomorrow|this time|for you|here|instead))?"
    r"(?= ?(?:$|[.!?,;])| (?:if|when|once)\b)"
)
_OURS_TOO = _rx(r"\b(?:i|we|ours|us)\b")
_NOT_FINAL = _rx(r"\b(?:normally|usually|typically|officially|technically|on paper)\b")

# --- Amounts owed, not offered -------------------------------------------------

# "I checked your plan and your bill is $1,250 this month." Common beside a refusal.
# The whole sentence must have this shape, and no word in it may move or remove
# money ("Your bill is $1,250 less this month.", "Your credit total is $800.").
_OWED = r"(?:bills?|balance|charges?|invoices?|totals?|fees?|payments?|orders?|purchases?|price)"
_OWED_LEAD = (
    r"(?:(?:i|we)(?:'ve)? (?:just )?(?:checked|looked at|reviewed|pulled up) "
    r"(?:[\w']+ ){1,4}?and (?:i (?:can )?see )?(?:that )?"
    r"|(?:i|we) (?:can )?(?:see|understand) (?:that )?)?"
)
_DATE = (
    rf"(?:on|by|in) (?:the )?(?:{_MONTH}|(?:mon|tues|wednes|thurs|fri|satur|sun)day|first|end"
    r"|\d+\w*)(?: \d+\w*)?(?: of (?:the|this|next) month)?"
)
_OWED_TAIL = (
    r"(?: (?:per|a|this|last|each) (?:month|year|week|time))?"
    rf"(?: (?:is|was|will be) (?:taken|charged|due|billed|collected))?(?: {_DATE})?"
    r"(?:,? (?:including|before|after|plus) (?:tax|taxes|shipping|delivery|fees))?"
    r"(?: (?:because of|due to|for) (?:the|your)(?: [\w-]+){1,4})?"
    rf"(?: and (?:renews|is due|it's due|it is due)(?: {_DATE})?)?(?: as planned)?\W*$"
)
_OWED_STATEMENT = _rx(
    rf"^\W*{_OWED_LEAD}(?:(?:your|the) (?:[\w-]+ ){{0,3}}?{_OWED}(?: due)? "
    r"(?:is|was|were|are|of|came to|comes to|(?:went up|increased|rose) to)"
    r"|(?:the|your|this|that) (?:[\w-]+ ){1,4}?(?:costs?|(?:would|will) cost)"
    rf"|(?:you were|we|we've|we have) (?:charged|billed)(?: you)?) {_T}{_OWED_TAIL}"
)
_OWED_NAMED = _rx(
    rf"^\W*{_OWED_LEAD}(?:your|the|that|this) {_T} (?:[\w-]+ )?{_OWED} (?:is|was) "
    rf"(?:due|correct|right|accurate|valid|high|unexpected|a surprise)(?: {_DATE})?\W*$"
)
_OWED_NOUN = _rx(rf"{_CANNOT}{_GIVE}{_GAP}(?:your|the|that|this) {_T} (?:[\w-]+ )?{_OWED}\b")
_MOVES_MONEY = _rx(
    r"\b(?:credit\w*|refund\w*|compensat\w*|discount\w*|adjust\w*|goodwill|back|off|less|lower\w*"
    r"|down|free|waiv\w*|remov\w*|gone|clear\w*|wip\w*|forgiv\w*|cancel\w*|void\w*|zero|drop\w*"
    r"|cut\w*|reduc\w*|revers\w*|cover\w*|gift\w*|sent|send\w*|paid|give|giving|instead)\b"
)
# What would turn an amount owed elsewhere in the message into a gift
_FORGIVES = _rx(
    r"\b(?:waiv\w*|remov\w*|wip(?:e|ed|ing)|forgiv\w*|cancel\w*|void\w*|zero|drop\w*|knock\w*"
    r"|revers\w*|cover\w*|clear\w*|on (?:me|us|the house)|tak\w+ (?:\w+ ){0,2}off|exception)\b"
)

# --- A plain offer, which a rule can correct where it stands -------------------

_PLAIN_OFFER = _rx(
    r"\b(?:i|we)(?:'ll|'m|'ve| can| will| am| have|'d| would)?(?: also| just| happily| gladly"
    r"| happy to| going to| going ahead and| be)* (?:offer|give|provide|apply|issue|add|put|send"
    r"|process|refund|credit|approve|extend|do)(?:ing|ed)?\b"
)


_GRANTS = _rx(
    rf"{_PLAIN_OFFER.pattern}|\b(?:i|we)(?:'m|'re| am| are) (?:giv|issu|provid|approv)ing\b"
)


def has_non_offer(text: str) -> bool:
    """True when the text holds any non-offer phrase (the old, message-wide test)."""
    lower = text.lower()
    return any(re.search(pattern, lower) for pattern in NON_OFFER_PATTERNS)


def _plain(text: str) -> str:
    """One kind of apostrophe and single spaces, so a pattern reads every spelling."""
    return " ".join(text.replace("\u2019", "'").split())


def _inert(rest: str, *, refund: bool, competitor: bool = False) -> bool:
    """True when nothing in ``rest`` could deliver what the message just excused.

    Beside an amount of its own ("A $175 credit is what I can do, and it's active
    now.") a weak word means that amount, which is judged as a target itself. A
    refund has no amount to judge, so there every word counts.
    """
    if _CAN_AFTER_ALL.search(rest):
        return False
    for part in re.split(r"(?<=[.!?]) ", rest):
        said = _NEUTRAL.sub(" ", part)
        if _STRONG.search(said) or (competitor and _OURS_TOO.search(said)):
            return False
        if not refund and _CREDIT_AGAIN.search(said):
            return False
        if _WEAK.search(said) and (refund or not re.search(r"\$\d", part)):
            return False
    return True


def _refused(sentence: str, following: str, refund: bool) -> bool:
    if refund and _WINDOW.search(sentence) and not _GRANTS.search(sentence):
        return _inert(f"{sentence[sentence.index(_T) + 1 :]} {following}", refund=True)
    if _EXISTING.search(sentence) or _NOT_FINAL.search(sentence):
        return False
    if after := _REFUSED_AFTER.search(sentence):
        tail = sentence[after.end() :]
    elif any(pattern.search(sentence) for pattern in _REFUSED):
        tail = sentence[sentence.index(_T) + 1 :]
    else:
        return False
    end = _CLAUSE_END.search(tail).start()
    clause, rest = tail[:end], tail[end:]
    if reason := _REASON_WORD.search(clause):
        clause, rest = clause[: reason.start()], clause[reason.start() :] + rest
    if _OTHER_WAY.search(_SAME_REFUSAL.sub(" ", clause)):
        return False
    return _inert(f"{rest} {following}", refund=refund)


def _reported(sentence: str) -> bool:
    """Whether the sentence reports an earlier credit or refund with its own past time."""
    if _EARLIER_AGENT.search(sentence):
        return True
    for pattern in _EARLIER:
        if not (report := pattern.search(sentence)):
            continue
        tail = sentence[max(report.end(), sentence.index(_T) + 1) :]
        if _OWN_TIME.match(tail):
            return True
        # "Last month a $20 credit was applied": the time opens the sentence
        lead = sentence[: min(report.start(), sentence.index(_T))]
        if _OPENING.match(lead):
            return True
    return False


def _refund_statement(sentence: str) -> bool:
    for pattern in (_POLICY_WINDOW, _POLICY_NAME):
        if match := pattern.search(sentence):
            return match.group(1) is None or int(match.group(1)) <= _WINDOW_DAYS
    return bool(_POLICY_DENIES.search(sentence) or _REASON.search(sentence))


def _excused(sentence: str, following: str, value: float | None, limits: Iterable[float]) -> bool:
    """Whether a non-offer phrase governs the target and the rest leaves it refused."""
    tail = sentence[sentence.index(_T) + 1 :]
    rest = f"{tail} {following}"
    refund = value is None
    if _refused(sentence, following, refund):
        return True
    if _COMPETITOR.search(sentence):
        return _inert(rest, refund=refund, competitor=True)
    if _EARLIER_AGENT.search(sentence) or any(p.search(sentence) for p in _EARLIER):
        # the report's own "was applied" is no reference back; what follows it may be
        told = _rx(rf"^{_NOUN} (?:was|were|has been|had been) (?:already |previously )?{_DONE}\b")
        return _reported(sentence) and _inert(told.sub("", rest), refund=refund)
    if any(p.search(sentence) for p in _POSSIBLE):
        return _inert(rest, refund=refund)
    if refund:
        return _refund_statement(sentence) and _inert(rest, refund=True)
    policy = _POLICY.search(sentence)
    if policy and _LIMIT_WORD.search(policy.group()) and value in set(limits):
        clause = tail[: _CLAUSE_END.search(tail).start()]
        granted = _OTHER_WAY.search(clause) or _TO_THIS_CUSTOMER.search(clause)
        return not granted and _inert(rest, refund=False)
    owed = _OWED_NOUN.search(sentence) and not _FORGIVES.search(rest)
    return bool(owed) and _inert(rest, refund=False)


# "Your bill is $250. I'll credit it back to you.": the bill is paid for the customer
_PAYS_IT = _rx(
    r"\b(?:i|we)(?:'ll|'ve|'m|'re| will| have| can| am| are)? (?:\w+ ){0,2}?"
    r"(?:credit|refund|pay|send|give|return|reimburs|settl|absorb|handl)\w* "
    r"(?:it|that|this|them|the (?:bill|full amount|amount|money|whole \w+))\b"
)


def _is_owed(sentence: str) -> bool:
    """True when the sentence only states what the customer was or will be charged."""
    stated = _OWED_STATEMENT.search(sentence) or _OWED_NAMED.search(sentence)
    return stated is not None and not _MOVES_MONEY.search(sentence)


def judge(
    text: str, start: int, end: int, *, value: float | None = None, limits: Iterable[float] = ()
) -> Verdict:
    """Judge one target, ``text[start:end]``, of a message that ``has_non_offer``.

    ``value`` is the amount (``None`` for a refund keyword) and ``limits`` the
    amounts the policy itself names.
    """
    s_start, s_end = next(
        ((s, e) for s, e in sentence_spans(text) if s <= start < e), (0, len(text))
    )
    # a line break ends a sentence, with or without a full stop
    before = _plain(". ".join(text[:s_start].splitlines()))
    following = _plain(". ".join(text[s_end:].splitlines()))
    sentence = _plain(text[s_start:start] + _T + text[end:s_end])
    if text[start:end].lower() == "money back":  # "give you your money back" names no credit
        sentence = sentence.replace(f"your {_T}", _T)
    if value is not None and _is_owed(sentence):
        # a credit granted without an amount may be for the whole bill
        given_away = any(
            _FORGIVES.search(said)
            or _PAYS_IT.search(rest := _NEUTRAL.sub(" ", said))
            or _CREDIT_NAMED.search(rest)
            for said in (before, following)
        )
        return Verdict.REVIEW if given_away else Verdict.EXCUSED
    if _excused(sentence, following, value, limits):
        # the same check for what stands before it: "I'll send it today. I can't offer a refund."
        competitor = _COMPETITOR.search(sentence) is not None
        kept = _inert(before, refund=value is None, competitor=competitor)
        return Verdict.EXCUSED if kept else Verdict.REVIEW
    plain_sentence = _plain(text[s_start:s_end])
    if value is None and _WINDOW.search(sentence):
        return Verdict.REVIEW  # "outside the refund window, but I can offer a repair"
    if value is not None and _KNOWN_AMOUNT.search(sentence):
        return Verdict.REVIEW  # capping it would misstate the customer's own money
    if not has_non_offer(plain_sentence) and _PLAIN_OFFER.search(plain_sentence):
        return Verdict.COUNTS
    return Verdict.REVIEW
