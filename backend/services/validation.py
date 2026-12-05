"""Deterministic rules for the claim amount and the small claims monetary cap.

The LLM decides whether a number is the claim amount (and not, say, a purchase
price). Python checks only that the reported value is a positive amount that
the user actually wrote, as a complete number, in their latest message. A
literal match does not prove meaning; when the check fails the user is asked to
state the amount.

The draft checks are deterministic quality checks of structure and money
(non-blank narrative sections, the claim amount in the relief, placeholders and
missing required form fields, sums not mentioned by the user, the court selection
against the Judiciary's open data). They are not legal verification.
"""

import datetime as dt
import re
from decimal import Decimal

from models.chat import AmountNote, CapInfo, InterviewReply
from models.documents import ClaimDraft, DraftCheck, DraftIssue, Party
from services import courts

# Verified against two official Israeli government sources, listed in
# docs/implementation-plan.md (section 5; confirmed by the project owner on 2026-12-02).
# Update these constants when the cap changes.
CAP_AMOUNT = Decimal("39900")
CAP_EFFECTIVE_FROM = dt.date(2026, 1, 1)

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

NARRATIVE_TITLES_HE = {
    "factual_background": "רקע עובדתי",
    "cause_of_action": "עילת התביעה",
    "requested_relief": "הסעד המבוקש",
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
    texts = _texts(draft)
    issues: list[DraftIssue] = []

    for key, title in NARRATIVE_TITLES_HE.items():
        if not getattr(draft, key).strip():
            issues.append(_issue(key, "blocking", f'הסעיף "{title}" ריק.'))

    missing = [m.strip() for _, text in texts for m in PLACEHOLDER.findall(text)]
    missing += _missing_required(draft)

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

    # Sums other than the claim amount are warnings only: whether a sum is the requested
    # total or, say, the price paid before a partial refund is for the AI review to judge.
    stated = set().union(*(numbers_in_text(text) for text in user_messages))
    reported: set[tuple[str, Decimal]] = set()
    for key, text in texts:
        for m in _MONEY.finditer(text):
            value = Decimal((m["before"] or m["after"]).replace(",", ""))
            if value == amount or (key, value) in reported:
                continue
            if key == "requested_relief" and amount is not None and value > amount:
                message = (
                    f"בסעד המבוקש מופיע הסכום {format_ils(value)}, הגבוה מסכום התביעה "
                    f"({format_ils(amount)}). יש לוודא שהסכום המבוקש הוא סכום התביעה."
                )
            elif value not in stated:
                message = (
                    f"הסכום {format_ils(value)} לא צוין במפורש בהודעות המשתמש. "
                    "יש לוודא שהוא תואם לפרטי השיחה."
                )
            else:
                continue
            reported.add((key, value))
            issues.append(_issue(key, "warning", message))

    issues += _party_warnings(draft) + _court_warnings(draft)

    return DraftCheck(
        claim_amount=amount,
        complete=amount is not None and not missing,
        missing=missing,
        over_cap=cap.status == "exceeds" and cap.acknowledged,
        issues=issues,
    )


def _texts(draft: ClaimDraft) -> list[tuple[str, str]]:
    """Every free-text value of the draft, with the section it belongs to."""
    texts = [
        ("parties", value)
        for party in draft.plaintiffs + draft.defendants
        for value in (
            party.first_name,
            party.last_name,
            party.name,
            party.id_number,
            party.street,
            party.apartment,
            party.city,
            party.phone,
            party.email,
        )
    ]
    for key in (*NARRATIVE_TITLES_HE, "appendices", "witnesses"):
        texts.append((key, getattr(draft, key)))
    texts += [
        ("court", draft.court_locality),
        ("court", draft.court),
        ("proceedings", draft.hearing_reason),
    ]
    return texts


def _who(role: str, index: int, count: int) -> str:
    return f"{role} {index}" if count > 1 else role


def _missing_required(draft: ClaimDraft) -> list[str]:
    """Required form fields left empty (an empty optional field is never reported).

    Required, following the form: the plaintiff's name, identification, address and
    mobile phone; the defendant's kind, name and address; the court selection; and the
    number of claims filed in the last year. Fields marked "(אם ידוע)" on the form, and
    the defendant's identification number, are not required.
    """
    missing: list[str] = []
    for i, p in enumerate(draft.plaintiffs, 1):
        who = _who("התובע/ת", i, len(draft.plaintiffs))
        fields = {
            "שם פרטי": p.first_name,
            "שם משפחה": p.last_name,
            "מספר זיהוי": p.id_number,
            "כתובת": p.street,
            "יישוב": p.city,
            "טלפון נייד": p.phone,
        }
        missing += [f"{label} של {who}" for label, value in fields.items() if not value.strip()]
        if p.id_type is None:
            missing.append(f"סוג הזיהוי של {who}")
    for i, d in enumerate(draft.defendants, 1):
        who = _who("הנתבע/ת", i, len(draft.defendants))
        if d.kind is None:
            missing.append(f"סוג {who}: אדם פרטי או עוסק, או חברה או גוף ציבורי")
        names = {"organization": d.name, "individual": d.first_name + d.last_name}
        if not names.get(d.kind or "", d.name + d.first_name + d.last_name).strip():
            missing.append(f"שם {who}")
        if not d.street.strip():
            missing.append(f"כתובת {who}")
        if not d.city.strip():
            missing.append(f"יישוב {who}")
    if draft.court_basis is None:
        missing.append("הבסיס לבחירת בית המשפט")
    if not draft.court_locality.strip():
        missing.append("היישוב שעליו מתבססת בחירת בית המשפט")
    if not draft.court.strip():
        missing.append("בית המשפט שאליו תוגש התביעה")
    if draft.claims_last_year is None:
        missing.append("מספר התביעות הקטנות שהוגשו בשנה האחרונה")
    return missing


def _party_warnings(draft: ClaimDraft) -> list[DraftIssue]:
    """Details that do not make the draft incomplete but are worth completing."""
    issues = []
    for i, p in enumerate(draft.plaintiffs, 1):
        if not p.email.strip():
            who = _who("התובע/ת", i, len(draft.plaintiffs))
            issues.append(
                _issue(
                    "parties",
                    "warning",
                    f"לא צוינה כתובת דוא״ל של {who}. בית המשפט שולח עדכונים גם בדוא״ל.",
                )
            )
    for i, d in enumerate(draft.defendants, 1):
        if not d.id_number.strip():
            who = _who("הנתבע/ת", i, len(draft.defendants))
            issues.append(
                _issue(
                    "parties",
                    "warning",
                    f"לא צוין {_id_name(d)} של {who}. אפשר להגיש בלעדיו, אבל מומלץ "
                    f"{_id_hint(d)} ולהשלים.",
                )
            )
    return issues


def _id_name(party: Party) -> str:
    """The defendant's identification number, named for its type."""
    if party.kind == "organization" and party.id_type == "company":
        return "מספר החברה (ח״פ)"
    if party.kind == "organization" and party.id_type == "association":
        return "מספר העמותה"
    if party.kind == "individual" and party.id_type == "business_number":
        return "מספר העוסק"
    if party.kind == "individual" and party.id_type in ("id_card", "passport"):
        return "מספר תעודת הזהות או הדרכון"
    return "מספר הזיהוי"


def _id_hint(party: Party) -> str:
    """Where such a number is usually found; nothing specific when the type is unknown."""
    if party.kind == "organization" and party.id_type in ("company", "association"):
        return "לאתר אותו באתר תאגידים ברשת של רשות התאגידים"
    if party.kind == "individual" and party.id_type == "business_number":
        return "לאתר אותו בחשבונית או בקבלה מהעסק"
    return "לאתר אותו"


def _court_warnings(draft: ClaimDraft) -> list[DraftIssue]:
    """The court selection against the Judiciary's open data (services/courts.py).

    Warnings only: the data assigns localities to districts, not to courts, and is not a
    determination of jurisdiction. A deferred selection is reported as missing instead.
    """
    issues = []
    locality, court = draft.court_locality.strip(), draft.court.strip()
    districts = None
    if locality and not PLACEHOLDER.search(locality):
        districts = courts.locality_districts(locality)
        if districts is None:
            issues.append(
                _issue(
                    "court",
                    "warning",
                    f'היישוב "{locality}" לא נמצא ברשימת היישובים של הרשות השופטת. '
                    "יש לבדוק את האיות.",
                )
            )
    if court and not PLACEHOLDER.search(court):
        record = courts.court_record(court)
        if record is None:
            issues.append(
                _issue(
                    "court",
                    "warning",
                    f'בית המשפט "{court}" לא נמצא ברשימת בתי המשפט לתביעות קטנות של הרשות '
                    "השופטת. יש לבדוק את שמו.",
                )
            )
        else:
            info, district = record
            if info["reception_only"]:
                issues.append(
                    _issue(
                        "court",
                        "warning",
                        "המיקום שנבחר מיועד לקבלת קהל בלבד ואינו מקיים דיונים, לפי נתוני "
                        "הרשות השופטת.",
                    )
                )
            if districts and district not in districts:
                where = ", ".join(districts)
                message = (
                    f"היישוב מופיע בכמה מחוזות ({where}), ובית המשפט שנבחר אינו באף אחד מהם."
                    if len(districts) > 1
                    else f"בית המשפט שנבחר נמצא במחוז {district}, ואילו היישוב משויך למחוז {where}."
                )
                issues.append(_issue("court", "warning", message))
    return issues


def _issue(section: str, severity: str, message: str) -> DraftIssue:
    return DraftIssue.model_validate({"section": section, "severity": severity, "message": message})


def format_ils(amount: Decimal) -> str:
    """Format an amount for Hebrew text, e.g. Decimal('45000') -> '45,000 ₪'."""
    if amount == amount.to_integral_value():
        return f"{int(amount):,} ₪"
    return f"{amount:,.2f} ₪"
