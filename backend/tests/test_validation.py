"""Deterministic claim-amount and cap rules. Synthetic data only."""

from decimal import Decimal

import pytest

from services import validation as v
from tests.conftest import reply

CURRENT = Decimal("3200")


# --- Parsing and literal checks ---------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("3200", Decimal("3200")), (" 3200.50 ", Decimal("3200.50")), ("0.5", Decimal("0.5"))],
)
def test_parse_amount_accepts_canonical_positive_amounts(raw: str, expected: Decimal) -> None:
    assert v.parse_amount(raw) == expected


@pytest.mark.parametrize(
    "raw", [None, "-3200", "0", "3,200", "3000-4000", "בערך 3000", "NaN", "3200.505"]
)
def test_parse_amount_rejects_everything_else(raw: str | None) -> None:
    assert v.parse_amount(raw) is None


def test_numbers_in_text_keeps_signs_and_decimals() -> None:
    text = 'שילמתי 13,000 ש"ח, החזר של -200, ועוד 250.5 ₪ ב-3,200 ופניתי 3 פעמים.'
    assert v.numbers_in_text(text) == {
        Decimal("13000"),
        Decimal("-200"),
        Decimal("250.5"),
        Decimal("3200"),  # the Hebrew prefix "ב-" is not a minus sign
        Decimal("3"),
    }


@pytest.mark.parametrize("text", ["−3200", "- 3200", "--3200"])
def test_negative_forms_do_not_support_a_positive_amount(text: str) -> None:
    assert not v.is_stated_in(Decimal("3200"), text)


def test_only_complete_numbers_match() -> None:
    assert v.is_stated_in(Decimal("3200"), "אני תובע 3,200 ₪")
    assert not v.is_stated_in(Decimal("3000"), "שילמתי 13,000 ₪")
    assert not v.is_stated_in(Decimal("3200"), "שלושת אלפים ומאתיים")


def test_supplied_amount_must_be_stated_by_the_user() -> None:
    assert v.validated_amount(CURRENT, ["שלום", "אני תובע 3,200 ₪"]) == CURRENT
    assert v.validated_amount(Decimal("9999"), ["אני תובע 3,200 ₪"]) is None
    assert v.validated_amount(None, ["שלום"]) is None


# --- Claim-amount changes in a turn -------------------------------------------


@pytest.mark.parametrize(
    ("current", "latest", "update", "amount", "expected"),
    [
        # No new amount: the current amount is kept.
        (CURRENT, "יש לי קבלה", "none", None, (CURRENT, None)),
        # An explicit amount in the latest message is adopted.
        (None, "אני תובע 3,200 ₪", "stated", "3200", (CURRENT, None)),
        # A change in the latest message replaces the current amount.
        (CURRENT, "בעצם אני תובע 4,000 ₪", "stated", "4000", (Decimal("4000"), None)),
        # "Yes" alone cannot establish an amount.
        (None, "כן", "stated", "3200", (None, "needs_clarification")),
        # An amount that is only in an older message is not accepted.
        (CURRENT, "יש לי קבלה", "stated", "5000", (CURRENT, "needs_clarification")),
        # A non-canonical value from the LLM is rejected; the current amount stays.
        (CURRENT, "אני תובע 5,000", "stated", "5,000", (CURRENT, "invalid")),
        # An explicit withdrawal clears the amount.
        (CURRENT, "אני מבטל את הסכום", "withdrawn", None, (None, "withdrawn")),
        # Nothing to withdraw.
        (None, "אני מבטל את הסכום", "withdrawn", None, (None, None)),
    ],
)
def test_resolve_claim_amount(current, latest, update, amount, expected) -> None:
    decision = v.resolve_claim_amount(current, reply(update=update, amount=amount), latest)
    assert decision == expected


# --- Monetary cap -------------------------------------------------------------


@pytest.mark.parametrize(
    ("amount", "status", "excess"),
    [("39900", "within", None), ("39900.01", "exceeds", "0.01"), ("50000", "exceeds", "10100")],
)
def test_cap_boundary(amount: str, status: str, excess: str | None) -> None:
    info = v.check_cap(Decimal(amount))
    assert info.status == status
    assert info.excess == (Decimal(excess) if excess else None)
    assert (info.notice_he is not None) == (status == "exceeds")


def test_unknown_amount_has_unknown_cap_status() -> None:
    assert v.check_cap(None).status == "unknown"


def test_hebrew_notice_mentions_amount_cap_date_and_excess() -> None:
    notice = v.check_cap(Decimal("45000")).notice_he
    assert notice is not None
    for text in ("45,000 ₪", "39,900 ₪", "1.1.2026", "5,100 ₪"):
        assert text in notice


def test_acknowledgement_is_bound_to_the_exact_amount() -> None:
    acknowledged = v.check_cap(Decimal("45000"), ack_amount=Decimal("45000"))
    assert acknowledged.acknowledged and acknowledged.notice_he is None

    changed = v.check_cap(Decimal("50000"), ack_amount=Decimal("45000"))
    assert not changed.acknowledged and changed.notice_he is not None
