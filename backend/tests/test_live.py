"""Opt-in live evaluation of the interview agent against the real model.

Run from backend/:  uv run --env-file .env pytest -m live -s

Each scenario replays scripted user turns through the real ``run_turn`` and
checks what Python can verify:
- the expected claim amount after each turn (purchase price and other values
  vs. the claim amount, approximate amounts, changes, ambiguous doubt, explicit
  withdrawal)
- the cap status and the acknowledgement of the exact amount
- readiness, and that the court lookup tool was called
- for end-to-end scenarios, the generated draft's structure (parties, defendant type,
  the chosen court, the claims count); the draft and the filled PDF are written out

Question relevance and number, repetition and Hebrew quality are judged by
reading the transcripts written to test-artifacts/live/. All data is synthetic.
"""

import json
import logging
from decimal import Decimal
from pathlib import Path

import pytest

from config import load_settings
from models.chat import ChatMessage, ChatRequest, ChatResponse
from models.documents import DraftRequest
from services.ai_service import AnthropicLLM, run_turn
from services.document_service import generate_draft, pdf_notice
from services.pdf_service import render_claim_pdf
from services.validation import check_cap, check_draft

pytestmark = pytest.mark.live

SCENARIOS = Path(__file__).parent / "scenarios"
ARTIFACTS = Path(__file__).parents[1] / "test-artifacts" / "live"


@pytest.fixture(scope="module")
def llm() -> AnthropicLLM:
    settings = load_settings()
    if not settings.anthropic_api_key:
        pytest.skip("ANTHROPIC_API_KEY is not set")
    return AnthropicLLM(api_key=settings.anthropic_api_key, model=settings.model)


def _transcript_entry(turn: int, user: str, response: ChatResponse) -> str:
    return (
        f"### Turn {turn}\n\n**User:** {user}\n\n**Agent:** {response.message}\n\n"
        f"`amount={response.claim_amount} note={response.amount_note} "
        f"cap={response.cap.status} ready={response.ready_to_draft} "
        f"questions={response.message.count('?')}`\n"
    )


@pytest.mark.parametrize("path", sorted(SCENARIOS.glob("*.json")), ids=lambda p: p.stem)
def test_scenario(path: Path, llm: AnthropicLLM, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="services.ai_service")
    scenario = json.loads(path.read_text(encoding="utf-8"))
    messages: list[ChatMessage] = []
    claim_amount: Decimal | None = None
    cap_ack_amount: Decimal | None = None
    transcript = [f"# {path.stem}\n\n{scenario['description']}\n"]
    failures: list[str] = []

    for number, turn in enumerate(scenario["turns"], start=1):
        messages.append(ChatMessage(role="user", content=turn["user"]))
        if turn.get("acknowledge_cap") and claim_amount is not None:
            cap_ack_amount = claim_amount
        request = ChatRequest(
            messages=messages, claim_amount=claim_amount, cap_ack_amount=cap_ack_amount
        )
        response = run_turn(llm, request)
        transcript.append(_transcript_entry(number, turn["user"], response))

        claim_amount = response.claim_amount
        if not response.cap.acknowledged:
            cap_ack_amount = None
        messages.append(ChatMessage(role="assistant", content=response.message))

        if "expect_amount" in turn:
            expected = turn["expect_amount"]
            actual = str(claim_amount) if claim_amount is not None else None
            if actual != expected:
                failures.append(f"turn {number}: amount {actual}, expected {expected}")
        if "expect_cap" in turn and response.cap.status != turn["expect_cap"]:
            failures.append(f"turn {number}: cap {response.cap.status}")
        if turn.get("acknowledge_cap") and not response.cap.acknowledged:
            failures.append(f"turn {number}: cap acknowledgement not kept")
        if "expect_ready" in turn and response.ready_to_draft != turn["expect_ready"]:
            failures.append(f"turn {number}: ready {response.ready_to_draft}")

    tool_calls = caplog.text.count("Tool call: name=lookup_small_claims_court")
    transcript.append(f"`court lookups={tool_calls}`\n")
    if scenario.get("expect_tool_call") and tool_calls == 0:
        failures.append("the court lookup tool was not called")

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    if "expect_draft" in scenario:
        failures += _draft(path.stem, llm, messages, claim_amount, cap_ack_amount,
                           scenario["expect_draft"], transcript)  # fmt: skip
    (ARTIFACTS / f"{path.stem}.md").write_text("\n".join(transcript), encoding="utf-8")
    assert not failures, "; ".join(failures)


def _draft(name, llm, messages, amount, cap_ack, expected, transcript) -> list[str]:
    """Generate the draft from the finished interview and write it and its PDF out."""
    request = DraftRequest(messages=messages, claim_amount=amount, cap_ack_amount=cap_ack)
    result = generate_draft(llm, request)
    draft = result.draft
    transcript.append(f"## Draft\n\n```json\n{draft.model_dump_json(indent=2)}\n```\n")
    transcript.append(
        f"`passed={result.passed} repaired={result.repaired} "
        f"missing={result.check.missing} review={len(result.review_issues)}`\n"
    )
    cap = check_cap(amount, cap_ack)
    user_messages = [m.content for m in messages if m.role == "user"]
    check = check_draft(draft, amount, cap, user_messages)
    notice = pdf_notice(
        check, result.review_issues, over_cap=check.over_cap, conversation_changed=False
    )
    (ARTIFACTS / f"{name}.pdf").write_bytes(render_claim_pdf(draft, amount, notice))

    failures = []
    if len(draft.plaintiffs) != expected["plaintiffs"]:
        failures.append(f"draft: {len(draft.plaintiffs)} plaintiffs")
    if [d.kind for d in draft.defendants] != expected["defendant_kinds"]:
        failures.append(f"draft: defendant kinds {[d.kind for d in draft.defendants]}")
    if expected["court_contains"] not in draft.court:
        failures.append(f"draft: court {draft.court!r}")
    if draft.claims_last_year != expected["claims_last_year"]:
        failures.append(f"draft: claims last year {draft.claims_last_year}")
    return failures
