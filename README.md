# PreClaim

PreClaim is an AI agent that interviews a person in Hebrew and prepares an
editable draft statement of claim for an Israeli small claims court. The draft
can be exported as Markdown, or as a PDF: the official small claims form
(טופס 114) filled in.

PreClaim prepares a draft only. It is not legal advice, its quality checks are
not legal verification, and its court suggestions are not a determination of
jurisdiction.

## Quick start with Docker

Docker runs the backend and the frontend in two containers, on Windows, macOS
and Linux, with no Python, uv or Node.js to install.

**Prerequisites:** Docker with Compose v2 (`docker compose`), for example
[Docker Desktop](https://www.docker.com/products/docker-desktop/) on Windows and
macOS, or Docker Engine with the Compose plugin on Linux. The Docker engine
must be running.

**1. Set the API key.** Copy the example and set `ANTHROPIC_API_KEY` in it:

```sh
cp backend/.env.example backend/.env      # Windows: copy backend\.env.example backend\.env
```

The key is read by the backend container at runtime only. It is never copied
into an image or passed to the frontend.

**2. Start and stop.** The scripts check Docker and `backend/.env` first, then
build and start both services. They work from any directory.

| | Start | Stop |
|---|---|---|
| Windows (PowerShell) | `powershell -ExecutionPolicy Bypass -File scripts\start-windows.ps1` | `powershell -ExecutionPolicy Bypass -File scripts\stop-windows.ps1` |
| macOS and Linux | `./scripts/start.sh` | `./scripts/stop.sh` |

Or with Docker Compose directly, from the repository root:

```sh
docker compose up --build -d     # build and start
docker compose down              # stop and remove PreClaim's containers
```

**3. Open** http://localhost:3000. The backend is at http://localhost:8000
(health check: http://localhost:8000/api/health). Both ports are published on
this machine only (127.0.0.1).

**Logs:** `docker compose logs -f` (or `docker compose logs -f backend`).
The logs never contain conversation content.

**After code changes:** run the start script or `docker compose up --build -d`
again; only the changed layers are rebuilt.

**Troubleshooting**

- *The Docker engine is not running* (or `error during connect`): start
  Docker Desktop, or the docker service on Linux, wait until it is ready, and
  try again.
- *Port 3000 or 8000 is already in use* (`port is already allocated`): stop
  whatever uses it, such as a local `npm run dev` or `uvicorn` started without
  Docker, then start again.
- *The page loads but every request fails:* check `docker compose ps` (the
  backend should be `healthy`) and `docker compose logs backend`. Open the
  application at `http://localhost:3000`, the origin the backend allows by
  default (`CORS_ORIGINS`).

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

## Local development setup (without Docker)

An alternative to Docker, with live reload. Prerequisites:
[uv](https://docs.astral.sh/uv/) and Node.js 20+. The commands are for Windows
(PowerShell); on macOS and Linux use `cp` instead of `copy`.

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
| `NEXT_PUBLIC_API_URL` | frontend | Optional; default `http://localhost:8000`. Read by the browser and fixed at build time (a build argument in `compose.yaml`) |

Keys come from the environment only; never commit `.env`. The optional settings
are commented out in `backend/.env.example` and `frontend/.env.example`, showing
their defaults, so the code's defaults apply unless you uncomment one.

The model call settings (`LLM_MAX_TOKENS`, `LLM_TIMEOUT_SECONDS`,
`LLM_MAX_RETRIES`) are named constants in `backend/config.py`, beside the default
model, not environment variables.

## Checks

```powershell
cd backend
uv run pytest -q                                   # mocked LLM, no API calls, free
uv run ruff check . ; uv run ruff format --check .
uv run --env-file .env pytest -m live -s           # opt-in live evaluations: spends credits
uv run python scripts/render_sample_pdfs.py        # sample PDFs and PNGs in backend/test-artifacts/pdf/

cd ../frontend
npm test                                           # numbering shared with the PDF (Node 22+)
npm run build ; npm run lint ; npx tsc --noEmit    # tsc after a build (Next.js generates types)
```

`uv run pytest` never calls the Anthropic API: it deselects the live tests, the
other tests use a fake model or mocked HTTP responses, and their SDK base URL points
at a closed local port, so even a key in the environment cannot be used. The live
evaluations run only with `-m live` and a key, and they spend API credits (the
approximate number of calls is in `backend/tests/test_live.py`); select single cases
with `-k`. They write transcripts, drafts and PDFs to `backend/test-artifacts/live/`
(gitignored). All test data is synthetic.

## The official form

- **Template:** `backend/resources/sc21825-template.pdf` is the Judiciary's form
  114, "כתב תביעה בבית משפט לתביעות קטנות" (מהדורה חמישית), published on gov.il as
  `sc21825.docx` and converted to PDF by the project owner. SHA-256:
  `f0ca6713618bde5e0ce0f6381891a9ae441d714d813cd238553dbf08cdae8163`.
  The template has no form fields; the field positions in
  `backend/services/pdf_service.py` were measured from this edition and must be
  re-measured if the form changes.
- **What is filled:** parties (two slots per table; additional parties continue
  on a separate page, and the form's "attached" box is ticked), the court, the
  validated claim amount, the additional demand, the numbered claim reasons
  (facts, grounds, relief), the claims count (with several plaintiffs, the
  first plaintiff's: an application convention, not a verified rule of the
  form), documents, witnesses, the court choice and the hearing preference.
  The amount is the one the draft was created with; if the conversation's
  amount changed later, the notice page says so. Signing dates and the case
  number are never filled.
- **Textual signature (optional):** with the user's explicit approval for the
  exact version being exported, the first plaintiff's full name and ID number
  are typed into the three signature places (pages 5, 7 and 9). This is a
  typed name only: not a digital, cryptographic or legally verified
  signature. Missing details or placeholders mean no signature.
- **Nothing is cut:** content that does not fit continues on pages appended
  after page 9. The numbered lists (claim reasons, documents, witnesses) fill
  the form's slots in order while each item fits its own slot; the next slot
  then points to the continuation page, where the rest of the list continues
  with the same numbers. A number the user typed at the start of an item is
  not repeated, and lines the user numbered consecutively count as separate
  items, in the preview, the Markdown and the PDF alike. A notice page ("הערות לטיוטה", not part of the form, to be removed
  before filing) comes first when the draft has missing details, current
  findings of the deterministic checks or the AI review (blocking or
  warnings), an over-cap amount, a changed amount, an outdated draft, or checks
  not run on this version.

## Court data

`backend/resources/small_claims_courts.json` is derived from two datasets published
by the Israeli Judiciary (הרשות השופטת) on data.gov.il, licence "אחר (פתוח)":

- [בתי המשפט לתביעות קטנות בחלוקה למחוזות](https://data.gov.il/dataset/432ee66d-0e62-43f0-b0e6-2ff66e961a02) (localities by judicial district)
- [מאגר בתי משפט ובתי דין לעבודה](https://data.gov.il/dataset/b71257cf-d117-47b0-a800-06fd6e53f2d8) (the courts registry; the 30 small claims courts are used)

Retrieved 2026-12-05 (source metadata updated 2026-11-23; recorded in the
file). Rebuild with `uv run python scripts/update_court_data.py` (from
`backend/`); the API URL, dataset and resource IDs, request timeout and output
file are in the configuration section at the top of the script. The datasets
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
| Liberation Sans 2.1.5 | SIL OFL 1.1 (`backend/resources/fonts/LICENSE-LiberationSans.txt`) | PDF font |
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
- **Relief amounts:** the deterministic check flags a sum in the requested
  relief that is larger than the claim amount as a warning only; whether it is
  really the requested total, and a wrong total smaller than the claim amount,
  are left to the AI review.
- **Interview style:** the readable formatting (one question or option per
  line) and plain Hebrew come from the prompt, so they are likely but not
  guaranteed.
- **API errors:** billing, authentication, rate-limit and connection errors
  each get their own Hebrew message, and the user can retry once the problem
  is resolved. A 429 for the monthly spend cap is still retried by the
  Anthropic SDK (as any 429) before the billing message appears. An exhausted
  credit balance is a 400 with no error code, recognised only by its message
  text; if Anthropic rewords it, the generic "invalid response" message appears.
- **Structured output:** the SDK cannot tell truncated or refused output from
  other invalid output, so each gets the one retry before the error message.
- **Tool runner:** the court lookup runs in the SDK's beta tool runner;
  `anthropic` is pinned below the next minor version, so an upgrade is a
  deliberate step that reruns the tests.
- **Time limits:** when the browser's time limit for a request runs out, the
  backend is not told to stop; it finishes the call and its result is
  discarded.
- **Docker:** the browser-facing backend URL is fixed when the frontend image
  is built (`http://localhost:8000`); serving on another host or port means
  changing the build argument in `compose.yaml` and `CORS_ORIGINS` in
  `backend/.env`. The containers are for running the application locally, not
  a hardened deployment (no TLS or authentication). The frontend image is
  about 1 GB, mostly the Next.js runtime packages.
- Not legal advice; quality checks are not legal verification.
