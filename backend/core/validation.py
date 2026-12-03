"""Deterministic rules for the claim amount and the small claims monetary cap.

The LLM decides whether a number is the claim amount (and not, say, a purchase
price). Python checks only that the reported value is a positive amount that
the user actually wrote, as a complete number, in their latest message. A
literal match does not prove meaning; when the check fails the user is asked to
state the amount.

The draft checks are deterministic quality checks of structure and money
(non-blank sections, the claim amount in the relief, placeholders, sums not
mentioned by the user). They are not legal verification.
"""

import datetime as dt
import re
from decimal import Decimal

from models.chat import AmountNote, CapInfo, InterviewReply
from models.documents import ClaimDraft, DraftCheck, DraftIssue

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
            f"סכום התביעה שצוין ({format_ils(amount)}) גבוה מתקרת התביעות הקטנות "
            f"({format_ils(CAP_AMOUNT)}, בתוקף מיום {since}) ב-{format_ils(info.excess)}. "
            "אפשר לעדכן את סכום התביעה, או להמשיך עם הסכום הנוכחי. "
            "בהמשך עם הסכום הנוכחי, הטיוטה תסומן באזהרה שהסכום עולה על התקרה. "
            "הסכום לא ישתנה ללא אישור."
        )
    return info


# --- Draft checks ---------------------------------------------------------------

SECTION_TITLES_HE = {
    "title": "כותרת",
    "parties": "פרטי הצדדים",
    "factual_background": "רקע עובדתי",
    "cause_of_action": "עילת התביעה",
    "requested_relief": "הסעד המבוקש",
    "appendices": "רשימת נספחים",
}

PLACEHOLDER = re.compile(r"\[להשלים:\s*([^\]]*)\]")

# A sum written with a currency marker: "3,200 ₪", "₪3,200", '500 ש"ח', "500 שקלים".
_MONEY = re.compile(
    r"₪\s*(?P<before>\d[\d,]*(?:\.\d+)?)"
    r"|(?P<after>\d[\d,]*(?:\.\d+)?)\s*(?:₪|ש\"ח|ש״ח|שקלים|שקל|ש'ח)"
)


def check_draft(
    draft: ClaimDraft, amount: Decimal | None, cap: CapInfo, user_messages: list[str]
) -> DraftCheck:
    """Deterministic checks of one draft version. Not legal verification."""
    sections = draft.model_dump()
    issues: list[DraftIssue] = []

    for key, text in sections.items():
        if not text.strip():
            issues.append(_issue(key, "blocking", f'הסעיף "{SECTION_TITLES_HE[key]}" ריק.'))

    missing = [m.strip() for text in sections.values() for m in PLACEHOLDER.findall(text)]

    relief = draft.requested_relief
    if amount is not None and not is_stated_in(amount, relief):
        issues.append(
            _issue(
                "requested_relief",
                "blocking",
                f"הסעד המבוקש אינו כולל את סכום התביעה ({format_ils(amount)}).",
            )
        )
    if amount is None and not PLACEHOLDER.search(relief):
        issues.append(
            _issue(
                "requested_relief",
                "blocking",
                "סכום התביעה לא נקבע, ולכן הסעד המבוקש צריך לסמן אותו להשלמה.",
            )
        )

    stated = set().union(*(numbers_in_text(text) for text in user_messages))
    reported: set[tuple[str, Decimal]] = set()
    for key, text in sections.items():
        for m in _MONEY.finditer(text):
            value = Decimal((m["before"] or m["after"]).replace(",", ""))
            if value != amount and value not in stated and (key, value) not in reported:
                reported.add((key, value))
                issues.append(
                    _issue(
                        key,
                        "warning",
                        f"הסכום {format_ils(value)} לא צוין במפורש בהודעות המשתמש. "
                        "יש לוודא שהוא תואם לפרטי השיחה.",
                    )
                )

    return DraftCheck(
        claim_amount=amount,
        complete=amount is not None and not missing,
        missing=missing,
        over_cap=cap.status == "exceeds" and cap.acknowledged,
        issues=issues,
    )


def _issue(section: str, severity: str, message: str) -> DraftIssue:
    return DraftIssue.model_validate({"section": section, "severity": severity, "message": message})


def format_ils(amount: Decimal) -> str:
    """Format an amount for Hebrew text, e.g. Decimal('45000') -> '45,000 ₪'."""
    if amount == amount.to_integral_value():
        return f"{int(amount):,} ₪"
    return f"{amount:,.2f} ₪"
