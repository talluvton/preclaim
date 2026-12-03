"use client";

import { downloadText, toMarkdown } from "@/lib/markdown";
import type { ClaimDraft } from "@/types/documents";

interface Props {
  claim: ClaimDraft;
  labels: string[];
}

/**
 * Export of the latest edits. PDF uses the browser's print dialog ("Save as PDF"),
 * which renders Hebrew and mixed RTL text correctly; see the print styles in globals.css.
 */
export function DocumentDownload({ claim, labels }: Props) {
  const buttonClass =
    "rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50";
  return (
    <div className="flex flex-wrap gap-2">
      <button
        type="button"
        className={buttonClass}
        onClick={() =>
          downloadText(toMarkdown(claim, labels), "טיוטת-כתב-תביעה.md", "text/markdown")
        }
      >
        הורדה כקובץ Markdown
      </button>
      <button type="button" className={buttonClass} onClick={() => window.print()}>
        שמירה כ-PDF / הדפסה
      </button>
    </div>
  );
}
