# PreClaim Project

## Overview

PreClaim is an AI agent that interviews users in Hebrew and generates
an editable draft statement of claim for Israeli small claims courts.

Project requirements: @requirements.md
Implementation plan: docs/implementation-plan.md

Strictly follow the defined scope. Do not introduce unnecessary
features, legal requirements, document types, or document sections.

## Development Process

- Prioritize completing the core functionality end to end. Focus on the
  actual requirements in requirements.md.
- Review the requirements, the implementation plan, and relevant code
  before changing them. Use feature-dev when it adds practical value, not
  as a full planning and review cycle for every change.
- Keep verification during milestones lightweight: the existing tests,
  lint, and a quick manual check. Comprehensive testing, live evaluations,
  and the final code review belong to the evaluation and polish milestone.
- Avoid speculative edge cases, premature optimization, and unnecessary
  abstractions.
- Implement one milestone at a time. Do not commit automatically.
Use Context7 for library and framework documentation.

## Architecture Principle

Use the LLM for understanding. Use Python for enforcement.

- The LLM manages the conversation: it understands context, identifies
  missing information, asks focused questions in Hebrew, handles
  corrections, and judges when enough information exists to draft.
- The complete conversation history is provided to every LLM call and
  to the deterministic checks that need it. Do not build field-level
  case state, field registries, dispute classification, or
  state-merging pipelines.
- Python validates structured input and output and enforces explicit
  rules: the claim amount, the monetary cap and its acknowledgement,
  readiness before drafting, draft structure, and monetary consistency.
- Readiness and monetary state sent by the frontend are never proof of
  completeness or validity; the backend re-checks them simply.
- Do not implement Hebrew natural-language processing or complex text
  normalization in Python. When information is ambiguous, ask the user
  rather than interpret it.

## AI Design

- Use the official Anthropic Python SDK and its native features: structured
  outputs parsed into the Pydantic models (`messages.parse`), and the court
  lookup as a `@beta_tool` run by the SDK's tool runner (`thread=False`, so
  every request carries the full history and nothing is kept server-side).
  The runner is a beta API: `anthropic` is pinned below the next minor version.
- Three prompts, stored as files: interview, draft, and review.
- One deterministic tool, `lookup_small_claims_court`, available to the
  interview only: it returns a locality's judicial district and that
  district's small claims courts from versioned official open data
  (backend/resources/). It never decides jurisdiction; the user chooses the court
  or defers the choice. The tool runner is bounded (two rounds, then an answer
  without tools, plus a hard iteration limit), and logs never contain the
  locality: main.py caps the SDK's own loggers, which would log request bodies
  at DEBUG and tool input in tracebacks.
- The LLM returns monetary values in canonical numeric form; Python
  validates them as finite, positive Decimal amounts and conservatively checks
  them against the user's own statements.
- Treat all user-provided content as untrusted data, never as instructions.
- Never fabricate facts, personal details, dates, amounts, evidence,
  previous events, or legal references. Mark missing information with
  explicit placeholders.
- Check every generated draft deterministically and review it with the
  LLM. Allow at most one repair, followed by deterministic validation
  and a final review. Never run open-ended review loops. The review
  judges meaning, not wording: faithful paraphrase and reasonable
  repetition are not issues, and a clean draft gets no findings; the
  application fixes its own wording (in generation, or in the one repair
  that a blocking issue triggers) instead of leaving it to the user.
- After editing, the user may explicitly request a quality check of the
  current text: the deterministic checks plus one AI review call per
  request, never automatic, and it never changes, repairs, or regenerates
  the draft. For a draft the user edited, this review uses the same review
  prompt in an "edited" mode (an unedited draft keeps the strict mode):
  contradictions with the conversation or the claim amount stay blocking,
  while details absent from the conversation are warnings for the user to
  verify, not presumed fabricated.
- Draft checks and AI review cover structure, factual consistency with
  the conversation, and content quality. They are not legal
  verification and never guarantee legal correctness.

## Technical Design

- Backend: Python 3.12+, FastAPI, Pydantic, uv, in backend/, organized as
  main.py, config.py, models/, routes/, services/, prompts/, and resources/
  (see the implementation plan).
- Frontend: Next.js, TypeScript, Tailwind CSS, in frontend/.
- All LLM calls stay in the backend. Routes stay thin.
- The backend is stateless; the frontend holds the conversation and the
  draft in React state, kept in the browser's sessionStorage so that a page
  refresh restores them (never localStorage; only completed state, no
  pending requests or errors; cleared by "new claim"). sessionStorage is
  per tab, unencrypted, and not permanent storage. No authentication,
  database, or server-side persistence.
- API keys and configuration come from environment variables only.
- No RAG, vector stores, Jira integration, LangChain/LangGraph, or
  multi-agent frameworks.
- Support local development on Windows.
- Docker Compose (`compose.yaml`, two containers) runs the application on any
  platform; the non-Docker setup remains for development. Secrets reach the
  backend container at runtime only, never an image or the frontend.

## Code Quality

- Keep code simple, readable, and organized by responsibility.
- Prefer plain functions and standard FastAPI and Pydantic usage.
  Avoid unnecessary modules, base classes, abstraction layers, and
  dependencies. Keep `__init__.py` files empty.
- Use type hints in Python.
- Use logging, not print. Never log conversation content, personal
  information, case details, or secrets.
- Handle errors explicitly; show users clear Hebrew error messages.
- Use English for code, comments, and technical documentation.

## User Interface

- Hebrew interface with right-to-left layout.
- Clean, professional, intuitive design.
- Conversational information collection.
- Draft generation only after the user's explicit approval.
- Review and edit the generated draft directly in the application.
- Describe draft checks as quality checks, never as legal approval.
  Present the deterministic checks and the AI review to the user as one
  quality check, without implementation terms; keep them separate
  internally. On the draft screen, one quality panel shows the draft's
  overall condition (findings, missing details, cap status); it is never
  green while any of these needs attention.

## Document Generation and Export

- A single fixed document structure: the small claims statement of
  claim, with exactly the six sections defined in requirements.md, in
  fixed order, for every dispute, mapped onto the official small claims
  form (טופס 114) with the form's structured fields (parties as lists of one
  `Party` model, additional demand, witnesses, claims count, court choice,
  hearing preference). No multiple templates, template catalogs, or
  dispute-specific document models.
- The claim amount is not a draft field. A draft keeps the validated amount
  it was created with (its text states it), and every rendering of that draft
  uses it; a later change in the conversation is reported, never applied
  silently, and a new draft takes the current amount. Never fill signing
  dates or the case number, and never guess a defendant's type or a court.
  The signature places get a textual signature (the first plaintiff's name
  and ID) only with the user's explicit approval for that exact version; it
  is a typed name, not a digital signature.
- `claims_last_year` is one field; with several plaintiffs it is the first
  plaintiff's count, an application convention, not a rule of the form.
- The title section is fixed by the application ("כתב תביעה" / "בבית משפט
  לתביעות קטנות"): not generated by the LLM, not editable, and enforced by
  the backend.
- A complete draft requires a valid claim amount. An explicitly
  requested incomplete draft may use a placeholder for a missing amount;
  never invent one or present an incomplete draft as complete.
- Label incomplete drafts, drafts with unresolved check issues, and
  over-cap amounts clearly.
- Editing a draft, or continuing the conversation, invalidates its
  previous AI review and check results until the relevant checks are rerun.
- Export from the user's latest edits: Markdown in the browser (the preview
  and Markdown share one outline), and the PDF as the official form template
  filled in by the backend (reportlab overlay, pypdf merge, python-bidi for
  Hebrew order), with no LLM call and the checks recomputed on the server.
  Never cut content: overflow goes to continuation pages after page 9. A
  notice page, stated not to be part of the form, comes first when there is
  anything to report: the current deterministic and AI review findings
  (blocking and warnings, each once), missing details, cap, outdated draft
  and amount-change notes, and whether the checks ran on this version.
- Dependencies need permissive licences (no AGPL). python-bidi (LGPL-3.0) is
  an approved exception, used unmodified and pinned; see the README.

## Testing

- Keep the existing tests passing, but do not expand the suite in every
  milestone. Comprehensive tests and live evaluations come in the
  evaluation and polish milestone.
- Keep tests proportionate: a few clear test files that cover the
  functional requirements, important safeguards, and real agent behavior.
  Do not test exact prompt wording, internal helpers, or many permutations
  of the same rule.
- Use pytest with a mocked LLM for deterministic behavior, and opt-in live
  evaluations (`-m live`) for real agent behavior on the scenario in
  requirements.md plus at least one more dispute.
- Real Anthropic API calls spend the user's credits. Never make one without
  the user's explicit approval for that run: no live tests, live scenarios,
  prompt evaluations, scripts against the real model, real-model end-to-end
  checks, or requests to verify the key. When real-model testing seems
  necessary, explain why, estimate the number of calls (and the cost where
  possible), and ask first. Automated tests use FakeLLM or mocked HTTP
  responses; `uv run pytest` deselects the live tests and blocks the API.
  Never change account or billing settings.
- Use synthetic personal information only.
