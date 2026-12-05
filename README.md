# PreClaim

PreClaim is an AI agent that interviews a person in Hebrew and prepares an
editable draft statement of claim for an Israeli small claims court. The draft
can be exported as Markdown, or as a PDF: the official small claims form
(טופס 114) filled in.

PreClaim prepares a draft only. It is not legal advice, its quality checks are
not legal verification, and its court suggestions are not a determination of
jurisdiction.

## Architecture

- **Backend** (`backend/`): Python 3.12+, FastAPI, Pydantic, uv, the Anthropic
  Python SDK. It is stateless. The LLM handles understanding (the interview,
  drafting and review), and Python enforces the rules: the claim amount and the
  monetary cap, readiness, the draft structure and deterministic checks, the
  court data, and the PDF.
- **Frontend** (`frontend/`): Next.js, TypeScript, Tailwind CSS, with a Hebrew
  right-to-left interface. The conversation and the draft live in React state,
  kept in the tab's sessionStorage (unencrypted, per tab, cleared with the tab
  or by "תביעה חדשה").

See `docs/implementation-plan.md` for the design, and `requirements.md` for the
scope.

## Setup (Windows)

Prerequisites: [uv](https://docs.astral.sh/uv/) and Node.js 20+.

```powershell
# Backend
cd backend
copy .env.example .env        # then set ANTHROPIC_API_KEY in .env
uv sync
uv run --env-file .env uvicorn main:create_app --factory --port 8000

# Frontend (second terminal)
cd frontend
npm install
npm run dev                   # http://localhost:3000
```

### Environment variables

| Variable | Where | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | backend | Required for the interview, drafting and review |
| `PRECLAIM_MODEL` | backend | Optional; default `claude-sonnet-5-5` |
| `CORS_ORIGINS` | backend | Optional; default `http://localhost:3000` |
| `LOG_LEVEL` | backend | Optional; default `INFO` |
| `NEXT_PUBLIC_API_URL` | frontend | Optional; default `http://localhost:8000` |

Keys come from the environment only; never commit `.env`.

## Checks

```powershell
cd backend
uv run pytest -q                                   # mocked LLM
uv run ruff check . ; uv run ruff format --check .
uv run --env-file .env pytest -m live -s           # opt-in live evaluations
uv run python scripts/render_sample_pdfs.py        # sample PDFs and PNGs in backend/test-artifacts/pdf/

cd ../frontend
npm run lint ; npx tsc --noEmit ; npm run build
```

The live evaluations write transcripts, drafts and PDFs to
`backend/test-artifacts/live/`. All test data is synthetic.

## The official form

- **Template:** `backend/assets/sc21825-template.pdf` is the Judiciary's form
  114, "כתב תביעה בבית משפט לתביעות קטנות" (מהדורה חמישית), published on gov.il as
  `sc21825.docx` and converted to PDF by the project owner. SHA-256:
  `f0ca6713618bde5e0ce0f6381891a9ae441d714d813cd238553dbf08cdae8163`.
  The template has no form fields; the field positions in
  `backend/services/pdf_service.py` were measured from this edition and must be
  re-measured if the form changes.
- **What is filled:** parties (two slots per table; additional parties continue
  on a separate page, and the form's "attached" box is ticked), the court, the
  validated claim amount, the additional demand, the numbered claim reasons
  (facts, grounds, relief), the claims count, documents, witnesses, the court
  choice and the hearing preference. Signatures, signing dates, the
  declarations and the case number are never filled.
- **Nothing is cut:** content that does not fit continues on pages appended
  after page 9. A notice page ("הערות לטיוטה", not part of the form, to be removed
  before filing) comes first when the draft has missing details, check
  findings (blocking or warnings), an over-cap amount, or an out-of-date check.

## Court data

`backend/data/small_claims_courts.json` is derived from two datasets published
by the Israeli Judiciary (הרשות השופטת) on data.gov.il, licence "אחר (פתוח)":

- [בתי המשפט לתביעות קטנות בחלוקה למחוזות](https://data.gov.il/dataset/432ee66d-0e62-43f0-b0e6-2ff66e961a02) (localities by judicial district)
- [מאגר בתי משפט ובתי דין לעבודה](https://data.gov.il/dataset/b71257cf-d117-47b0-a800-06fd6e53f2d8) (the courts registry; the 30 small claims courts are used)

Retrieved 2026-12-05 (source metadata updated 2026-11-23; recorded in the
file). Rebuild with `uv run python scripts/update_court_data.py`. The datasets
are joined on the Hebrew district name. Names are kept exactly as published: one
court name is truncated in the source ("ת המשפט לתביעות קטנות - נוף הגליל-נצרת"),
`שפיר` appears in two districts, and one Tel Aviv location receives the public
only and holds no hearings (flagged `reception_only`).

**Limitation:** the data assigns localities to districts, not to a specific
court, so the agent presents the district's courts and the user chooses. This
is not a determination of jurisdiction.

## Dependencies and licences

| Component | Licence | Use |
|---|---|---|
| reportlab 5.1.3 | BSD | Drawing the PDF overlay |
| pypdf 7.2.0 | BSD-3-Clause | Merging the overlay with the template |
| pillow, charset-normalizer | MIT-CMU, MIT | reportlab dependencies |
| python-bidi 0.6.12 | LGPL-3.0 (its Rust crates: MIT/Apache-2.0) | Hebrew bidirectional order in the PDF |
| Liberation Sans 2.1.5 | SIL OFL 1.1 (`backend/assets/fonts/LICENSE-LiberationSans.txt`) | PDF font |
| pypdfium2 (dev only) | BSD-3-Clause / Apache-2.0 | Rendering sample PDFs to PNG |
| Court data | data.gov.il, "אחר (פתוח)" | Court lookup |

python-bidi is the only non-permissive dependency. It is used unmodified, as a
separately installed package, so the LGPL places no obligations on PreClaim's
own code; distributing a bundle that includes it would require keeping its
licence notice and allowing it to be replaced.

## Known limitations

- **Bidi workaround:** python-bidi orders text correctly but does not mirror
  brackets, so `backend/services/rtl.py` reads the resolved levels from
  python-bidi's `debug=True` output (not a documented API) and applies the
  reordering and mirroring itself. The version is pinned, and
  `tests/test_pdf.py` covers mixed Hebrew and English, numbers, dates,
  brackets and placeholders, so a change in that output fails the tests.
- **Copying text from the PDF:** the text is drawn in visual order. Pure Hebrew
  lines usually copy correctly; mixed Hebrew, English and numbers may copy in a
  different order, and brackets may come out reversed. The Markdown export and
  the in-app editor hold the editable text.
- **Fixed layout:** the coordinates match this edition of the template only.
- **The court lookup** relies on official spelling; the agent may retry once
  with a corrected spelling and otherwise asks the user.
- Not legal advice; quality checks are not legal verification.
