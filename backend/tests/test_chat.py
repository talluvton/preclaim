"""The HTTP API end to end with a mocked LLM (no network). Synthetic data only."""

import logging

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from config import Settings, load_settings
from main import create_app
from models.chat import MAX_REPLY_CHARS, InterviewReply
from services.ai_service import CLARIFY_AMOUNT_HE, LLMError
from tests.conftest import FakeLLM, ToolCall, reply

AC_MESSAGE = (
    "קניתי מזגן בסכום 3,200 ₪ בחנות X, המזגן התקלקל אחרי שבועיים, "
    "פניתי לחנות 3 פעמים והם מסרבים להחזיר כסף או לתקן. אני רוצה לתבוע אותם."
)


def user(text: str) -> dict:
    return {"role": "user", "content": text}


def assistant(text: str) -> dict:
    return {"role": "assistant", "content": text}


def test_full_history_reaches_the_llm_and_no_amount_is_invented(
    client: TestClient, fake_llm: FakeLLM
) -> None:
    fake_llm.outputs.append(reply("מה כתובת החנות?"))
    messages = [user(AC_MESSAGE), assistant("מתי קנית את המזגן?"), user("בתחילת מרץ")]
    response = client.post("/api/chat", json={"messages": messages})

    assert response.status_code == 200
    body = response.json()
    assert body["message"] == "מה כתובת החנות?"
    assert body["claim_amount"] is None  # 3,200 is the purchase price; not adopted
    assert body["ready_to_draft"] is False
    assert body["cap"]["status"] == "unknown"

    call = fake_llm.calls[0]
    assert [(m.role, m.content) for m in call["messages"]] == [
        (m["role"], m["content"]) for m in messages
    ]
    assert "Validated claim amount: none yet." in call["system"]


def test_interview_turn_can_look_up_the_court(client: TestClient, fake_llm: FakeLLM) -> None:
    fake_llm.outputs += [ToolCall("lookup_small_claims_court", {"locality": "חיפה"}),
                         reply("באיזה בית משפט לבחור?")]  # fmt: skip
    messages = [user(AC_MESSAGE), assistant("באיזה יישוב נמצאת החנות?"), user("בחיפה")]
    response = client.post("/api/chat", json={"messages": messages})
    assert response.status_code == 200
    call = fake_llm.calls[0]
    assert call["tools"] == ["lookup_small_claims_court"]
    [result] = call["tool_results"]
    assert result["status"] == "found" and result["districts"][0]["district"] == "חיפה"


def test_explicit_claim_amount_is_validated_and_returned(
    client: TestClient, fake_llm: FakeLLM
) -> None:
    fake_llm.outputs.append(reply(update="stated", amount="3200"))
    messages = [user(AC_MESSAGE), assistant("כמה את/ה תובע/ת?"), user("אני תובע 3,200 ₪")]
    body = client.post("/api/chat", json={"messages": messages}).json()
    assert body["claim_amount"] == "3200" and body["amount_note"] is None
    assert body["cap"]["status"] == "within"


def test_amount_written_in_words_asks_the_user_to_restate_it(
    client: TestClient, fake_llm: FakeLLM
) -> None:
    fake_llm.outputs.append(reply(update="stated", amount="3200"))
    body = client.post("/api/chat", json={"messages": [user("שלושת אלפים ומאתיים")]}).json()
    assert body["claim_amount"] is None and body["amount_note"] == "needs_clarification"
    assert body["message"].endswith(CLARIFY_AMOUNT_HE)


def test_longest_reply_with_the_clarification_note_fits_the_next_request(
    client: TestClient, fake_llm: FakeLLM
) -> None:
    longest = "א" * MAX_REPLY_CHARS
    fake_llm.outputs += [reply(longest, update="stated", amount="3200"), reply()]
    first = [user("שלושת אלפים ומאתיים")]
    body = client.post("/api/chat", json={"messages": first}).json()
    assert body["message"] == f"{longest}\n\n{CLARIFY_AMOUNT_HE}"
    # The reply, note included, is accepted back as conversation history.
    history = [*first, {"role": "assistant", "content": body["message"]}, user("3,200 ₪")]
    assert client.post("/api/chat", json={"messages": history}).status_code == 200
    # A longer reply is invalid output (retried once, then an error), never truncated.
    with pytest.raises(ValidationError):
        InterviewReply.model_validate(reply().model_dump() | {"message": longest + "א"})


def test_previous_amount_is_kept_and_explicit_withdrawal_clears_it(
    client: TestClient, fake_llm: FakeLLM
) -> None:
    fake_llm.outputs.append(reply("תודה. מה כתובת החנות?"))
    messages = [user("אני תובע 3,200 ₪"), assistant("יש לך קבלה?"), user("כן, יש לי קבלה")]
    body = client.post("/api/chat", json={"messages": messages, "claim_amount": "3200"}).json()
    assert body["claim_amount"] == "3200" and body["amount_note"] is None
    assert "3,200 ₪" in fake_llm.calls[0]["system"]

    fake_llm.outputs.append(reply("בסדר. איזה סכום תרצה לתבוע?", update="withdrawn"))
    messages += [assistant("..."), user("אני מבטל את הסכום שאמרתי")]
    body = client.post("/api/chat", json={"messages": messages, "claim_amount": "3200"}).json()
    assert body["claim_amount"] is None and body["amount_note"] == "withdrawn"


def test_over_cap_notice_acknowledgement_and_reset(client: TestClient, fake_llm: FakeLLM) -> None:
    fake_llm.outputs.append(reply(update="stated", amount="45000"))
    first = client.post("/api/chat", json={"messages": [user("אני תובע 45,000 ₪")]}).json()
    assert first["cap"]["status"] == "exceeds" and first["cap"]["excess"] == "5100"
    assert first["cap"]["notice_he"]
    assert first["claim_amount"] == "45000"  # never changed by the system

    # The user chose to continue: the acknowledgement is bound to 45,000.
    fake_llm.outputs.append(reply())
    messages = [user("אני תובע 45,000 ₪"), assistant("..."), user("אני רוצה להמשיך")]
    payload = {"messages": messages, "claim_amount": "45000", "cap_ack_amount": "45000"}
    second = client.post("/api/chat", json=payload).json()
    assert second["cap"]["acknowledged"] is True and second["cap"]["notice_he"] is None

    # A new amount resets the acknowledgement, even though the client still sends the old one.
    fake_llm.outputs.append(reply(update="stated", amount="50000"))
    messages += [assistant("..."), user("בעצם 50,000 ₪")]
    third = client.post("/api/chat", json={**payload, "messages": messages}).json()
    assert third["claim_amount"] == "50000"
    assert third["cap"]["acknowledged"] is False and third["cap"]["notice_he"]


def test_ready_requires_a_validated_amount(client: TestClient, fake_llm: FakeLLM) -> None:
    fake_llm.outputs.append(reply(ready=True))
    body = client.post("/api/chat", json={"messages": [user(AC_MESSAGE)]}).json()
    assert body["ready_to_draft"] is False

    fake_llm.outputs.append(reply(ready=True))
    messages = [user(AC_MESSAGE), assistant("..."), user("אני תובע 3,200 ₪")]
    body = client.post("/api/chat", json={"messages": messages, "claim_amount": "3200"}).json()
    assert body["ready_to_draft"] is True


@pytest.mark.parametrize(
    ("latest", "update", "amount", "note"),
    [
        ("כן", "stated", "4000", "needs_clarification"),  # amount not in the message
        ("כן, 3,200 ₪", "stated", "3,200", "invalid"),  # non-canonical value
        ("החזר של −3200 ₪", "stated", "3200", "needs_clarification"),  # negative number
        ("אני מבטל את הסכום", "withdrawn", None, "withdrawn"),
    ],
)
def test_not_ready_while_the_amount_is_unresolved(
    client: TestClient, fake_llm: FakeLLM, latest: str, update: str, amount, note: str
) -> None:
    fake_llm.outputs.append(reply(ready=True, update=update, amount=amount))
    messages = [user("אני תובע 3,200 ₪"), assistant("..."), user(latest)]
    body = client.post("/api/chat", json={"messages": messages, "claim_amount": "3200"}).json()
    assert body["amount_note"] == note and body["ready_to_draft"] is False


def test_forged_previous_amount_is_not_trusted(client: TestClient, fake_llm: FakeLLM) -> None:
    fake_llm.outputs.append(reply(ready=True))
    payload = {"messages": [user(AC_MESSAGE)], "claim_amount": "9999"}  # never stated
    body = client.post("/api/chat", json=payload).json()
    assert body["claim_amount"] is None and body["amount_note"] == "needs_clarification"
    assert body["ready_to_draft"] is False
    assert "none yet" in fake_llm.calls[0]["system"]


# --- Errors -------------------------------------------------------------------


def test_llm_errors_become_hebrew_error_responses(client: TestClient, fake_llm: FakeLLM) -> None:
    fake_llm.outputs.append(LLMError("llm_unavailable"))
    response = client.post("/api/chat", json={"messages": [user("שלום")]})
    assert response.status_code == 503
    assert response.json()["code"] == "llm_unavailable"
    assert "לנסות שוב" in response.json()["message_he"]


def test_missing_api_key_returns_not_configured() -> None:
    client = TestClient(create_app(load_settings({})))
    response = client.post("/api/chat", json={"messages": [user("שלום")]})
    assert response.status_code == 503
    assert response.json()["code"] == "llm_not_configured"


def test_invalid_requests_are_rejected(client: TestClient) -> None:
    for payload in (
        {"messages": []},
        {"messages": [user("שלום"), assistant("מה קרה?")]},  # must end with the user
        {"messages": [assistant("שלום"), user("שלום")]},  # must start with the user
        {"messages": [user("   ")]},
        {"messages": [user("x" * 4001)]},
        {"messages": [user("שלום")], "claim_amount": "-5"},
        {"messages": [user("שלום")], "cap_ack_amount": "NaN"},
        {"messages": [user("שלום")], "unexpected": True},
    ):
        assert client.post("/api/chat", json=payload).status_code == 422


def test_logs_never_contain_conversation_text(
    client: TestClient, fake_llm: FakeLLM, caplog
) -> None:
    fake_llm.outputs.append(reply(update="stated", amount="3200"))
    with caplog.at_level(logging.DEBUG):
        client.post(
            "/api/chat", json={"messages": [user("ישראל ישראלי ת.ז. 000000018. אני תובע 3,200 ₪")]}
        )
    assert "ישראל" not in caplog.text and "000000018" not in caplog.text
    assert "3200" not in caplog.text and "3,200" not in caplog.text


def test_health_reports_llm_configuration_without_leaking_the_key() -> None:
    assert TestClient(create_app(Settings())).get("/api/health").json() == {
        "status": "ok",
        "llm_configured": False,
    }
    response = TestClient(create_app(Settings(anthropic_api_key="sk-test-secret"))).get(
        "/api/health"
    )
    assert response.json() == {"status": "ok", "llm_configured": True}
    assert "sk-test-secret" not in response.text
