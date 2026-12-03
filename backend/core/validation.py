"""Deterministic rules for the claim amount and the small claims monetary cap.

The LLM decides whether a number is the claim amount (and not, say, a purchase
price). Python checks only that the reported value is a positive amount that
the user actually wrote, as a complete number, in their latest message. A
literal match does not prove meaning; when the check fails the user is asked to
state the amount.
"""

import datetime as dt
import re
from decimal import Decimal

from models.chat import AmountNote, CapInfo, InterviewReply

# Verified against two official Israeli government sources (confirmed by the
# project owner on 2026-12-02). Update these constants when the cap changes.
CAP_AMOUNT = Decimal("39900")
CAP_EFFECTIVE_FROM = dt.date(2026, 1, 1)
CAP_SOURCES = (
    # Primary: Ministry of Justice notice on the small-claims amount.
    "https://www.gov.il/BlobFolder/generalpage/fees_3/he/8869-11-19_fees_scf1126.pdf",
    # Secondary: gov.il service page for filing a small claim.
    "https://www.gov.il/he/service/filing_a_small_claim",
)

_CANONICAL_AMOUNT = re.compile(r"\d+(?:\.\d{1,2})?")

# A complete number as people write it: optional thousands commas and decimals,
# with any dashes or minus signs (and spaces) written directly before it.
# Partial numbers never match ("3000" in "13000").
_NUMBER = re.compile(
    r"(?P<minus>[-−–—][-−–—\s]*)?"
    r"(?<![\d.,])(?P<digits>\d{1,3}(?:,\d{3})+|\d+)(?P<fraction>\.\d+)?"
    r"(?![\d]|[.,]\d)"
)


def parse_amount(raw: str | None) -> Decimal | None:
    """A canonical positive amount ("3200", "3200.50"); anything else is None."""
    raw = (raw or "").strip()
    if not _CANONICAL_AMOUNT.fullmatch(raw):
        return None
    value = Decimal(raw)
    return value if value > 0 else None


def numbers_in_text(text: str) -> set[Decimal]:
    """Every complete number written with digits, keeping its sign and decimals.

    Conservatively, any dash or minus sign before a number makes it negative, with
    one exception: a single hyphen attached to a preceding letter or digit, as in
    the Hebrew prefix "ב-3,200" or the range "3000-4000", is not a sign.
    """
    numbers = set()
    for m in _NUMBER.finditer(text):
        value = Decimal(m["digits"].replace(",", "") + (m["fraction"] or ""))
        start = m.start("minus")
        joined = m["minus"] == "-" and start > 0 and text[start - 1].isalnum()
        numbers.add(-value if m["minus"] and not joined else value)
    return numbers


def is_stated_in(amount: Decimal, text: str) -> bool:
    """True if ``amount`` appears in ``text`` as a complete number."""
    return amount in numbers_in_text(text)


def validated_amount(amount: Decimal | None, user_messages: list[str]) -> Decimal | None:
    """A client-supplied amount counts only if the user wrote it somewhere.

    Limitation: this shows only that the number appears in some user message, not
    that it is still the user's current claim amount. An amount the user later
    corrected or withdrew can still match. Detecting that contradiction is left to
    the LLM (see the "Application status" section of the interview prompt).
    """
    if amount is not None and any(is_stated_in(amount, text) for text in user_messages):
        return amount
    return None


def resolve_claim_amount(
    current: Decimal | None, reply: InterviewReply, latest_message: str
) -> tuple[Decimal | None, AmountNote | None]:
    """The claim amount after this turn, and a note when it could not be recorded."""
    if reply.claim_amount_update == "none":
        return current, None
    if reply.claim_amount_update == "withdrawn":
        return (None, "withdrawn") if current is not None else (None, None)

    amount = parse_amount(reply.claim_amount)
    if amount is None:
        return current, "invalid"
    if not is_stated_in(amount, latest_message):
        return current, "needs_clarification"
    return amount, None


def check_cap(amount: Decimal | None, ack_amount: Decimal | None = None) -> CapInfo:
    """Compare the amount with the cap ("up to" the cap is allowed).

    An acknowledgement counts only for the exact amount it was given for, so it
    resets automatically whenever the claim amount changes. The amount itself is
    never modified.
    """
    info = CapInfo(status="unknown", cap_amount=CAP_AMOUNT, effective_from=CAP_EFFECTIVE_FROM)
    if amount is None:
        return info
    if amount <= CAP_AMOUNT:
        info.status = "within"
        return info
    info.status = "exceeds"
    info.excess = amount - CAP_AMOUNT
    info.acknowledged = ack_amount == amount
    if not info.acknowledged:
        since = f"{CAP_EFFECTIVE_FROM.day}.{CAP_EFFECTIVE_FROM.month}.{CAP_EFFECTIVE_FROM.year}"
        info.notice_he = (
            f"סכום התביעה שציינת ({format_ils(amount)}) גבוה מתקרת התביעות הקטנות "
            f"({format_ils(CAP_AMOUNT)}, בתוקף מיום {since}) ב-{format_ils(info.excess)}. "
            "באפשרותך לעדכן את סכום התביעה, או להמשיך עם הסכום הנוכחי. "
            "אם תבחר להמשיך, הטיוטה תסומן באזהרה שהסכום עולה על התקרה. "
            "הסכום לא ישתנה ללא אישורך."
        )
    return info


def format_ils(amount: Decimal) -> str:
    """Format an amount for Hebrew text, e.g. Decimal('45000') -> '45,000 ₪'."""
    if amount == amount.to_integral_value():
        return f"{int(amount):,} ₪"
    return f"{amount:,.2f} ₪"
