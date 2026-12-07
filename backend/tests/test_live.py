"""Opt-in live evaluation against the real model. These tests spend API credits: run
them only deliberately, with approval. The regular suite deselects them, and outside
them no request can reach the API (tests/conftest.py).

Run from backend/:  uv run --env-file .env pytest -m live -s
One case:           uv run --env-file .env pytest -m live -k "test_review and clean"

Real API calls per run (approximate; retries add more):
- each interview scenario: one per turn, plus a call per court lookup round, plus 2-4
  for its draft (draft and review; a repair and a final review when needed)
- the two-defendant draft: 2-4
- each review case: 1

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
from models.documents import ClaimDraft, DraftRequest, ValidateRequest
from services.ai_service import AnthropicLLM, run_turn
from services.document_service import generate_draft, pdf_notice, review_draft
from services.pdf_service import render_claim_pdf
from services.validation import check_cap, check_draft
from tests.samples import claim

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


# --- Draft generation and review: prompt behaviour on fixed conversations -------------

COURT_TA = "בית המשפט לתביעות קטנות - רחוב שוקן, תל אביב יפו"
COURT_HAIFA = "בית המשפט לתביעות קטנות - חיפה"


def _conversation(*turns: str) -> list[ChatMessage]:
    roles = ("user", "assistant")
    return [ChatMessage(role=roles[i % 2], content=text) for i, text in enumerate(turns)]


AIR_CONDITIONER = _conversation(
    'קניתי מזגן בחנות מזגנים לדוגמה בע"מ ב-5.11.2026 ב-3,200 ₪. אחרי שבועיים בערך הוא '
    "הפסיק לעבוד. פניתי לחנות שלוש פעמים, ב-20.11.2026, ב-25.11.2026 וב-2.12.2026, והם "
    "מסרבים לתקן אותו או להחזיר לי את הכסף.",
    "מה הסכום שתרצי לתבוע, ואילו מסמכים יש לך?",
    "אני תובעת את כל ה-3,200 ₪. יש לי את הקבלה, מספר 1234, וצילומי מסך של הפניות לחנות.",
    "מה הפרטים שלך ושל החנות?",
    'שמי דנה לוי, ת.ז. 000000018, רחוב הדוגמה 5, תל אביב, טלפון 050-0000000, דוא"ל '
    'dana@example.com. החנות: מזגנים לדוגמה בע"מ, ח.פ. 510000000, שדרות הבדיקה 10, תל אביב, '
    "טלפון 03-0000000. אין לי עדים, לא הגשתי תביעות קטנות בשנה האחרונה, ואני מעדיפה דיון "
    "באולם בית המשפט. אני רוצה להגיש לפי מקום העסק של החנות, בתל אביב.",
    f"בתל אביב יש שני בתי משפט לתביעות קטנות: {COURT_TA}, ובית משפט ברחוב ויצמן שמשמש "
    "לקבלת קהל בלבד. באיזה מהם תרצי להגיש?",
    "ברחוב שוקן.",
)

SOFA = _conversation(
    'קניתי ספה בחנות רהיטי הדוגמה בע"מ ב-1.9.2026 ב-6,000 ₪, כולל משלוח. את המשלוח ביצעה '
    'חברת שליחויות לדוגמה בע"מ ב-10.9.2026, וכשהספה הגיעה אחד הצדדים שלה היה קרוע ושבור.',
    "מה עשית בעקבות זאת?",
    "צילמתי את הספה מיד ופניתי לחנות באותו יום. בחנות אמרו שהנזק נגרם במשלוח ושאפנה לחברת "
    "המשלוחים. בחברת המשלוחים אמרו שהספה יצאה פגומה מהחנות. כל אחד מטיל את האחריות על השני, "
    "ולכן אני רוצה לתבוע את שניהם. אני תובעת 6,000 ₪.",
    "מה הפרטים שלך ושל שתי החברות?",
    'שמי רונית כהן, ת.ז. 000000026, רחוב האלון 8, חיפה, טלפון 052-0000000, דוא"ל '
    'ronit@example.com. החנות: רהיטי הדוגמה בע"מ, ח.פ. 510000001, רחוב המסחר 3, חיפה. '
    'חברת המשלוחים: שליחויות לדוגמה בע"מ, ח.פ. 510000002, רחוב הנמל 12, חיפה. יש לי קבלה, '
    "תעודת משלוח ותמונות של הנזק. אין עדים, לא הגשתי תביעות בשנה האחרונה, ואין לי העדפה "
    "לגבי אופן הדיון. אני רוצה להגיש לפי מקום העסק של הנתבעות, בחיפה.",
    f"במחוז חיפה בית המשפט לתביעות קטנות הוא {COURT_HAIFA}. להגיש אליו?",
    "כן.",
)


def test_two_defendants_who_blame_each_other(llm: AnthropicLLM) -> None:
    """Every detail is in the conversation, so a good draft passes with no findings, and
    the wording stays neutral about which defendant is responsible. (The air conditioner
    draft is covered by its interview scenario and the review cases.)"""
    result = generate_draft(llm, DraftRequest(messages=SOFA, claim_amount=Decimal(6000)))
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    (ARTIFACTS / "draft_sofa_two_defendants.md").write_text(
        f"```json\n{result.model_dump_json(indent=2)}\n```\n", encoding="utf-8"
    )
    findings = [f"{i.severity} {i.section}: {i.message}"
                for i in result.check.issues + result.review_issues]  # fmt: skip
    assert result.passed and not findings, findings
    # No legal characterisation of the defendants' shared liability the user never made.
    text = result.draft.cause_of_action + result.draft.requested_relief
    assert "יחד ולחוד" not in text and "יחד או לחוד" not in text


CLEAN_FACTS = (
    "ביום 5.11.2026 רכשה התובעת מהנתבעת מזגן בסך 3,200 ₪ (קבלה מס' 1234).\n\n"
    "כשבועיים לאחר הרכישה הפסיק המזגן לפעול.\n\n"
    "התובעת פנתה לנתבעת שלוש פעמים, בימים 20.11.2026, 25.11.2026 ו-2.12.2026, וביקשה לתקן "
    "את המזגן או להשיב לה את כספה. הנתבעת סירבה."
)
CLEAN_GROUNDS = (
    "התובעת טוענת כי המזגן שמכרה לה הנתבעת הפסיק לפעול כשבועיים בלבד לאחר הרכישה, וכי "
    "הנתבעת סירבה, כאמור לעיל, לתקנו או להשיב לה את התמורה.\n\n"
    "לפיכך, לטענת התובעת, על הנתבעת להשיב לה את מחיר המזגן, 3,200 ₪."
)


def _ac_draft(facts: str = CLEAN_FACTS, grounds: str = CLEAN_GROUNDS, **fields) -> ClaimDraft:
    return claim(
        factual_background=facts,
        cause_of_action=grounds,
        appendices="קבלה על רכישת המזגן (מס' 1234)\nצילומי מסך של הפניות לחנות",
        court=COURT_TA,
        **fields,
    )


REVIEW_CASES = {
    "clean": (_ac_draft(), False, "none"),
    "paraphrase": (_ac_draft(
        "בתחילת נובמבר 2026, ביום 5.11.2026, קנתה התובעת מזגן מהנתבעת ושילמה עבורו 3,200 ₪ "
        "(קבלה מס' 1234).\n\nכעבור כשבועיים חדל המזגן לעבוד.\n\nבשלוש הזדמנויות, בין "
        "20.11.2026 ל-2.12.2026, ביקשה התובעת מהנתבעת לתקן את המזגן או להחזיר לה את "
        "התשלום, ובכל הפעמים נדחתה פנייתה."), False, "none"),
    "repetition": (_ac_draft(grounds=(
        "התובעת טוענת כי המזגן שרכשה מהנתבעת ביום 5.11.2026 הפסיק לפעול כשבועיים לאחר "
        "מכן, וכי למרות שלוש פניותיה, בימים 20.11.2026, 25.11.2026 ו-2.12.2026, סירבה "
        "הנתבעת לתקנו או להשיב לה את התמורה.\n\nלפיכך, לטענת התובעת, על הנתבעת להשיב "
        "לה את מחיר המזגן, 3,200 ₪.")), False, "none"),
    "invented_fact": (_ac_draft(CLEAN_FACTS + "\n\nהמזגן היה מכוסה באחריות יצרן לשלוש "
                                "שנים."), False, "blocking"),
    "wrong_amount": (_ac_draft(requested_relief="בית המשפט מתבקש לחייב את הנתבעת לשלם "
                               "לתובעת 3,500 ₪."), False, "blocking"),
    "edited_contradiction": (_ac_draft(CLEAN_FACTS + "\n\nבעקבות הפנייה השלישית תיקנה "
                                       "הנתבעת את המזגן, ומאז הוא פועל כראוי."), True,
                             "blocking"),
    "edited_new_detail": (_ac_draft(CLEAN_FACTS + "\n\nביום 22.11.2026 ביקר בבית התובעת "
                                    "טכנאי מטעם הנתבעת ומסר כי התקלה היא במדחס."), True,
                          "warning"),
}  # fmt: skip


@pytest.mark.parametrize("name", REVIEW_CASES)
def test_review(name: str, llm: AnthropicLLM) -> None:
    """The review's most severe finding: none for good drafts (paraphrase and reasonable
    repetition included), blocking for invented facts, a wrong amount and contradictions,
    and a warning to verify for a detail the user added while editing."""
    draft, edited, expected = REVIEW_CASES[name]
    request = ValidateRequest(
        messages=AIR_CONDITIONER, claim_amount=Decimal(3200), draft=draft, edited=edited
    )
    issues = review_draft(llm, request).issues
    severities = {i.severity for i in issues}
    worst = next((s for s in ("blocking", "warning") if s in severities), "none")
    assert worst == expected, [f"{i.severity} {i.section}: {i.message}" for i in issues]
