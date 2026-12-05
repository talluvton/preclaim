import { useState } from "react";

import { ClaimEditor } from "@/components/ClaimEditor";
import { ClaimPreview } from "@/components/ClaimPreview";
import { DocumentDownload } from "@/components/DocumentDownload";
import { DraftStatus } from "@/components/DraftStatus";
import type {
  ClaimDraft,
  DraftCheck,
  DraftIssue,
  DraftResponse,
  ExportRequest,
} from "@/types/documents";

interface Props {
  result: DraftResponse | null;
  claim: ClaimDraft | null; // the latest text, including the user's edits
  claimAmount: string | null; // the amount the draft was created with (not a draft field)
  amountNote: string | null; // the conversation's amount now differs from the draft's
  exportRequest: ExportRequest | null; // what the PDF export sends
  onDownloadPdf: (request: ExportRequest) => Promise<string | null>;
  busy: boolean; // any operation is running
  exporting: boolean;
  check: DraftCheck | null;
  reviewIssues: DraftIssue[] | null; // AI review of the current text; null if none is current
  checkError: string | null; // why the last quality check of the current text did not complete
  outdated: boolean;
  labels: string[]; // warning labels carried into the exports
  drafting: boolean;
  checking: boolean;
  onChange: (next: ClaimDraft) => void;
  onQualityCheck: () => void;
}

/** The draft tab: status and checks, editing or preview, and export. */
export function DraftView(props: Props) {
  const { result, claim, drafting } = props;
  const [mode, setMode] = useState<"preview" | "edit">("preview");

  if (drafting) {
    return (
      <div className="flex flex-1 items-center justify-center px-4 py-12" aria-live="polite">
        <p className="inline-flex items-center gap-2 text-sm text-slate-600">
          <span className="size-2 animate-pulse rounded-full bg-navy-700" />
          מכין את הטיוטה ובודק את איכותה. הפעולה עשויה להימשך כדקה או שתיים...
        </p>
      </div>
    );
  }
  if (!result || !claim) return null;

  return (
    <div className="flex-1 overflow-y-auto px-4 py-6 sm:px-6">
      <div className="mx-auto flex max-w-4xl flex-col gap-3">
        <DraftStatus
          overCap={result.check.over_cap}
          check={props.check}
          reviewIssues={props.reviewIssues}
          checkError={props.checkError}
          outdated={props.outdated}
          amountNote={props.amountNote}
          checking={props.checking}
          busy={props.busy}
          onQualityCheck={props.onQualityCheck}
        />

        <div className="mt-2 flex flex-wrap items-center justify-between gap-3">
          <div role="group" aria-label="מצב תצוגה" className="flex rounded-lg border border-slate-300 bg-white p-0.5">
            {(
              [
                ["preview", "תצוגה מקדימה"],
                ["edit", "עריכת הטיוטה"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                aria-pressed={mode === key}
                onClick={() => setMode(key)}
                className={
                  "rounded-md px-3 py-1.5 text-sm font-medium " +
                  (mode === key ? "bg-navy-800 text-white" : "text-slate-600 hover:text-slate-900")
                }
              >
                {label}
              </button>
            ))}
          </div>
          {props.exportRequest && (
            <DocumentDownload
              request={props.exportRequest}
              labels={props.labels}
              onDownloadPdf={props.onDownloadPdf}
              busy={props.busy}
              exporting={props.exporting}
            />
          )}
        </div>

        {mode === "edit" ? (
          <ClaimEditor claim={claim} claimAmount={props.claimAmount} onChange={props.onChange} />
        ) : (
          <ClaimPreview claim={claim} claimAmount={props.claimAmount} />
        )}
      </div>
    </div>
  );
}
