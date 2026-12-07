"""Draft generation, quality control and the deterministic draft checks (mocked LLM)."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from models.documents import DOCUMENT_TITLE, ClaimDraft, DraftIssue, DraftReview
from services.validation import check_cap, check_draft
from tests.conftest import FakeLLM
from tests.samples import claim, organization, person

STORY = "קניתי מזגן בסכום 3,200 ₪ בחנות X, המזגן התקלקל אחרי שבועיים. אני תובעת 3,200 ₪."
MESSAGES = [{"role": "user", "content": STORY}, {"role": "assistant", "content": "מה עוד?"}]
AMOUNT = Decimal(3200)


def _check(draft: ClaimDraft, amount: Decimal | None = AMOUNT):
    return check_draft(draft, amount, check_cap(amount, None), [STORY])


def _messages(check) -> str:
    return " | ".join(issue.message for issue in check.issues)


# --- The draft model ---------------------------------------------------------------


def test_title_is_fixed_whatever_is_sent() -> None:
    assert claim(title="כותרת אחרת").title == DOCUMENT_TITLE


@pytest.mark.parametrize(
    "build",
    [
        lambda: claim(plaintiffs=[organization()]),  # plaintiffs on the form are individuals
        lambda: claim(plaintiffs=[person(id_type="business_number")]),
        lambda: organization(id_type="id_card"),  # the id type must match the kind
        lambda: claim(defendants=[]),
    ],
)
def test_invalid_party_structures_are_rejected(build) -> None:
    with pytest.raises(ValidationError):
        build()


# --- Deterministic checks ----------------------------------------------------------


def test_complete_draft_has_no_missing_details_or_blocking_issues() -> None:
    check = _check(claim())
    assert check.complete and check.missing == []
    assert not [i for i in check.issues if i.severity == "blocking"]


def test_two_plaintiffs_and_both_kinds_of_defendants() -> None:
    draft = claim(
        plaintiffs=[person(), person("יוסי", "כהן", id_type="passport", id_number="P1")],
        defendants=[
            organization(),
            organization("עמותה", id_type="association"),
            person("אבי", "מזרחי", id_type="business_number"),
            person("רון", "שמש"),
        ],
    )
    assert _check(draft).complete


def test_empty_optional_fields_are_not_errors() -> None:
    draft = claim(
        appendices="", witnesses="", additional_demand=None, hearing_preferences=[],
        hearing_reason="", defendants=[organization(phone="", email="")],
    )  # fmt: skip
    check = _check(draft)
    assert check.complete and check.issues == []


def test_missing_defendant_id_is_a_warning_and_missing_plaintiff_id_is_missing() -> None:
    check = _check(claim(defendants=[organization(id_number="")]))
    assert check.complete
    assert [i.severity for i in check.issues] == ["warning"]

    check = _check(claim(plaintiffs=[person(id_number="", phone="")]))
    assert not check.complete
    assert any("מספר זיהוי" in m for m in check.missing)
    assert any("טלפון" in m for m in check.missing)


@pytest.mark.parametrize(
    ("defendant", "expected"),
    [
        (organization(id_number=""), "ח״פ"),
        (organization("עמותה", id_type="association", id_number=""), "מספר העמותה"),
        (person("אבי", "מזרחי", id_type="business_number", id_number=""), "מספר העוסק"),
        (person("רון", "שמש", id_number=""), "תעודת הזהות"),
        (person("טל", "אלון", kind=None, id_type=None, id_number=""), "מספר הזיהוי"),
    ],
)
def test_missing_defendant_id_warning_fits_the_defendant_type(defendant, expected) -> None:
    [issue] = [i for i in _check(claim(defendants=[defendant])).issues if "להשלים" in i.message]
    assert issue.severity == "warning" and expected in issue.message
    # The registry is suggested only for a company or an association.
    assert ("תאגידים" in issue.message) == (defendant.kind == "organization")


def test_missing_plaintiff_email_is_a_warning() -> None:
    check = _check(claim(plaintiffs=[person(email="")]))
    assert check.complete and "דוא״ל" in _messages(check)


def test_unknown_defendant_kind_is_missing_not_guessed() -> None:
    check = _check(claim(defendants=[person(kind=None, id_type=None)]))
    assert not check.complete and any("סוג" in m for m in check.missing)


def test_deferred_court_and_unknown_claims_count_are_missing() -> None:
    check = _check(claim(court_basis=None, court_locality="", court="", claims_last_year=None))
    assert not check.complete and len(check.missing) == 4


def test_court_selection_is_checked_against_the_official_data() -> None:
    unofficial = _check(claim(court="בית המשפט לתביעות קטנות - עיר בדויה"))
    assert "לא נמצא ברשימת בתי המשפט" in _messages(unofficial)

    mismatch = _check(claim(court_locality="באר שבע"))  # a Tel Aviv court
    assert "משויך למחוז דרום" in _messages(mismatch)

    unknown = _check(claim(court_locality="עיר בדויה"))
    assert "לא נמצא ברשימת היישובים" in _messages(unknown)

    reception = _check(
        claim(court="בית המשפט לתביעות קטנות - רחוב ויצמן, תל אביב יפו (ללא דיונים. רק קבלת קהל)")
    )
    assert "קבלת קהל בלבד" in _messages(reception)
    for check in (unofficial, mismatch, unknown, reception):
        assert check.complete and all(i.severity == "warning" for i in check.issues)


def test_relief_must_contain_the_claim_amount_or_a_placeholder() -> None:
    check = _check(claim(requested_relief="בית המשפט מתבקש לחייב את הנתבעת לשלם 3,000 ₪."))
    assert any(i.severity == "blocking" and i.section == "requested_relief" for i in check.issues)
    assert "3,000 ₪" in _messages(check)  # a sum the user never stated

    partial = claim(requested_relief="לשלם [להשלים: סכום התביעה].")
    check = _check(partial, amount=None)
    assert not check.complete and "סכום התביעה" in check.missing


DEPOSIT = "שילמתי מקדמה של 4,500 ₪. אני תובע 4,500 ₪, ובסך הכול עלתה ההזמנה 45,000 ₪."
PARTIAL = "שילמתי 9,000 ₪ על הספה. אני תובע החזר חלקי של 4,500 ₪."


@pytest.mark.parametrize(
    ("story", "relief"),
    [
        # A contradiction: the claim amount appears, but a larger total is requested.
        (DEPOSIT, "התובע שילם מקדמה של 4,500 ₪ ומבקש לחייב את הנתבעת לשלם לו 45,000 ₪."),
        # Legitimate: the price paid, and a partial refund that is the claim amount.
        (PARTIAL, "התובע שילם 9,000 ₪ ומבקש לחייב את הנתבעת להחזיר לו 4,500 ₪."),
    ],
)
def test_relief_sum_above_the_claim_amount_is_a_warning_not_blocking(story, relief) -> None:
    """Whether the larger sum is the requested total is for the AI review to judge."""
    amount = Decimal(4500)
    check = check_draft(claim(requested_relief=relief), amount, check_cap(amount), [story])
    relief_issues = [i for i in check.issues if i.section == "requested_relief"]
    assert [i.severity for i in relief_issues] == ["warning"]
    assert "הגבוה מסכום התביעה" in relief_issues[0].message


def test_blank_narrative_section_is_blocking() -> None:
    check = _check(claim(cause_of_action="  "))
    assert any(i.severity == "blocking" and i.section == "cause_of_action" for i in check.issues)


# --- Generation and review through the API -------------------------------------------


def _review(*issues: DraftIssue) -> DraftReview:
    return DraftReview(issues=list(issues))


BLOCKING = DraftIssue(section="factual_background", severity="blocking", message="פרט שלא נאמר.")


def test_draft_requires_an_amount_unless_incomplete(client) -> None:
    response = client.post("/api/draft", json={"messages": MESSAGES})
    assert response.status_code == 409
    assert response.json()["code"] == "draft_amount_required"


def test_draft_is_checked_reviewed_and_repaired_at_most_once(client, fake_llm: FakeLLM) -> None:
    fake_llm.outputs = [claim(), _review(BLOCKING), claim(), _review(BLOCKING)]
    response = client.post("/api/draft", json={"messages": MESSAGES, "claim_amount": "3200"})
    body = response.json()
    assert response.status_code == 200
    assert body["repaired"] and not body["passed"]
    assert len(fake_llm.calls) == 4  # draft, review, repair, final review: never more
    assert all(call["tools"] == [] for call in fake_llm.calls)


def test_repair_gets_the_review_findings_but_not_unfixable_check_warnings(
    client, fake_llm: FakeLLM
) -> None:
    warning = DraftIssue(section="general", severity="warning", message="ניסוח שאפשר לשפר.")
    no_email = claim(plaintiffs=[person(email="")])  # a deterministic warning, unfixable
    fake_llm.outputs = [no_email, _review(BLOCKING, warning), no_email, _review(warning)]
    body = client.post("/api/draft", json={"messages": MESSAGES, "claim_amount": "3200"}).json()
    repair_input = fake_llm.calls[2]["messages"][0].content
    assert BLOCKING.message in repair_input and warning.message in repair_input
    assert "דוא״ל" not in repair_input
    # The warnings are still in the final result for the user.
    assert body["repaired"] and body["passed"]
    assert [i["message"] for i in body["review_issues"]] == [warning.message]
    assert any("דוא״ל" in i["message"] for i in body["check"]["issues"])


def test_clean_draft_passes_without_repair(client, fake_llm: FakeLLM) -> None:
    fake_llm.outputs = [claim(), _review()]
    body = client.post("/api/draft", json={"messages": MESSAGES, "claim_amount": "3200"}).json()
    assert body["passed"] and not body["repaired"] and body["check"]["complete"]


def test_review_uses_the_edited_mode_only_for_edited_drafts(client, fake_llm: FakeLLM) -> None:
    payload = {"messages": MESSAGES, "claim_amount": "3200", "draft": claim().model_dump()}
    fake_llm.outputs = [_review(), _review()]
    client.post("/api/review", json=payload | {"edited": True})
    client.post("/api/review", json=payload)
    assert "Mode: edited" in fake_llm.calls[0]["system"]
    assert "Mode: generated" in fake_llm.calls[1]["system"]
    assert len(fake_llm.calls) == 2  # one review call each: the user's text is never repaired
