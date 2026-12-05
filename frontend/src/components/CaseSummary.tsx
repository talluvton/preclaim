import { formatDate, formatIls } from "@/lib/format";
import type { CapInfo } from "@/types/chat";

interface Props {
  claimAmount: string | null;
  cap: CapInfo | null;
  capAcknowledged: boolean;
  ready: boolean;
  hasConversation: boolean;
  hasDraft: boolean;
  draftOutdated: boolean;
  busy: boolean;
  onDraft: (incomplete: boolean) => void;
  onReset: () => void;
}

/** The recorded claim amount, cap status, readiness and the draft actions. */
export function CaseSummary({
  claimAmount,
  cap,
  capAcknowledged,
  ready,
  hasConversation,
  hasDraft,
  draftOutdated,
  busy,
  onDraft,
  onReset,
}: Props) {
  // The backend also refuses a draft while an over-cap amount is not acknowledged.
  const capPending = cap?.status === "exceeds" && !capAcknowledged;
  return (
    <aside className="border-b border-slate-200 bg-white px-4 py-3 lg:rounded-xl lg:border lg:p-5 lg:shadow-sm">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-sm font-semibold text-slate-900">פרטי התביעה</h2>
        <button
          type="button"
          onClick={onReset}
          disabled={busy}
          className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
        >
          תביעה חדשה
        </button>
      </div>

      <dl className="mt-3 grid grid-cols-2 gap-3 text-sm lg:mt-5 lg:grid-cols-1 lg:gap-4">
        <div>
          <dt className="text-xs text-slate-500">סכום התביעה</dt>
          <dd className="mt-0.5 font-semibold text-slate-900">
            {claimAmount ? formatIls(claimAmount) : <span className="font-normal text-slate-400">טרם נקבע</span>}
          </dd>
          {cap?.status === "exceeds" && (
            <dd className="mt-1 text-xs text-amber-700">
              {capAcknowledged
                ? "מעל התקרה. הטיוטה תסומן באזהרה."
                : `מעל התקרה ב-${formatIls(cap.excess ?? "0")}`}
            </dd>
          )}
        </div>

        <div>
          <dt className="text-xs text-slate-500">סטטוס</dt>
          <dd className="mt-0.5">
            {hasDraft && draftOutdated ? (
              <span className="inline-flex items-center gap-1.5 font-medium text-amber-700">
                <span className="size-2 rounded-full bg-amber-500" />
                הטיוטה אינה עדכנית
              </span>
            ) : hasDraft ? (
              <span className="inline-flex items-center gap-1.5 font-medium text-emerald-700">
                <span className="size-2 rounded-full bg-emerald-600" />
                טיוטה נוצרה
              </span>
            ) : ready ? (
              <span className="inline-flex items-center gap-1.5 font-medium text-emerald-700">
                <span className="size-2 rounded-full bg-emerald-600" />
                מוכן לטיוטה
              </span>
            ) : (
              <span className="inline-flex items-center gap-1.5 text-slate-700">
                <span className="size-2 rounded-full bg-slate-300" />
                איסוף מידע
              </span>
            )}
          </dd>
        </div>

        {cap && (
          <div className="hidden lg:block">
            <dt className="text-xs text-slate-500">תקרת תביעות קטנות</dt>
            <dd className="mt-0.5 text-slate-700">
              {formatIls(cap.cap_amount)}
              <span className="text-xs text-slate-400"> (מיום {formatDate(cap.effective_from)})</span>
            </dd>
          </div>
        )}
      </dl>

      {hasConversation && (
        <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-slate-100 pt-3 lg:mt-4 lg:flex-col lg:items-stretch lg:pt-4">
          {ready ? (
            <button
              type="button"
              disabled={busy || capPending}
              onClick={() => onDraft(false)}
              className="rounded-lg bg-navy-800 px-4 py-2 text-sm font-medium text-white hover:bg-navy-900 disabled:cursor-not-allowed disabled:bg-slate-300"
            >
              {hasDraft ? "יצירת הטיוטה מחדש" : "יצירת טיוטה"}
            </button>
          ) : (
            <button
              type="button"
              disabled={busy || capPending}
              onClick={() => {
                const confirmed = window.confirm(
                  "ליצור טיוטה חלקית? מידע שעדיין חסר יסומן בטיוטה להשלמה, והטיוטה תסומן כחלקית.",
                );
                if (confirmed) onDraft(true);
              }}
              className="text-sm font-medium text-navy-700 underline-offset-4 hover:underline disabled:cursor-not-allowed disabled:text-slate-400 disabled:no-underline"
            >
              {hasDraft ? "יצירת טיוטה חלקית מחדש" : "יצירת טיוטה חלקית"}
            </button>
          )}
          {capPending && (
            <p className="text-xs text-amber-700">
              לפני יצירת טיוטה יש לעדכן את הסכום או לאשר המשך עם הסכום הנוכחי.
            </p>
          )}
        </div>
      )}
    </aside>
  );
}
