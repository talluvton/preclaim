"use client";

import { formatDate, formatIls } from "@/lib/format";
import type { CapInfo } from "@/types/chat";

interface Props {
  claimAmount: string | null;
  cap: CapInfo | null;
  capAcknowledged: boolean;
  ready: boolean;
  onReset: () => void;
}

/** The recorded claim amount, cap status and readiness. Later milestones add the draft here. */
export function CaseSummary({ claimAmount, cap, capAcknowledged, ready, onReset }: Props) {
  return (
    <aside className="border-b border-slate-200 bg-white px-4 py-3 lg:rounded-xl lg:border lg:p-5 lg:shadow-sm">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-sm font-semibold text-slate-900">פרטי התביעה</h2>
        <button
          type="button"
          onClick={onReset}
          className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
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
            {ready ? (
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

      {ready && (
        <div className="mt-4 hidden border-t border-slate-100 pt-4 lg:block">
          <button
            type="button"
            disabled
            className="w-full cursor-not-allowed rounded-lg bg-slate-200 px-4 py-2 text-sm font-medium text-slate-500"
          >
            יצירת טיוטה
          </button>
          <p className="mt-2 text-xs text-slate-500">יצירת הטיוטה תהיה זמינה בקרוב.</p>
        </div>
      )}
    </aside>
  );
}
