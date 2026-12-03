"""Opt-in live evaluation of the interview agent against the real model.

Run from backend/:  uv run --env-file .env pytest -m live -s

Each scenario replays scripted user turns through the real ``run_turn`` and
checks what Python can verify:
- the expected claim amount after each turn (purchase price and other values
  vs. the claim amount, approximate amounts, changes, ambiguous doubt, explicit
  withdrawal)
- the cap status and the acknowledgement of the exact amount

Question relevance and number, repetition and Hebrew quality are judged by
reading the transcripts written to test-artifacts/live/. All data is synthetic.
"""

import json
from decimal import Decimal
from pathlib import Path

import pytest

from core.config import load_settings
from models.chat import ChatMessage, ChatRequest, ChatResponse
from services.ai_service import AnthropicLLM, run_turn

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
def test_scenario(path: Path, llm: AnthropicLLM) -> None:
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

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    (ARTIFACTS / f"{path.stem}.md").write_text("\n".join(transcript), encoding="utf-8")
    assert not failures, "; ".join(failures)
