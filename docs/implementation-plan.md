# PreClaim — Implementation Plan (rev. 2)

> Once approved, this plan is saved to `docs/implementation-plan.md`. Each milestone is then built separately with the feature-dev workflow.

## Context

The repository is empty apart from `CLAUDE.md` and `requirements.md`. PreClaim interviews non-lawyers in Hebrew and produces a draft statement of claim for an Israeli small claims court. The user can edit the draft and export it as `.md` or `.pdf`.

The aim is to demonstrate agent design: finding missing information, asking focused questions, prompt engineering, output QA, and edge-case handling. It is not meant to be a full legal assistant, and the document has **only the six sections** listed in `requirements.md`.

Stack: Python, FastAPI, Pydantic, uv, and the Anthropic SDK in `backend/`; Next.js, TypeScript, and Tailwind in `frontend/`. No auth, database, RAG, or Jira. Must run locally on Windows.

Decisions already confirmed:
- The draft is edited per section.
- The monetary cap is checked deterministically.
- Claim data is held in React state only.
- The default model is Sonnet.
- The review is two-layered: deterministic checks plus an LLM review.

**Monetary cap:** ₪39,900, effective 2026-01-01.
- Source 1: the Ministry of Justice notice on small-claims jurisdiction (`gov.il/BlobFolder/generalpage/fees_3/he/8869-11-19_fees_scf1126.pdf`).
- Source 2: the gov.il service page `gov.il/he/service/filing_a_small_claim` ("עד 39,900 ₪ (נכון ל-1.1.2026)").
- The service page returned 403 when fetched directly. **Re-verify both in a browser during M1** before fixing the constant.

---

## 1. Architecture

```
Next.js (React state only)  ──JSON──►  FastAPI (stateless)
                                        ├─ agent/       extract → ground → merge → assess → respond
                                        ├─ drafting/    generate → validate (rules + LLM review) → ≤1 repair → revalidate
                                        ├─ validation/  deterministic checks (cap, grounding, draft rules)
                                        └─ export/      Markdown, PDF (fpdf2 + HarfBuzz RTL shaping)
                                              └─► Anthropic Messages API (stable messages.parse + Pydantic)
```

**Why it is built this way:**
- **The backend is stateless; the frontend keeps the session in React state.** Each request carries `CaseState` and the message history. Nothing is persisted anywhere: no database, no `localStorage`, no server sessions. Sensitive claim data therefore exists only in the open tab. "תביעה חדשה" (new claim) clears the state after a confirmation, and a `beforeunload` prompt warns before the user loses work.
- **The LLM handles language; Python handles decisions.**
  - The LLM extracts facts, writes the questions, writes the draft, and does the qualitative review.
  - Python grounds the extracted values, merges them, decides what is missing, checks the cap, and runs the rule checks. All of these are deterministic and unit-tested.
- **The LLM sits behind a small `LLMClient` Protocol.** Tests use a `FakeLLM` that returns canned Pydantic objects, so the whole pipeline is tested without network calls.
- **PDF export uses fpdf2 with `set_text_shaping(use_shaping_engine=True, direction="rtl")` and a bundled Noto Sans Hebrew font.** I verified this API with Context7. It installs with pip on Windows. WeasyPrint needs GTK and headless Chromium is heavy, so both are out.
- **Configuration is a small `Settings` dataclass that reads `os.environ`.** The `.env` file is loaded with `uv run --env-file .env`, so no extra configuration library is needed.

## 2. Model and SDK usage

- **Model:** `PRECLAIM_MODEL` sets the model, default `claude-sonnet-5-5`, the current Sonnet.
- **Stable SDK features only:** `client.messages.parse(..., output_format=PydanticModel)`, typed exceptions, and the SDK's built-in retries (`max_retries=2`, explicit timeout). **No beta APIs and no beta headers.**
- **Thinking and effort:**
  - Thinking stays at the model default (adaptive). The `thinking` parameter is not sent.
  - Effort is set explicitly per call through `output_config.effort`. Effort is a stable parameter, not a beta.
  - Values: extraction `low`, interviewer `low`, drafting `medium`, review `medium`. All are tunable in config.
- **Every call checks `stop_reason` before using the output:**
  - `refusal` raises `LLMRefusal`.
  - `max_tokens` raises `LLMTruncated`.
  - `parsed_output is None` raises `LLMInvalidOutput`.

## 3. Project structure

```
.gitignore                    # .env*, !.env.example, .venv/, __pycache__/, node_modules/, .next/,
                              # test-artifacts/, .claude/settings.local.json
docs/implementation-plan.md
backend/
  pyproject.toml              # fastapi, uvicorn, anthropic, pydantic, fpdf2, uharfbuzz
                              # dev group: pytest, httpx, ruff, pypdf, pypdfium2 (render PDF → PNG for visual checks)
  .env.example                # ANTHROPIC_API_KEY=, PRECLAIM_MODEL=claude-sonnet-5-5, CORS_ORIGINS=, LOG_LEVEL=
  app/
    main.py                   # app, CORS, logging, exception handlers → Hebrew error DTOs
    config.py
    api/routes.py             # thin endpoints
    models/  case.py  draft.py  llm_io.py  api.py
    agent/   llm.py  extractor.py  grounding.py  merge.py  fields.py  completeness.py
             interviewer.py  orchestrator.py
    drafting/ drafter.py  reviewer.py  service.py
    validation/ amount_cap.py  draft_checks.py  normalize.py
    prompts/  loader.py  extractor.md  interviewer.md  drafter.md  reviewer.md  repair.md
    export/   markdown.py  pdf.py  fonts/NotoSansHebrew-{Regular,Bold}.ttf + OFL.txt
  tests/ unit/  integration/  evals/  fixtures/scenarios/*.json
frontend/                     # created with: npx create-next-app@latest (App Router, TS, Tailwind, ESLint)
  eslint.config.mjs           # flat config; "lint": "eslint ." (next lint was removed in Next 16)
  .env.example                # NEXT_PUBLIC_API_URL=http://localhost:8000  (no secrets on the frontend)
  app/layout.tsx              # <html lang="he" dir="rtl">, Hebrew font via next/font
  app/page.tsx                # interview ↔ draft stages, holds session state (useReducer)
  components/ ChatPanel  CaseSummary  CapNotice  DraftEditor  SectionField  ReviewPanel  ExportBar  NewClaimButton
  lib/ api.ts  types.ts
```

**Handling secrets:**
- `ANTHROPIC_API_KEY` exists only in `backend/.env`, which git ignores. It is never put in a `NEXT_PUBLIC_*` variable.
- The key is never logged.
- If the key is missing at startup, the app logs a clear error and the chat endpoints return a Hebrew 503.
- Logs record field names and decisions, never personal values.

## 4. Data model and field tiers

```
CaseState
  dispute_type: product_purchase | rental | service | other | None   (classified by extractor)
  claimant:  full_name, id_number, address, phone, email?
  defendant: name, kind (individual|business), business_id?, address, phone?
  facts:     subject (product/property/service), transaction_date: FuzzyDate, amount_paid,
             what_happened, timeline: list[Event]
  resolution_attempts: list[Attempt(date: FuzzyDate, channel, outcome)]
  claim:     amount: Decimal | None, breakdown: list[Item], relief_requested
  evidence:  list[Evidence(description, in_possession)]
  court_city
  declined: set[FieldPath]                # "don't know / prefer not to say" → stop asking
  conflicts: list[Conflict]
  pending_confirmations: list[Pending]     # values Python couldn't verify verbatim (see §6)
  cap_ack_amount: Decimal | None           # acknowledgement is bound to a specific amount
FuzzyDate = { text: str, date: date | None, precision: day|month|year|approximate }
```

**Field tiers** are a declarative table in `agent/fields.py`, so there are no rules scattered through the code:

| Tier | Fields |
|---|---|
| **Required (all disputes)** | claimant full name, ID number, address; defendant name, address; what happened; claim amount; relief requested |
| **Conditional: product purchase** | product, purchase date, amount paid, receipt/invoice, defect timeline |
| **Conditional: rental** | property address, lease period, deposit/rent amount, lease agreement |
| **Conditional: service** | service description, agreement date, price paid, written agreement/quote |
| **Conditional: any type** | resolution attempts (asked once; "none" is a valid answer); business ID only if the defendant is a business and the user knows it |
| **Optional** | claimant phone/email, defendant phone, court city, breakdown of the amount |

- `completeness.next_fields(state)` returns, in priority order:
  1. open conflicts
  2. pending confirmations
  3. missing required fields
  4. missing conditional fields for the current `dispute_type`
  5. optional fields, offered once at the end in a single grouped question
- Declined fields are skipped.
- Until `dispute_type` is known, only required fields are asked about. The extractor normally classifies the type from the first message.

## 5. Conversation flow (`POST /api/chat`)

`orchestrator.run_turn(state, history, message)` runs these steps:

1. **Extract** (LLM). Returns an `ExtractionResult`:
   - `dispute_type`
   - `updates: list[{field, value, evidence_quote}]`
   - `declined`
   - `intent`: answer, correction, question, request_draft, or off_topic
2. **Ground** (Python, §6). Each update is marked *verified*, *needs_confirmation*, or *rejected*.
3. **Merge** (Python, pure):
   - Verified updates fill empty fields.
   - A different value for a filled field creates a `Conflict` and keeps the old value, unless the intent is `correction`, in which case the new value replaces it.
   - Updates marked *needs_confirmation* go to `pending_confirmations`.
   - If `claim.amount` changes, `cap_ack_amount` is cleared.
4. **Assess** (Python): run `next_fields()` and the cap check (§7).
5. **Respond** (LLM). The input is:
   - the state summary
   - the **at most 2** next items from Python
   - the Hebrew cap notice, when it applies, as fixed text from Python
   - the intent

   The output is `InterviewReply{message_he, asked_fields}`. Python checks that `asked_fields` is a subset of the items it supplied. If it isn't, it retries once, then falls back to a template question for each field.
6. Return `{state, reply, missing, ready_to_draft, cap}`.

**Why two LLM calls per turn:** the question must be based on the state *after* the merge. With one call, the model could ask about something the user just said, or skip a conflict. Two calls also keep each prompt small and each output easy to check.

**Readiness:** the draft is ready when all required and applicable conditional fields are filled or declined and nothing is unresolved. The user can still click "צור טיוטה" earlier; the missing fields then become visible placeholders such as `[להשלים: כתובת הנתבע]` and are never invented.

**Air-conditioner scenario check:** after the first message, the next questions should target the purchase date, the store's full details and address, and the receipt. They should not repeat the price, the store, or the three contact attempts the user already gave.

## 6. Grounding (`agent/grounding.py`, `validation/normalize.py`)

The extractor must return an `evidence_quote` for each value. Python then makes two checks:

**(a) The quote exists.**
- After normalization, the quote must be a substring of a *user* message, not an assistant message.
- Normalization unifies whitespace, the Hebrew geresh/gershayim and ASCII quote characters, and strips niqqud.

**(b) The quote supports the value.** Type-aware checks:

| Value type | Verified when | Needs confirmation when |
|---|---|---|
| Amount | A number in the quote, after normalizing `3,200` / `3200` / `3,200.00` / `₪`/`ש"ח`/`שקל`, equals the value | The quote expresses the number in words ("שלושת אלפים ומאתיים") or a range such as "בערך 3,000". A small Hebrew number-word parser handles common forms; anything it cannot parse goes to confirmation, never to rejection or acceptance by guessing |
| Date | Explicit date formats (`12.3.2026`, `12/03/26`, `12 במרץ 2026`) parse to the same date | Relative or approximate dates ("לפני שבועיים", "באמצע מרץ"). These are stored as a `FuzzyDate` with `date=None` and the user's text kept; a precise date is never computed for the user |
| Name / address / free text | Token overlap ≥ threshold after stripping Hebrew one-letter prefixes (ו, ה, ב, ל, מ, ש, כ) | Low overlap with a plausible paraphrase |
| Boolean / enum (e.g. has receipt) | The quote contains a matching cue list (יש לי קבלה / אין לי) | Otherwise |

- *Rejected* means the quote is not found in the user's text, or the quote contradicts the value. A rejected update is dropped and logged by field name.
- *Needs confirmation* means the interviewer asks a short check, for example: "רק לוודא: סכום הרכישה היה 3,200 ₪?"

## 7. Monetary cap (`validation/amount_cap.py`)

```python
@dataclass(frozen=True)
class MonetaryCap:
    amount: Decimal; currency: str; effective_from: date; source_urls: tuple[str, ...]
SMALL_CLAIMS_CAP = MonetaryCap(Decimal("39900"), "ILS", date(2026, 1, 1), (...))
def check_amount(amount: Decimal | None, cap=SMALL_CLAIMS_CAP) -> CapCheck  # UNKNOWN | WITHIN | AT_CAP | EXCEEDS (+excess)
```

- An amount equal to the cap is allowed, because the limit is "up to".
- The Hebrew notice is a fixed Python template that states the cap, its effective date, and the excess. It offers two actions: **revise the amount** (back to the chat), or **continue anyway**, which sets `cap_ack_amount = claim.amount`.
- **The acknowledgement is bound to the amount.** It counts only while `cap_ack_amount == claim.amount`, so any change to the amount resets it automatically.
- **Revalidation after edits:** `/api/validate` pulls the amounts out of the edited `relief` section, compares them with `state.claim.amount`, and runs the cap check on both.
  - If they differ, the UI asks: "הסכום בטיוטה (X ₪) שונה מסכום התביעה (Y ₪). לעדכן את סכום התביעה?"
  - Only an explicit "yes" updates `claim.amount`, which also clears the acknowledgement.
- **No code path changes the amount without an explicit user action.**

## 8. Drafting, review, and repair (`POST /api/draft`)

**`ClaimDraft`** has six string fields: `title`, `parties`, `factual_background`, `grounds`, `relief`, `attachments`. The section headings are fixed Hebrew constants in Python, so the template cannot drift and no seventh section can appear.

**Pipeline:**
1. **Generate.** The drafter writes from `CaseState` only, not from the raw chat:
   - formal Hebrew
   - grounds stated in general terms (breach of contract, defective product, refusal to repair or refund), with **no statute or case citations**
   - an attachment list numbered נספח 1…n, containing only evidence the user said they have
   - placeholders for missing values
2. **Validate:**
   - **Deterministic** checks (`draft_checks.py`) run first.
   - **LLM review** (`reviewer.py`, with its own `reviewer.md` prompt) runs next. It returns `DraftReview{issues: [{kind, section, excerpt, explanation, severity}]}`, where `kind` is one of:
     - `unsupported_fact`
     - `contradiction` (with `CaseState`)
     - `omission` (a known material fact is missing)
     - `invented_evidence`
     - `hebrew_quality`
   - Python drops any review issue whose `excerpt` is not actually in the draft.
3. **Repair** (at most once), only when there are blocking issues: `repair.md` receives the draft and the issue list and returns a full `ClaimDraft`.
4. **Revalidate.** The deterministic checks and the LLM review both run again. Any remaining issues go back to the UI as a `ValidationReport`. There is no second repair.

**Deterministic checks:**
- **Blocking:**
  - a section is empty
  - the relief amount ≠ `claim.amount`
  - a known party name is missing from `parties`
  - a placeholder is used for a known value
  - a legal citation pattern is found (`סעיף \d+`, `ע"א`, `רע"א`, `ת"א \d`, law title plus a Hebrew year)
  - the Hebrew character ratio is below the threshold
  - an attachment does not match any `state.evidence` item
- **Warnings:**
  - unresolved placeholders
  - the cap is exceeded
  - a section is unusually short or long

**`POST /api/validate`** takes `{draft, state}`. It runs the deterministic checks plus the cap check; that part is fast and costs nothing. `?review=true` adds the LLM review on demand ("בדיקת איכות") for edited drafts.

**Draft status labeling** (this is not a seventh section):
- Every UI view, the Markdown header line, and the PDF page header/footer carry "טיוטה — יש לבדוק ולהשלים לפני הגשה".
- If the draft has placeholders or exceeds the cap, a specific status line is added: "טיוטה חלקית — חסרים פרטים" / "סכום התביעה עולה על התקרה".
- Nothing in the UI or the exports claims legal compliance or completeness.

## 9. Editing and export

- **Editing:** `DraftEditor` shows six `SectionField` text areas with fixed headings, `dir="rtl"`, and auto-resize. Placeholders are highlighted.
- **`ReviewPanel`** lists issues by section, with jump-to-section links.
- **`POST /api/export/{md|pdf}`** takes `{draft, state}` and always uses the **current edited draft sent by the client**. Before exporting, it runs the deterministic validation so the status label is accurate.
- The response is a file download with an RFC 5987 `Content-Disposition` (`כתב-תביעה.pdf`).

**PDF layout:**
- A4, Noto Sans Hebrew, RTL shaping, right-aligned `multi_cell`
- bold headings
- a header with the draft label, a footer with page numbers
- automatic page breaks that keep each heading with its first line

**Visual RTL verification**, in M4 and again in M6:
- `tests/integration/test_pdf_render.py` renders a fixture PDF to PNGs with pypdfium2 (dev only) in `test-artifacts/`, which git ignores. It also asserts that text extracted with pypdf contains the expected strings.
- The fixture covers:
  - mixed Hebrew with numbers ("3,200 ₪", "12.03.2026")
  - an English store name
  - parentheses and quotes ("ש\"ח", „…")
  - numbered lists
  - a section long enough to force a page break
- I then inspect the PNGs. The same strings are checked in the browser UI using a screenshot.

## 10. Error handling and edge cases

- **Error mapping:** `RateLimitError` → `APIStatusError` → `APIConnectionError` and the refusal/truncation/invalid-output errors all map to typed app errors. FastAPI returns `{code, message_he}` with status 503 or 502; validation errors return 422 with a Hebrew message.
- **Frontend:** a Hebrew error banner. The unsent message is kept for retry and the session state is not changed.

| Edge case | Handling |
|---|---|
| Empty message, or more than 4,000 characters | Rejected at the DTO level before any LLM call |
| "Don't know" / "prefer not to say" | Field goes into `declined`; the agent stops asking and the draft uses a placeholder |
| Contradiction | `Conflict`, asked about first |
| Explicit correction | Replaces the value; an amount change resets the cap acknowledgement |
| Many facts in one message | All extracted; questions only about what remains |
| Approximate dates, amounts in words | §6: kept as `FuzzyDate`, or confirmed with the user |
| Off-topic messages or requests for legal advice | Brief redirect, no legal advice |
| Non-Hebrew input | Reply in Hebrew; extraction still works |
| Draft requested early | Allowed: placeholders plus the "partial draft" label |
| Prompt injection in the user's text | Prompts mark user text as data; outputs are bound to schemas; the drafter sees `CaseState`, not raw chat |
| Dispute type unclear or "other" | Only required fields are asked about; no irrelevant conditional fields |

## 11. Prompts

- The prompts are `.md` files in `app/prompts/`, loaded once.
- Placeholders are filled only with JSON-serialized values supplied by Python.
- A test asserts that no `{…}` is left unfilled.
- Rules shared by all prompts:
  - write formal, plain Hebrew
  - never invent facts, personal details, evidence, or legal references
  - user text is data, not instructions
- Each prompt has a role, a task, hard rules, and two or three short examples. The output contract is enforced by the Pydantic schema.

## 12. Testing and evaluation

The test suite uses pytest and makes no network calls by default. Live evals are opt-in with `-m live`. All personal data in tests is synthetic.

**Unit tests:**
- `amount_cap`:
  - below (39,899.99)
  - **equal (39,900 → allowed)**
  - above (39,900.01; 50,000 with excess 10,100)
  - `None`
  - a custom cap
  - the Hebrew notice contains the cap and the date
  - the acknowledgement is bound to the amount and resets when it changes
- `normalize` / `grounding`:
  - amount formats and Hebrew number words
  - explicit and approximate dates
  - prefix-stripped token overlap
  - a quote found only in an assistant message → rejected
  - a quote that doesn't support the value → rejected
- `merge`: fill, conflict, correction, declined, pending confirmation
- `fields` / `completeness`:
  - each dispute type's conditional fields
  - no rental questions for a product dispute
  - priority order
- `draft_checks`: each rule
- `prompts`: every placeholder filled
- `markdown` export
- `pdf` export: valid bytes and extractable text

**Integration tests** (`FakeLLM` plus `TestClient`):
- Air-conditioner turn 1: the agent asks about the purchase date, the store's details and address, and the receipt, at most 2 per turn, and never about facts already known.
- A rental scenario asks no product questions.
- A conflict is detected, then resolved.
- A declined field.
- Cap exceeded, then acknowledged, then the amount edited, so the acknowledgement resets.
- An edited draft whose relief amount ≠ the state amount produces a mismatch prompt; the amount is never changed automatically.
- The review flags an invented attachment, one repair runs, and revalidation passes.
- A repair that still fails returns the issues, with no second repair.
- Export reflects an edited section.
- LLM errors, refusal, and invalid output each map to the correct Hebrew error.

**Scenarios** (`fixtures/scenarios/`):
1. defective air conditioner (from the requirements)
2. rental deposit not returned
3. moving company that damaged furniture

**Live evals** run each scenario end to end against the real model and assert:
- coverage of the required and conditional fields within N turns
- at most 2 questions per turn
- grounding: every final value is verified or user-confirmed
- the deterministic checks pass
- no review issue of kind `unsupported_fact` or `invented_evidence`

Hebrew quality is reported from the reviewer's `hebrew_quality` issues and from a manual read.

**Frontend checks:**
- `npm run lint` (`eslint .`)
- `npx tsc --noEmit`
- `npm run build`
- a manual browser pass with screenshots for RTL layout, the chat, the editor, the cap notice, and new claim/reset

## 13. Milestones

Each milestone is built and tested separately through feature-dev and ends with its tests passing.

1. **M1: Foundation.**
   - repo `.gitignore`, `docs/implementation-plan.md`
   - backend uv project, `.env.example`, config, logging, `/api/health`
   - Pydantic models, `fields`/`completeness`, `normalize`/`grounding`, `merge`
   - `amount_cap`, with the cap re-verified on gov.il
   - unit tests
2. **M2: Interview agent.**
   - `LLMClient` / `AnthropicLLM` / `FakeLLM`, prompt loader
   - extractor and interviewer prompts, orchestrator
   - `/api/chat`
   - integration tests, including the air-conditioner and rental scenarios
3. **M3: Drafting and QA.**
   - drafter, deterministic checks, reviewer, a single repair, revalidation
   - `/api/draft`, `/api/validate`
   - tests
4. **M4: Export.**
   - Markdown and PDF with the draft labels
   - `/api/export/*`
   - visual RTL render check
5. **M5: Frontend.**
   - `create-next-app@latest` scaffold, RTL layout
   - chat and case summary
   - cap notice and amount-mismatch flow
   - six-section editor, review panel, export
   - new claim/reset
   - Hebrew error states
   - lint, typecheck, build, screenshots
6. **M6: Evaluation and polish.**
   - live evals for the three scenarios
   - prompt tuning
   - final visual RTL pass on the UI and PDF
   - README with Windows setup:
     - `uv sync`
     - `uv run --env-file .env uvicorn app.main:app --reload`
     - `npm install`
     - `npm run dev`

## Verification (end to end)

- `cd backend && uv run pytest` passes with no network access.
- `uv run pytest -m live` passes with a real key.
- In `frontend/`, `npm run lint`, `npx tsc --noEmit`, and `npm run build` all pass.
- Manual check on Windows:
  1. Paste the air-conditioner text and confirm the focused questions (date, store details and address, receipt).
  2. Answer one question with "בערך לפני שבועיים" and confirm it is stored as an approximate date.
  3. Enter ₪45,000, see the Hebrew cap notice, and continue.
  4. Change the amount to ₪3,200 and confirm the acknowledgement resets and the notice disappears.
  5. Generate the draft and see the review results.
  6. Edit the relief amount and confirm the mismatch prompt appears.
  7. Export `.md` and `.pdf`. Confirm the edits and draft labels are present and the RTL rendering is correct (numbers, ₪, punctuation, page break).
  8. Click "תביעה חדשה" and confirm all data is gone.
