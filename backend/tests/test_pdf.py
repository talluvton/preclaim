"""The filled official form (PDF export) and the right-to-left text helper."""

from decimal import Decimal
from io import BytesIO

import pytest
from pypdf import PdfReader

from models.documents import DraftIssue
from services import pdf_service
from services.document_service import pdf_notice
from services.pdf_service import court_short, render_claim_pdf, signature_text
from services.rtl import to_visual
from services.validation import check_cap, check_draft
from tests.samples import LONG_PARAGRAPH, claim, organization, person, samples

AMOUNT = Decimal(3200)
STORY = "קניתי מזגן בסכום 3,200 ₪ בחנות X. אני תובעת 3,200 ₪."
MESSAGES = [{"role": "user", "content": STORY}]


# --- Right-to-left text: python-bidi's levels with L2 reordering and L4 mirroring -----
# Strings are in visual order (drawn left to right).


@pytest.mark.parametrize(
    ("logical", "visual"),
    [
        ("שלום", "םולש"),
        ("ביום 5.11.2026", "5.11.2026 םויב"),  # dates and numbers keep their order
        ("שילמתי 3,200 ₪ ל-Example Ltd", "Example Ltd-ל ₪ 3,200 יתמליש"),  # mixed text
        ("דנה (Smith) לוי", "יול (Smith) הנד"),  # brackets around a left-to-right run
        ("קבלה (מס׳ 1234)", "(1234 ׳סמ) הלבק"),  # brackets mirrored in right-to-left text
        ("[להשלים: סכום התביעה]", "[העיבתה םוכס :םילשהל]"),  # placeholders
        ("test@example.com", "test@example.com"),
        ("050-0000000", "050-0000000"),
        ("", ""),
    ],
)
def test_visual_order(logical: str, visual: str) -> None:
    assert to_visual(logical) == visual


# --- The form ------------------------------------------------------------------------


def _render(
    draft, amount: Decimal | None = AMOUNT, review: list | None = None, signature=None
) -> PdfReader:
    """The filled form; `review` is the current AI review (None: no current review)."""
    check = check_draft(draft, amount, check_cap(amount, None), [STORY])
    notice = pdf_notice(check, review, over_cap=False, conversation_changed=False)
    return PdfReader(BytesIO(render_claim_pdf(draft, amount, notice, signature)))


def _text(reader: PdfReader, page: int) -> str:
    return reader.pages[page].extract_text()


def test_complete_draft_fills_the_nine_form_pages_only() -> None:
    reader = _render(claim(), review=[])
    assert len(reader.pages) == pdf_service.FORM_PAGES
    assert "000000018" in _text(reader, 0)  # plaintiff ID, page 1
    assert "dana@example.com" in _text(reader, 0)
    assert "510000000" in _text(reader, 2)  # organization defendant, page 3
    assert "3,200" in _text(reader, 3)  # claim amount, page 4


def test_notice_page_comes_first_and_lists_warnings_too() -> None:
    reader = _render(claim(defendants=[organization(id_number="")]))
    assert len(reader.pages) == pdf_service.FORM_PAGES + 1
    notice = _text(reader, 0)
    assert pdf_service.NOTICE_TITLE in notice
    assert "ולהשלים." in notice  # the non-blocking missing-ID warning


def test_missing_amount_is_a_placeholder_never_invented() -> None:
    draft = claim(requested_relief="לשלם [להשלים: סכום התביעה].")
    reader = _render(draft, amount=None, review=[])
    assert "[להשלים: סכום התביעה]" in _text(reader, 4)  # page 4 after the notice page


def test_overflowing_list_moves_whole_to_continuation_pages() -> None:
    reader = _render(samples()["long"], review=[])
    assert len(reader.pages) > pdf_service.FORM_PAGES
    continuation = "".join(
        _text(reader, i) for i in range(pdf_service.FORM_PAGES, len(reader.pages))
    )
    assert pdf_service.LIST_ON_CONTINUATION in _text(reader, 3)
    assert continuation.count("Example") == LONG_PARAGRAPH.count("Example")  # nothing cut
    assert continuation.count("מסמך מספר") == 8


def test_extra_parties_continue_and_none_is_omitted() -> None:
    reader = _render(samples()["parties"])
    pages = [_text(reader, i) for i in range(len(reader.pages))]
    form = pages[1 : 1 + pdf_service.FORM_PAGES]
    continuation = "".join(pages[1 + pdf_service.FORM_PAGES :])
    assert "P1234567" in form[0]  # second plaintiff on page 1
    assert "נועה" in continuation  # the third plaintiff
    assert "חברה שלישית" in continuation  # the third organization
    assert "סוג הנתבע לא ידוע" in continuation  # an unknown kind is never placed


def test_defendants_keep_their_claim_numbers_on_the_form_pages() -> None:
    # The draft lists a company first and a sole trader second; the form puts the sole
    # trader on page 2 and the company on page 3, each labelled with its claim number.
    company = organization()
    trader = person("אבי", "מזרחי", id_type="business_number", id_number="012345678")
    reader = _render(claim(defendants=[company, trader]))
    individuals, organizations = (_text(reader, p).replace(" ", "") for p in (2, 3))
    # (The extracted text has the caption's number after its words.)
    assert "מזרחי" in individuals and "בכתבהתביעה2הנתבע/ת" in individuals
    assert "מזגנים" in organizations and "בכתבהתביעה1הנתבע/ת" in organizations
    # A single defendant needs no number.
    assert "בכתב התביעה" not in _text(_render(claim(defendants=[trader])), 2)


def test_pdf_reflects_the_edited_text() -> None:
    edited = claim(plaintiffs=[person(id_number="123456782")])
    assert "123456782" in _text(_render(edited, review=[]), 0)


def _added_words(reader: PdfReader, page: int) -> set[str]:
    blank = PdfReader(pdf_service.TEMPLATE).pages[page].extract_text()
    return set(_text(reader, page).split()) - set(blank.split())


def test_signature_places_stay_blank_without_approval() -> None:
    """Signatures and signing dates are left to the user unless they approve a signature."""
    filled = _render(claim(), review=[])
    assert _text(filled, 8) == PdfReader(pdf_service.TEMPLATE).pages[8].extract_text()
    assert not [w for w in _added_words(filled, 6) if any(c.isdigit() for c in w)]  # no date


def test_approved_signature_fills_the_three_signature_places_only() -> None:
    draft = claim()
    signature = signature_text(draft)
    assert signature == "דנה לוי, ת״ז 000000018"
    filled = _render(draft, review=[], signature=signature)
    for page in (4, 6, 8):  # pages 5, 7 and 9
        assert "000000018" in _added_words(filled, page)
    # Page 7: the signature is the only addition with digits, so the date stays blank.
    assert [w for w in _added_words(filled, 6) if any(c.isdigit() for c in w)] == ["000000018"]


@pytest.mark.parametrize(
    "plaintiff",
    [
        person(id_number=""),
        person(id_number="[להשלים: מספר תעודת זהות]"),
        person(last_name=""),
        person(id_type=None),
        person("שם" * 30),  # too long for one line in every signature place
    ],
)
def test_no_signature_without_complete_details(plaintiff) -> None:
    assert signature_text(claim(plaintiffs=[plaintiff])) is None


def test_passport_signature_names_the_passport() -> None:
    draft = claim(plaintiffs=[person(id_type="passport", id_number="P1234567")])
    assert signature_text(draft) == "דנה לוי, דרכון P1234567"


def _ink(pdf: bytes, page: int, point: tuple[float, float]) -> int:
    """The darkest pixel within 2pt of a point (0 is black)."""
    pdfium = pytest.importorskip("pypdfium2")
    image = pdfium.PdfDocument(pdf)[page].render(scale=2).to_pil().convert("L")
    x, y = int(point[0] * 2), int(point[1] * 2)
    return min(image.getpixel((i, j)) for i in range(x - 4, x + 5) for j in range(y - 4, y + 5))


def test_selected_options_are_marked_at_their_positions() -> None:
    draft = claim(additional_demand="repair", hearing_preferences=["video"])
    pdf = render_claim_pdf(draft, AMOUNT, [])
    template = pdf_service.TEMPLATE.read_bytes()
    marks = [
        (0, pdf_service.PLAINTIFF_SLOTS[0]["id_type"]["id_card"]),
        (2, pdf_service.ORGANIZATION_SLOTS[0]["id_type"]["company"]),
        (3, pdf_service.DEMAND["repair"]),
        (6, pdf_service.COURT_BASIS["defendant_business"]),
    ]
    for page, point in marks:
        assert _ink(pdf, page, point) < 100 < _ink(template, page, point)
    tick = pdf_service.HEARING["video"]
    assert _ink(pdf, 6, tick) < 100 < _ink(template, 6, tick)


def _export(client, **fields) -> PdfReader:
    payload = {
        "messages": MESSAGES,
        "claim_amount": "3200",
        "draft_amount": "3200",
        "draft": claim().model_dump(),
        "review_issues": [],
        "conversation_changed": False,
    } | fields
    response = client.post("/api/export/pdf", json=payload)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    return PdfReader(BytesIO(response.content))


def test_export_endpoint_rechecks_the_amount_on_the_server(client) -> None:
    messages = [{"role": "user", "content": "המזגן התקלקל."}]  # 3,200 never stated
    reader = _export(client, messages=messages)
    assert len(reader.pages) == pdf_service.FORM_PAGES + 1  # a notice page: no valid amount
    assert "[להשלים: סכום התביעה]" in _text(reader, 4)


def test_export_prints_the_draft_amount_and_reports_a_changed_amount(client) -> None:
    """The document keeps the amount it was created with; the change is reported."""
    messages = MESSAGES + [
        {"role": "assistant", "content": "האם הסכום השתנה?"},
        {"role": "user", "content": "כן, אני תובעת 4,500 ₪."},
    ]
    reader = _export(client, messages=messages, claim_amount="4500", conversation_changed=True)
    notice = _text(reader, 0)
    assert "3,200" in _text(reader, 4) and "4,500" not in _text(reader, 4)
    assert "שונה מהסכום שבטיוטה" in notice
    assert "אינה משקפת" in notice  # the outdated-draft line
    assert "הסעד המבוקש אינו כולל את סכום התביעה" in notice  # checked against the conversation


def test_export_lists_the_current_ai_findings(client) -> None:
    finding = {"section": "general", "severity": "blocking", "message": "העובדה נוספה בעריכה"}
    notice = _text(_export(client, review_issues=[finding]), 0)
    assert "העובדה נוספה בעריכה" in notice
    assert "נושאים שלא נפתרו" in notice


def test_notice_merges_findings_once_and_never_lists_stale_ones() -> None:
    draft = claim(defendants=[organization(id_number="")])  # a deterministic warning
    check = check_draft(draft, AMOUNT, check_cap(AMOUNT), [STORY])
    duplicate = check.issues[0]
    blocking = DraftIssue(section="parties", severity="blocking", message="הכתובת אינה תואמת.")
    notice = dict(
        pdf_notice(check, [blocking, duplicate], over_cap=False, conversation_changed=False)
    )
    assert notice["נושאים שיש לתקן"] == ["פרטי הצדדים: הכתובת אינה תואמת."]
    assert len(notice["הערות לבדיקה"]) == 1  # the identical finding appears once

    notice = dict(pdf_notice(check, None, over_cap=False, conversation_changed=False))
    assert any("לא הורצו במלואן" in line for line in notice["מצב הטיוטה"])
    assert notice["נושאים שיש לתקן"] == []


def test_export_signs_only_on_request_and_only_with_complete_details(client) -> None:
    signed = _export(client, sign=True)
    assert "000000018" in _added_words(signed, 8)

    unsigned = claim(plaintiffs=[person(id_number="[להשלים: מספר תעודת זהות]")])
    reader = _export(client, sign=True, draft=unsigned.model_dump())
    assert "החתימה הטקסטואלית לא נוספה" in _text(reader, 0)
    assert _text(reader, 9) == PdfReader(pdf_service.TEMPLATE).pages[8].extract_text()


@pytest.mark.parametrize(
    ("court", "header"),
    [
        ("בית המשפט לתביעות קטנות - פתח תקווה", "פתח תקווה"),
        ("בית המשפט לתביעות קטנות  - עכו", "עכו"),
        ("ת המשפט לתביעות קטנות - נוף הגליל-נצרת", "נוף הגליל-נצרת"),
        ("בית משפט בעיר אחרת", "בית משפט בעיר אחרת"),
    ],
)
def test_court_header_avoids_repeating_the_form_heading(court: str, header: str) -> None:
    assert court_short(court) == header


def test_page_7_keeps_the_full_court_name() -> None:
    reader = _render(claim(), review=[])
    assert "רחוב שוקן" in _text(reader, 0)
    assert _text(reader, 0).count("לתביעות קטנות") == (
        PdfReader(pdf_service.TEMPLATE).pages[0].extract_text().count("לתביעות קטנות")
    )
    assert "לתביעות קטנות - רחוב שוקן" in _text(reader, 6)
