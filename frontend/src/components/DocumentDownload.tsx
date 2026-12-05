import { useState } from "react";

import { downloadBlob, downloadText, toMarkdown } from "@/lib/markdown";
import { ApiError, exportPdf } from "@/services/api";
import type { ExportRequest } from "@/types/documents";

interface Props {
  request: ExportRequest; // the latest text, the conversation and the quality-check state
  labels: string[]; // warning labels for the Markdown copy
}

/**
 * Export of the latest edits. Markdown is built in the browser; the PDF is the official
 * form filled in by the backend, which recomputes the checks and adds a notice page.
 */
export function DocumentDownload({ request, labels }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const buttonClass =
    "rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60";

  async function downloadPdf() {
    setBusy(true);
    setError(null);
    try {
      downloadBlob(await exportPdf(request), "טיוטת-כתב-תביעה.pdf");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "לא ניתן היה ליצור את קובץ ה-PDF. אפשר לנסות שוב.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col items-end gap-1">
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          className={buttonClass}
          onClick={() =>
            downloadText(
              toMarkdown(request.draft, request.claim_amount, labels),
              "טיוטת-כתב-תביעה.md",
              "text/markdown",
            )
          }
        >
          הורדה כקובץ Markdown
        </button>
        <button type="button" className={buttonClass} onClick={downloadPdf} disabled={busy}>
          {busy ? "מכין PDF..." : "הורדת טופס התביעה (PDF)"}
        </button>
      </div>
      {error && (
        <p role="alert" className="text-xs text-red-700">
          {error}
        </p>
      )}
    </div>
  );
}
