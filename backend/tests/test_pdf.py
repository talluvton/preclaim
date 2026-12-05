"""The filled official form (PDF export) and the right-to-left text helper."""

from decimal import Decimal
from io import BytesIO

import pytest
from pypdf import PdfReader

from core.validation import check_cap, check_draft
from services import pdf_service
from services.document_service import pdf_notice
from services.pdf_service import render_claim_pdf
from services.rtl import to_visual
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


def _render(draft, amount: Decimal | None = AMOUNT, **flags) -> PdfReader:
    cap = check_cap(amount, None)
    check = check_draft(draft, amount, cap, [STORY])
    options = {"review_current": True, "review_blocking": False, "conversation_changed": False}
    notice = pdf_notice(check, cap, **(options | flags))
    return PdfReader(BytesIO(render_claim_pdf(draft, amount, notice)))


def _text(reader: PdfReader, page: int) -> str:
    return reader.pages[page].extract_text()


def test_complete_draft_fills_the_nine_form_pages_only() -> None:
    reader = _render(claim())
    assert len(reader.pages) == pdf_service.FORM_PAGES
    assert "000000018" in _text(reader, 0)  # plaintiff ID, page 1
    assert "dana@example.com" in _text(reader, 0)
    assert "510000000" in _text(reader, 2)  # organization defendant, page 3
    assert "3,200" in _text(reader, 3)  # claim amount, page 4


def test_notice_page_comes_first_and_lists_warnings_too() -> None:
    reader = _render(claim(defendants=[organization(id_number="")]), review_current=False)
    assert len(reader.pages) == pdf_service.FORM_PAGES + 1
    notice = _text(reader, 0)
    assert pdf_service.NOTICE_TITLE in notice
    assert "ולהשלים." in notice  # the non-blocking missing-ID warning


def test_missing_amount_is_a_placeholder_never_invented() -> None:
    draft = claim(requested_relief="לשלם [להשלים: סכום התביעה].")
    reader = _render(draft, amount=None)
    assert "[להשלים: סכום התביעה]" in _text(reader, 4)  # page 4 after the notice page


def test_overflowing_list_moves_whole_to_continuation_pages() -> None:
    reader = _render(samples()["long"])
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


def test_pdf_reflects_the_edited_text() -> None:
    edited = claim(plaintiffs=[person(id_number="123456782")])
    assert "123456782" in _text(_render(edited), 0)


def test_signature_pages_are_left_untouched() -> None:
    """Signing dates and the declarations are left to the user."""
    blank = PdfReader(pdf_service.TEMPLATE)
    filled = _render(claim())
    assert _text(filled, 8) == blank.pages[8].extract_text()  # page 9: declaration
    added = set(_text(filled, 6).split()) - set(blank.pages[6].extract_text().split())
    assert not [word for word in added if any(char.isdigit() for char in word)]  # no date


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


def test_export_endpoint_rechecks_the_amount_on_the_server(client) -> None:
    payload = {
        "messages": [{"role": "user", "content": "המזגן התקלקל."}],
        "claim_amount": "3200",  # never stated by the user: not trusted
        "draft": claim().model_dump(),
        "review_current": True,
        "review_blocking": False,
        "conversation_changed": False,
    }
    response = client.post("/api/export/pdf", json=payload)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    reader = PdfReader(BytesIO(response.content))
    assert len(reader.pages) == pdf_service.FORM_PAGES + 1  # a notice page: no valid amount
    assert "[להשלים: סכום התביעה]" in _text(reader, 4)
