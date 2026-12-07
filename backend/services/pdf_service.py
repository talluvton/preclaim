"""The statement of claim as the official small claims form (טופס 114), filled in.

The template (resources/sc21825-template.pdf) is a static nine-page PDF without form
fields, so the draft is drawn onto it at fixed coordinates measured from the
template. Nothing is ever cut: a value that does not fit its field at 10pt or 9pt
is replaced by a pointer and written in full on continuation pages, which are
appended after page 9 so that the form's "עמוד X מתוך 9" footers stay correct. A
numbered list (claim reasons, documents, witnesses) fills the form's numbered slots
in order while each item fits its own slot; from the first item that does not fit,
or when the slots run out, one slot points to the continuation pages and the rest of
the list continues there in order, with the same numbers. An item is never split.
A notice page for the user's review is placed first when there is anything to report.

Never filled: the case number and the dates. The three signature places get a textual
signature (the first plaintiff's name and ID number) only when the user explicitly
approved it for this version; otherwise they stay blank. Deterministic; no LLM call.
The PDF is built in memory and never stored or logged.
"""

import re
from dataclasses import dataclass, field
from decimal import Decimal
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from models.documents import ClaimDraft, Party
from services.rtl import to_visual
from services.validation import format_ils

RESOURCES = Path(__file__).parents[1] / "resources"
TEMPLATE = RESOURCES / "sc21825-template.pdf"
FONT = "LiberationSans"  # covers Hebrew, Latin, digits and ₪ (OFL-1.1)
pdfmetrics.registerFont(TTFont(FONT, str(RESOURCES / "fonts" / "LiberationSans-Regular.ttf")))

PAGE_W, PAGE_H = A4
FORM_PAGES = 9
SIZES = (10, 9)  # a field is never written smaller than 9pt
CAPTION_SIZE = 8  # the defendants' numbers beside the form's headings, not a field
LEADING = 1.25
PAD = 3
INK = (0.09, 0.2, 0.34)
PLACEHOLDER_INK = (0.47, 0.31, 0.0)
SEE_CONTINUATION = "ראו דף המשך"
LIST_ON_CONTINUATION = "פירוט מלא בדף ההמשך"
CONTINUED = "(המשך)"

NOTICE_TITLE = "הערות לטיוטה"
NOTICE_TEXT = "דף זה נועד לעיונך בלבד ואינו חלק מטופס כתב התביעה הרשמי. יש להסיר אותו לפני ההגשה."
CONTINUATION_TITLE = "דף המשך לכתב התביעה"

# --- Template layout ------------------------------------------------------------
# Rectangles are (x0, top, x1, bottom) and marks are (x, y) centres, in points from
# the page's top-left corner, measured from this edition of the template (טופס 114,
# מהדורה חמישית). Page numbers are 0-based.

Rect = tuple[float, float, float, float]
Point = tuple[float, float]

PLAINTIFF_SLOTS: list[dict] = [  # page 1
    {
        "first_name": (309, 291, 518, 311),
        "last_name": (69, 291, 309, 311),
        "id_number": (69, 330, 309, 352),
        "street": (414, 372, 518, 391),
        "apartment": (309, 372, 414, 391),
        "city": (69, 372, 309, 391),
        "phone": (309, 411, 518, 430),
        "email": (69, 411, 309, 430),
        "id_type": {"id_card": (504.3, 335.2), "passport": (399.7, 335.2)},
        "minor": (515.8, 448.3),
    },
    {
        "first_name": (309, 503, 518, 522),
        "last_name": (69, 503, 309, 522),
        "id_number": (69, 542, 309, 564),
        "street": (395, 584, 518, 603),
        "apartment": (309, 584, 395, 603),
        "city": (69, 584, 309, 603),
        "phone": (309, 622, 518, 642),
        "email": (69, 622, 309, 642),
        "id_type": {"id_card": (501.9, 546.2), "passport": (378.3, 546.2)},
        "minor": (514.7, 657.5),
    },
]
# The form puts individual defendants (page 2) before organizations (page 3), so with
# several defendants a "caption", beside the slot's heading, names the defendant's number
# in the claim (its order in the draft), which the claim's text uses.
INDIVIDUAL_DEFENDANT_SLOTS: list[dict] = [  # page 2: individuals and sole traders
    {
        "caption": (62, 188, 225, 205),
        "first_name": (309, 243, 518, 262),
        "last_name": (69, 243, 309, 262),
        "id_number": (69, 282, 309, 304),
        "street": (387.5, 324, 518, 343),
        "apartment": (309, 324, 387.5, 343),
        "city": (69, 324, 309, 343),
        "phone": (309, 362, 518, 384),
        "email": (69, 362, 309, 384),
        "id_type": {
            "id_card": (506.1, 288.2),
            "passport": (426.0, 288.2),
            "business_number": (376.5, 286.2),
        },
        "minor": (514.7, 394.0),
    },
    {
        "caption": (62, 423, 164, 440),
        "first_name": (309, 468, 518, 487),
        "last_name": (69, 468, 309, 487),
        "id_number": (69, 507, 309, 528),
        "street": (387.5, 548, 518, 567),
        "apartment": (309, 548, 387.5, 567),
        "city": (69, 548, 309, 567),
        "phone": (309, 587, 518, 609),
        "email": (69, 587, 309, 609),
        "id_type": {
            "id_card": (504.9, 512.2),
            "passport": (424.8, 512.2),
            "business_number": (375.3, 511.0),
        },
        "minor": (514.7, 624.6),
    },
]
ORGANIZATION_SLOTS: list[dict] = [  # page 3: companies and public bodies
    {
        "caption": (62, 50, 310, 67),
        "name": (69, 149, 518, 172),
        "id_number": (69, 196, 304, 218),
        "street": (304, 299, 518, 321),
        "city": (69, 299, 304, 321),
        "phone": (304, 344, 518, 368),
        "email": (69, 344, 304, 368),
        "id_type": {
            "company": (502.5, 202.0),
            "association": (408.2, 202.0),
            "local_council": (502.5, 228.4),
            "government_office": (408.2, 228.4),
            "other": (408.2, 254.9),
        },
    },
    {
        "caption": (62, 401, 250, 418),
        "name": (69, 455, 518, 478),
        "id_number": (69, 502, 304, 524),
        "street": (304, 599, 518, 622),
        "city": (69, 599, 304, 622),
        "phone": (304, 645, 518, 669),
        "email": (69, 645, 304, 669),
        "id_type": {
            "company": (504.3, 507.3),
            "association": (410.0, 507.3),
            "local_council": (504.3, 531.9),
            "government_office": (410.0, 531.9),
            "other": (410.0, 556.6),
        },
    },
]
# "צירפתי פרטים של ... נוספים בעמוד נפרד" on pages 1, 2 and 3.
MORE_PARTIES_BOX: dict[int, Point] = {0: (514.7, 679.3), 1: (514.7, 646.4), 2: (514.7, 689.4)}

COURT_HEADER: Rect = (267, 63, 522, 85)  # page 1
AMOUNT: Rect = (69, 76, 345, 98)  # page 4
DEMAND: dict[str, Point] = {
    "replace": (332.0, 107.9),
    "repair": (239.9, 107.9),
    "cancel": (147.9, 107.9),
}
REASON_SLOTS: list[tuple[int, Rect]] = [  # "נימוקי התביעה" 1-6 on page 4, 7-10 on page 5
    (3, (72, 324, 505, 380)),
    (3, (72, 390, 505, 451)),
    (3, (72, 461, 505, 528)),
    (3, (72, 538, 505, 610)),
    (3, (72, 621, 505, 692)),
    (3, (72, 703, 505, 775)),
    (4, (72, 51, 505, 104)),
    (4, (72, 114, 505, 168)),
    (4, (72, 178, 505, 231)),
    (4, (72, 241, 501, 294)),
]
CLAIMS_LAST_YEAR: Rect = (291, 310, 324, 326)  # page 5
DOCUMENT_SLOTS: list[Rect] = [(72, 233 + 34.5 * i, 505, 255 + 34.5 * i) for i in range(6)]  # p6
WITNESS_SLOTS: list[Rect] = [(72, 624 + 34.5 * i, 505, 646 + 34.5 * i) for i in range(3)]  # p6
COURT_BASIS: dict[str, Point] = {  # page 7
    "defendant_residence": (498.1, 249.1),
    "defendant_business": (498.1, 265.3),
    "obligation_place": (498.1, 281.5),
    "plaintiff_residence": (498.1, 297.7),
    "plaintiff_business": (498.1, 330.1),
}
COURT_LOCALITY: Rect = (69, 363, 383, 380)  # page 7, written over the short underline
COURT: Rect = (69, 387, 324, 404)  # page 7
HEARING: dict[str, Point] = {
    "courtroom": (517.2, 556.2),
    "video": (517.2, 572.4),
    "written": (517.2, 588.6),
}
HEARING_REASON: Rect = (69, 630, 522, 679)  # page 7
# Above the "חתימת התובע" lines on pages 5, 7 and 9, clear of the form's ✕ marks and of
# the date line on page 7. One line only: a signature that does not fit is not drawn.
SIGNATURES: list[tuple[int, Rect]] = [
    (4, (74, 409, 240, 423)),
    (6, (69, 694, 236, 708)),
    (8, (69, 683, 192, 696)),
]

PARTY_LABELS = {
    "first_name": "שם פרטי",
    "last_name": "שם משפחה",
    "name": "שם",
    "id_number": "מספר זיהוי",
    "street": "כתובת",
    "apartment": "מספר דירה",
    "city": "יישוב",
    "phone": "טלפון",
    "email": "כתובת דוא״ל",
}
ID_TYPE_LABELS = {
    "id_card": "תעודת זיהוי",
    "passport": "דרכון",
    "business_number": "מספר עוסק",
    "company": "חברה",
    "association": "עמותה",
    "local_council": "מועצה מקומית",
    "government_office": "משרד ממשלתי",
    "other": "אחר",
}


# --- Text -------------------------------------------------------------------------


def _width(text: str, size: float) -> float:
    return pdfmetrics.stringWidth(text, FONT, size)


def _wrap(text: str, width: float, size: float) -> list[str]:
    """Logical lines that fit the width. A word wider than the line is broken by
    characters, so every line holds at least one character and wrapping always ends."""
    lines: list[str] = []
    for paragraph in text.split("\n"):
        line = ""
        for word in paragraph.split():
            while _width(word, size) > width:
                cut = len(word) - 1
                while cut > 1 and _width(word[:cut], size) > width:
                    cut -= 1
                if line:
                    lines.append(line)
                    line = ""
                lines.append(word[:cut])
                word = word[cut:]
            candidate = f"{line} {word}" if line else word
            if line and _width(candidate, size) > width:
                lines.append(line)
                line = word
            else:
                line = candidate
        lines.append(line)
    return lines


def _fit(text: str, rect: Rect) -> tuple[float, list[str]] | None:
    """The largest allowed size at which the text fits the rectangle, with its lines."""
    x0, top, x1, bottom = rect
    for size in SIZES:
        lines = _wrap(text, x1 - x0 - 2 * PAD, size)
        if len(lines) * size * LEADING <= bottom - top:
            return size, lines
    return None


def _draw_lines(c: Canvas, lines: list[str], x_right: float, top: float, size: float) -> None:
    """Right-aligned lines in visual order; `top` is from the page's top edge."""
    c.setFont(FONT, size)
    for i, line in enumerate(lines):
        c.setFillColorRGB(*(PLACEHOLDER_INK if "[להשלים" in line else INK))
        baseline = top + size * 0.95 + i * size * LEADING
        c.drawRightString(x_right, PAGE_H - baseline, to_visual(line))


def _draw_fitted(c: Canvas, fitted: tuple[float, list[str]], rect: Rect) -> None:
    """Short fields are centred vertically; larger boxes are filled from the top."""
    size, lines = fitted
    x0, top, x1, bottom = rect
    height = len(lines) * size * LEADING
    start = top + (bottom - top - height) / 2 if bottom - top < 30 else top + 2
    _draw_lines(c, lines, x1 - PAD, start, size)


def _mark(c: Canvas, point: Point) -> None:
    """Fill a radio button."""
    c.setFillColorRGB(*INK)
    c.circle(point[0], PAGE_H - point[1], 2.4, stroke=0, fill=1)


def _tick(c: Canvas, point: Point) -> None:
    """Tick a checkbox."""
    x, y = point[0], PAGE_H - point[1]
    c.setStrokeColorRGB(*INK)
    c.setLineWidth(1.4)
    path = c.beginPath()
    path.moveTo(x - 3.5, y)
    path.lineTo(x - 1, y - 3)
    path.lineTo(x + 4, y + 4)
    c.drawPath(path, stroke=1, fill=0)


# --- Filling the form --------------------------------------------------------------


@dataclass
class _Form:
    """One canvas per template page, and what continues on the continuation pages."""

    pages: list[tuple[BytesIO, Canvas]] = field(default_factory=list)
    continuation: list[tuple[str, str]] = field(default_factory=list)  # (heading, text)

    def __post_init__(self) -> None:
        for _ in range(FORM_PAGES):
            buffer = BytesIO()
            self.pages.append((buffer, Canvas(buffer, pagesize=A4)))

    def canvas(self, page: int) -> Canvas:
        return self.pages[page][1]

    def text(self, page: int, rect: Rect, value: str, heading: str) -> None:
        """A field; if it does not fit, a pointer here and the full value continues."""
        value = value.strip()
        if not value:
            return
        fitted = _fit(value, rect)
        if fitted is None:
            self.continuation.append((heading, value))
            fitted = _fit(SEE_CONTINUATION, rect) or (SIZES[-1], [SEE_CONTINUATION])
        _draw_fitted(self.canvas(page), fitted, rect)

    def items(self, page_slots: list[tuple[int, Rect]], items: list[str], heading: str) -> None:
        """A numbered list in the form's numbered slots, item N in slot N. The items
        that fit their own slots, up to the first one that does not, stay on the form;
        if any are left, the next slot points to the continuation pages, where the rest
        continues in order with the same numbers."""
        fitted: list[tuple[float, list[str]]] = []
        for item, (_, rect) in zip(items, page_slots, strict=False):
            fit = _fit(item, rect)
            if fit is None:
                break
            fitted.append(fit)
        if len(fitted) < len(items):
            fitted = fitted[: len(page_slots) - 1]  # keep a slot for the pointer
        for (page, rect), fit in zip(page_slots, fitted, strict=False):
            _draw_fitted(self.canvas(page), fit, rect)
        placed = len(fitted)
        if placed == len(items):
            return
        rest = "\n".join(f"{i}. {item}" for i, item in enumerate(items[placed:], placed + 1))
        if placed == 0:
            pointer = LIST_ON_CONTINUATION
        elif placed + 1 == len(items):
            pointer = f"סעיף {placed + 1}: ראו דף המשך"
        else:
            pointer = f"סעיפים {placed + 1} עד {len(items)}: ראו דף המשך"
        self.continuation.append((f"{heading} {CONTINUED}" if placed else heading, rest))
        page, rect = page_slots[placed]
        _draw_fitted(self.canvas(page), _fit(pointer, rect), rect)  # type: ignore[arg-type]

    def caption(self, page: int, rect: Rect, text: str) -> None:
        """A short note in small type, on one line; left out if it does not fit."""
        if _width(text, CAPTION_SIZE) <= rect[2] - rect[0] - 2 * PAD:
            _draw_fitted(self.canvas(page), (CAPTION_SIZE, [text]), rect)

    def party(self, page: int, slot: dict, party: Party, who: str) -> None:
        """One party in one of the form's party slots."""
        values = _party_values(party)
        if "name" in slot:  # an organization: the page has no apartment field
            values["street"] = ", ".join(
                v for v in (values["street"], values.pop("apartment")) if v
            )
        for key, value in values.items():
            if key in slot:
                self.text(page, slot[key], value, f"{PARTY_LABELS[key]} – {who}")
        if party.id_type in slot["id_type"]:
            _mark(self.canvas(page), slot["id_type"][party.id_type])
        if party.minor and "minor" in slot:
            _tick(self.canvas(page), slot["minor"])


def _party_values(party: Party) -> dict[str, str]:
    keys = ["name"] if party.kind == "organization" else ["first_name", "last_name"]
    if party.kind is None:
        keys = ["name", "first_name", "last_name"]
    keys += ["id_number", "street", "apartment", "city", "phone", "email"]
    return {key: getattr(party, key).strip() for key in keys}


def _party_text(party: Party, note: str = "") -> str:
    """A party on a continuation page, as labelled lines."""
    lines = [note] if note else []
    if party.id_type:
        lines.append(f"סוג זיהוי: {ID_TYPE_LABELS[party.id_type]}")
    lines += [f"{PARTY_LABELS[k]}: {v}" for k, v in _party_values(party).items() if v]
    if party.minor:
        lines.append("קטין/ה")
    return "\n".join(lines)


def _paragraphs(text: str) -> list[str]:
    """Paragraphs separated by a blank line (which may hold spaces), as in the preview."""
    return [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]


def _lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


# Numbering the user typed: "3." or "3)" and a space at the start of a line. A date
# ("5.11.2026"), an amount ("3,200") or a year ("2026.") never matches. The same rules
# are in frontend/src/lib/numberedItems.ts, so the preview, the Markdown and the PDF
# number a draft alike; tests/numbering_cases.json is checked against both.
_TYPED_NUMBER = re.compile(r"([0-9]{1,3})[.)]\s+")


def _typed_number(line: str) -> int | None:
    match = _TYPED_NUMBER.match(line.lstrip())
    return int(match.group(1)) if match else None


def _split_numbered(paragraph: str) -> list[str]:
    """A paragraph whose first line starts with a typed number is split before each
    line that starts with the next number (3., then 4., ...). Other line breaks stay."""
    lines = paragraph.split("\n")
    number = _typed_number(lines[0])
    if number is None:
        return [paragraph]
    items = [[lines[0]]]
    for line in lines[1:]:
        if _typed_number(line) == number + 1:
            number += 1
            items.append([line])
        else:
            items[-1].append(line)
    return ["\n".join(item).strip() for item in items]


def _without_typed_number(item: str, *numbers: int) -> str:
    """The item without a typed number that repeats the number the list gives it."""
    match = _TYPED_NUMBER.match(item)
    if match and int(match.group(1)) in numbers and item[match.end() :].strip():
        return item[match.end() :].strip()
    return item


def numbered_items(text: str, start: int = 1) -> list[str]:
    """The numbered items of a narrative section whose first item is number `start`:
    paragraphs separated by a blank line, and lines the user numbered consecutively. A
    typed number equal to the item's number in the claim or in its section is dropped."""
    items = [item for paragraph in _paragraphs(text) for item in _split_numbered(paragraph)]
    return [_without_typed_number(item, start + i, i + 1) for i, item in enumerate(items)]


def list_items(text: str) -> list[str]:
    """One item per line (documents, witnesses), without a typed number equal to its own."""
    return [_without_typed_number(line, i) for i, line in enumerate(_lines(text), 1)]


def reasons(draft: ClaimDraft) -> list[str]:
    """The claim reasons in the form's numbered list: facts, then grounds, then relief,
    numbered on across the three sections."""
    items: list[str] = []
    for section in (draft.factual_background, draft.cause_of_action, draft.requested_relief):
        items += numbered_items(section, len(items) + 1)
    return items


def _fill(form: _Form, draft: ClaimDraft, amount: Decimal | None) -> None:
    plaintiffs = list(enumerate(draft.plaintiffs, 1))
    defendants = list(enumerate(draft.defendants, 1))
    many = {"plaintiffs": len(plaintiffs) > 1, "defendants": len(defendants) > 1}

    def who(role: str, index: int) -> str:
        names = {"plaintiffs": "התובע/ת", "defendants": "הנתבע/ת"}
        return f"{names[role]} {index}" if many[role] else names[role]

    groups = [
        (0, PLAINTIFF_SLOTS, "plaintiffs", plaintiffs),
        (
            1,
            INDIVIDUAL_DEFENDANT_SLOTS,
            "defendants",
            [d for d in defendants if d[1].kind == "individual"],
        ),
        (
            2,
            ORGANIZATION_SLOTS,
            "defendants",
            [d for d in defendants if d[1].kind == "organization"],
        ),
    ]
    for page, slots, role, parties in groups:
        for slot, (index, party) in zip(slots, parties, strict=False):
            form.party(page, slot, party, who(role, index))
            if role == "defendants" and many[role]:
                form.caption(page, slot["caption"], f"{who(role, index)} בכתב התביעה")
        if len(parties) > len(slots):
            _tick(form.canvas(page), MORE_PARTIES_BOX[page])
            for index, party in parties[len(slots) :]:
                form.continuation.append((who(role, index), _party_text(party)))
    for index, party in defendants:
        if party.kind is None:
            note = (
                "סוג הנתבע לא ידוע. יש להעביר את הפרטים לעמוד 2 (אדם פרטי, עוסק פטור או "
                "עוסק מורשה) או לעמוד 3 (חברה או גוף ציבורי)."
            )
            form.continuation.append((who("defendants", index), _party_text(party, note)))

    court = draft.court.strip()
    form.text(0, COURT_HEADER, court_short(court), "בית המשפט")
    amount_text = format_ils(amount) if amount is not None else "[להשלים: סכום התביעה]"
    form.text(3, AMOUNT, amount_text, "סכום התביעה")
    if draft.additional_demand:
        _mark(form.canvas(3), DEMAND[draft.additional_demand])
    form.items(REASON_SLOTS, reasons(draft), "נימוקי התביעה")
    if draft.claims_last_year is not None:
        form.text(4, CLAIMS_LAST_YEAR, str(draft.claims_last_year), "מספר תביעות בשנה האחרונה")
    form.items([(5, r) for r in DOCUMENT_SLOTS], list_items(draft.appendices), "רשימת מסמכים")
    form.items([(5, r) for r in WITNESS_SLOTS], list_items(draft.witnesses), "רשימת עדים")
    if draft.court_basis:
        _mark(form.canvas(6), COURT_BASIS[draft.court_basis])
    form.text(6, COURT_LOCALITY, draft.court_locality, "היישוב שעליו התבססה הבחירה")
    form.text(6, COURT, court, "בית המשפט שאליו בחרת להגיש את התביעה")
    for preference in draft.hearing_preferences:
        _tick(form.canvas(6), HEARING[preference])
    form.text(6, HEARING_REASON, draft.hearing_reason, "פירוט ההעדפה לאופן ניהול המשפט")


def court_short(court: str) -> str:
    """The court for the page 1 header, which already reads "בית המשפט לתביעות קטנות ב":
    the part after "בית המשפט לתביעות קטנות - " (official names have this form). Other
    text is kept as written."""
    parts = re.split(r"\s+-\s+", court, maxsplit=1)
    return parts[1].strip() if len(parts) == 2 and parts[1].strip() else court


def signature_text(draft: ClaimDraft) -> str | None:
    """The first plaintiff's textual signature, "first last, ת״ז number", or None when a
    detail is missing or a placeholder, or the text does not fit every signature place
    on one line. It is a typed name, not a digital signature."""
    plaintiff = draft.plaintiffs[0]
    parts = [plaintiff.first_name.strip(), plaintiff.last_name.strip(), plaintiff.id_number.strip()]
    labels = {"id_card": "ת״ז", "passport": "דרכון"}
    if not all(parts) or any("[" in part for part in parts) or plaintiff.id_type not in labels:
        return None
    text = f"{parts[0]} {parts[1]}, {labels[plaintiff.id_type]} {parts[2]}"
    for _, rect in SIGNATURES:
        fitted = _fit(text, rect)
        if fitted is None or len(fitted[1]) != 1:
            return None
    return text


# --- Flowing pages (notice and continuation) --------------------------------------

_MARGIN_X, _MARGIN_TOP, _MARGIN_BOTTOM = 60, 60, 70


def _flow(title: str, intro: str, sections: list[tuple[str, str]]) -> BytesIO:
    """Plain pages of headed text that continue onto as many pages as needed. Every
    line fits a page, so each page consumes at least one line."""
    buffer = BytesIO()
    c = Canvas(buffer, pagesize=A4)
    width = PAGE_W - 2 * _MARGIN_X
    right = PAGE_W - _MARGIN_X
    rows: list[tuple[str, float, float]] = [(line, 14, 6) for line in _wrap(title, width, 14)]
    rows += [(line, 10, 0) for line in _wrap(intro, width, 10)] if intro else []
    for heading, text in sections:
        heading_lines = _wrap(heading, width, 11)
        rows += [(line, 11, 0 if i else 10) for i, line in enumerate(heading_lines)]
        rows += [(line, 10, 0) for line in _wrap(text, width, 10)]
    y = _MARGIN_TOP
    for line, size, space_before in rows:
        y += space_before
        if y + size * LEADING > PAGE_H - _MARGIN_BOTTOM:
            c.showPage()
            y = _MARGIN_TOP
        _draw_lines(c, [line], right, y, size)
        y += size * LEADING
    c.showPage()
    c.save()
    buffer.seek(0)
    return buffer


def render_claim_pdf(
    draft: ClaimDraft,
    amount: Decimal | None,
    notice: list[tuple[str, list[str]]],
    signature: str | None = None,
) -> bytes:
    """The filled form. `notice` holds (heading, items) for the notice page; empty
    sections are skipped, and the page is omitted when there is nothing to report.
    `signature` (from `signature_text`, only with the user's approval) goes in the three
    signature places; dates are never filled."""
    form = _Form()
    _fill(form, draft, amount)
    if signature:
        for page, rect in SIGNATURES:
            _draw_fitted(form.canvas(page), _fit(signature, rect), rect)  # type: ignore[arg-type]

    writer = PdfWriter(clone_from=str(TEMPLATE))
    for page, (buffer, c) in zip(writer.pages, form.pages, strict=True):
        c.showPage()
        c.save()
        buffer.seek(0)
        page.merge_page(PdfReader(buffer).pages[0])

    if form.continuation:
        writer.append(PdfReader(_flow(CONTINUATION_TITLE, "", form.continuation)))

    sections = [
        (heading, "\n".join(f"• {item}" for item in items)) for heading, items in notice if items
    ]
    if sections:
        notice_pages = PdfReader(_flow(NOTICE_TITLE, NOTICE_TEXT, sections)).pages
        for i, page in enumerate(notice_pages):
            writer.insert_page(page, i)

    out = BytesIO()
    writer.write(out)
    return out.getvalue()
