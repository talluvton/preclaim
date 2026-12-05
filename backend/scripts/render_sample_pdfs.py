"""Render the synthetic sample drafts as filled forms, for visual checks.

Run from backend/:  uv run python scripts/render_sample_pdfs.py

Writes backend/test-artifacts/pdf/<sample>.pdf and, with the dev dependency pypdfium2, one
PNG per page. Synthetic data only (tests/samples.py).
"""

import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from services.document_service import pdf_notice  # noqa: E402
from services.pdf_service import render_claim_pdf, signature_text  # noqa: E402
from services.validation import check_cap, check_draft  # noqa: E402
from tests.samples import samples  # noqa: E402

OUT = Path(__file__).parents[1] / "test-artifacts" / "pdf"
USER_MESSAGES = ["קניתי מזגן בסכום 3,200 ₪ בחנות X, המזגן התקלקל אחרי שבועיים."]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, draft in (samples() | {"signed": samples()["short"]}).items():
        amount = None if name == "missing" else Decimal(3200)
        cap = check_cap(amount, None)
        check = check_draft(draft, amount, cap, USER_MESSAGES)
        notice = pdf_notice(check, [], over_cap=False, conversation_changed=False)
        # The short sample is also rendered with an approved textual signature.
        signature = signature_text(draft) if name == "signed" else None
        pdf = render_claim_pdf(draft, amount, notice, signature)
        path = OUT / f"{name}.pdf"
        path.write_bytes(pdf)
        try:
            import pypdfium2 as pdfium
        except ImportError:
            print(f"Wrote {path} (install the dev dependencies to render PNGs)")
            continue
        document = pdfium.PdfDocument(pdf)
        for index in range(len(document)):
            document[index].render(scale=2).to_pil().save(OUT / f"{name}-{index + 1}.png")
        print(f"Wrote {path} ({len(document)} pages)")


if __name__ == "__main__":
    main()
