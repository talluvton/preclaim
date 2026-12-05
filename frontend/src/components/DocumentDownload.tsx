import { useState } from "react";

import { downloadText, toMarkdown } from "@/lib/markdown";
import type { ClaimDraft, ExportRequest } from "@/types/documents";

interface Props {
  request: ExportRequest; // the latest text, the conversation and the quality-check state
  labels: string[]; // warning labels for the Markdown copy
  onDownloadPdf: (request: ExportRequest) => Promise<string | null>; // returns an error message
  busy: boolean; // another operation is running
  exporting: boolean;
}

/**
 * Export of the latest edits. Markdown is built in the browser; the PDF is the official
 * form filled in by the backend, which recomputes the checks and adds a notice page.
 * The optional textual signature needs the user's approval for this exact text: any edit
 * creates a new draft object, which cancels the approval. It is never stored.
 */
export function DocumentDownload({ request, labels, onDownloadPdf, busy, exporting }: Props) {
  const [error, setError] = useState<string | null>(null);
  const [approvedFor, setApprovedFor] = useState<ClaimDraft | null>(null);
  const signature = signatureText(request.draft);
  const approved = signature !== null && approvedFor === request.draft;
  const buttonClass =
    "rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60";

  async function downloadPdf() {
    setError(null);
    // The request is fixed at the click, so the file matches the version the user chose.
    setError(await onDownloadPdf({ ...request, sign: approved }));
  }

  return (
    <div className="flex flex-col items-end gap-1.5">
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          className={buttonClass}
          onClick={() =>
            downloadText(
              toMarkdown(request.draft, request.draft_amount, labels),
              "טיוטת-כתב-תביעה.md",
              "text/markdown",
            )
          }
        >
          הורדה כקובץ Markdown
        </button>
        <button type="button" className={buttonClass} onClick={downloadPdf} disabled={busy}>
          {exporting ? "מכין PDF..." : "הורדת טופס התביעה (PDF)"}
        </button>
      </div>
      <label className="flex max-w-md items-start gap-2 text-xs leading-5 text-slate-600">
        <input
          type="checkbox"
          className="mt-1"
          checked={approved}
          disabled={signature === null || busy}
          onChange={(e) => setApprovedFor(e.target.checked ? request.draft : null)}
        />
        <span>
          {signature ? (
            <>
              להוסיף לטופס ה-PDF חתימה טקסטואלית בשלושת מקומות החתימה (עמודים 5, 7 ו-9):{" "}
              <span className="font-medium text-slate-800">{signature}</span>. זו הקלדה של
              השם ומספר הזיהוי בלבד, ולא חתימה דיגיטלית מאומתת. התאריכים נשארים ריקים, ושינוי
              בטיוטה מבטל את האישור.
            </>
          ) : (
            "חתימה טקסטואלית אפשרית רק כשהשם המלא ומספר הזיהוי של התובע/ת הראשון/ה מולאו."
          )}
        </span>
      </label>
      {error && (
        <p role="alert" className="text-xs text-red-700">
          {error}
        </p>
      )}
    </div>
  );
}

/** The first plaintiff's name and ID, as the backend writes them (it checks them again). */
function signatureText(claim: ClaimDraft): string | null {
  const plaintiff = claim.plaintiffs[0];
  const parts = [plaintiff.first_name, plaintiff.last_name, plaintiff.id_number].map((p) => p.trim());
  const labels: Record<string, string> = { id_card: "ת״ז", passport: "דרכון" };
  const label = plaintiff.id_type ? labels[plaintiff.id_type] : undefined;
  if (!label || parts.some((part) => !part || part.includes("["))) return null;
  return `${parts[0]} ${parts[1]}, ${label} ${parts[2]}`;
}
