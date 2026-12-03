"use client";

import { SECTIONS, type DraftCheck, type DraftIssue, type DraftResponse } from "@/types/documents";

interface Props {
  result: DraftResponse;
  check: DraftCheck | null; // deterministic checks of the current text; null when not current
  reviewIssues: DraftIssue[] | null; // AI review of the current text; null when not current
  checkError: string | null; // why the last quality check of the current text did not complete
  outdated: boolean; // the conversation continued after generation
  checking: boolean;
  onQualityCheck: () => void;
}

const SECTION_TITLES: Record<string, string> = Object.fromEntries(
  SECTIONS.map(({ key, title }) => [key, title]),
);

/**
 * Draft status above the document. The deterministic checks and the AI review stay
 * separate internally but are shown as one quality check; the overall result counts as
 * clean only when both completed for the current text and conversation.
 */
export function DraftStatus({
  result,
  check,
  reviewIssues,
  checkError,
  outdated,
  checking,
  onQualityCheck,
}: Props) {
  return (
    <div className="flex flex-col gap-3">
      {outdated && (
        <Notice tone="amber" title="הטיוטה אינה עדכנית">
          השיחה המשיכה אחרי יצירת הטיוטה, ולכן ייתכן שהיא אינה משקפת את המידע העדכני. אפשר ליצור
          אותה מחדש.
        </Notice>
      )}

      <QualityCheck
        overCap={result.check.over_cap}
        check={check}
        reviewIssues={reviewIssues}
        checkError={checkError}
        checking={checking}
        onQualityCheck={onQualityCheck}
      />

      <p className="text-xs text-slate-500">
        טיוטה לעריכה בלבד, ואינה מהווה ייעוץ משפטי. בדיקת האיכות אינה אישור משפטי.
      </p>
    </div>
  );
}

/**
 * The overall condition of the current draft: cap status, missing details and the
 * findings of both checks, in one panel with one colour.
 */
function QualityCheck({
  overCap,
  check,
  reviewIssues,
  checkError,
  checking,
  onQualityCheck,
}: Omit<Props, "result" | "outdated"> & { overCap: boolean }) {
  const issues = [...(check?.issues ?? []), ...(reviewIssues ?? [])].sort(
    (a, b) => Number(b.severity === "blocking") - Number(a.severity === "blocking"),
  );
  const blocking = issues.some((issue) => issue.severity === "blocking");
  const complete = check !== null && reviewIssues !== null; // both checks are current
  const incomplete = check !== null && !check.complete; // known only from a current check

  let tone: keyof typeof TONES = "neutral";
  let status: string;
  if (checking) {
    status = "הבדיקה מתבצעת. הפעולה עשויה להימשך כחצי דקה.";
  } else if (checkError) {
    tone = "red";
    status = `הבדיקה לא הושלמה. ${checkError}`;
  } else if (blocking) {
    tone = "red";
    status = "נמצאו נושאים שיש לטפל בהם.";
  } else if (!complete) {
    status = "הבדיקה עוד לא בוצעה על הגרסה הנוכחית של הטיוטה.";
  } else if (incomplete || overCap || issues.length > 0) {
    tone = "amber";
    status = "יש נושאים לתשומת לב.";
  } else {
    tone = "green";
    status = "לא נמצאו בעיות.";
  }

  return (
    <div className={`rounded-lg border px-4 py-3 text-sm leading-6 ${TONES[tone]}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-semibold">בדיקת איכות הטיוטה</p>
        {/* Checks the current text against the conversation; never changes the draft. */}
        <button
          type="button"
          onClick={onQualityCheck}
          disabled={checking}
          className="rounded-lg bg-navy-800 px-3 py-1.5 text-sm font-medium text-white hover:bg-navy-900 disabled:cursor-not-allowed disabled:bg-slate-300"
        >
          {checking ? "הבדיקה מתבצעת..." : "בדיקת איכות הטיוטה"}
        </button>
      </div>
      <p className="mt-1" aria-live="polite">
        {status}
      </p>
      {overCap && (
        <p className="mt-2">
          <span className="font-medium">סכום התביעה עולה על התקרה: </span>
          הסכום גבוה מתקרת התביעות הקטנות, ונבחר להמשיך עם הסכום הנוכחי.
        </p>
      )}
      {incomplete && (
        <div className="mt-2">
          <p className="font-medium">פרטים להשלמה:</p>
          {check.missing.length > 0 ? (
            <ul className="list-disc ps-5">
              {check.missing.map((item, index) => (
                <li key={index}>{item || "פרט חסר"}</li>
              ))}
            </ul>
          ) : (
            <p>יש להשלים את הפרטים המסומנים בטיוטה.</p>
          )}
        </div>
      )}
      {!checking && issues.length > 0 && (
        <ul className="mt-2 flex flex-col gap-1.5">
          {issues.map((issue, index) => (
            <li key={index} className="flex gap-2">
              <span
                className={
                  "mt-1 h-fit shrink-0 rounded px-1.5 text-xs font-medium " +
                  (issue.severity === "blocking"
                    ? "bg-red-100 text-red-800"
                    : "bg-slate-100 text-slate-700")
                }
              >
                {issue.severity === "blocking" ? "חשוב" : "לבדיקה"}
              </span>
              <span>
                {issue.section !== "general" && (
                  <span className="font-medium">{SECTION_TITLES[issue.section]}: </span>
                )}
                {issue.message}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

const TONES = {
  neutral: "border-slate-200 bg-white text-slate-700",
  amber: "border-amber-200 bg-amber-50 text-amber-900",
  green: "border-emerald-200 bg-emerald-50 text-emerald-900",
  red: "border-red-200 bg-red-50 text-red-900",
};

function Notice({
  tone,
  title,
  children,
}: {
  tone: keyof typeof TONES;
  title: string;
  children: React.ReactNode;
}) {
  return (
    <div className={`rounded-lg border px-4 py-3 text-sm leading-6 ${TONES[tone]}`}>
      <p className="font-semibold">{title}</p>
      <div className="mt-1">{children}</div>
    </div>
  );
}
