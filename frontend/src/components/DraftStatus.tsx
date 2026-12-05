import { SECTION_TITLES, type DraftCheck, type DraftIssue } from "@/types/documents";

interface Props {
  overCap: boolean; // the amount exceeds the cap and the user chose to continue
  check: DraftCheck | null; // deterministic checks of the current text; null when not current
  reviewIssues: DraftIssue[] | null; // AI review of the current text; null when not current
  checkError: string | null; // why the last quality check of the current text did not complete
  outdated: boolean; // the conversation continued after generation
  amountNote: string | null; // the claim amount changed in the conversation after generation
  checking: boolean;
  busy: boolean; // another operation is running
  onQualityCheck: () => void;
}

/**
 * Draft status above the document. The deterministic checks and the AI review stay
 * separate internally but are shown as one quality check; the overall result counts as
 * clean only when both completed for the current text and conversation.
 */
export function DraftStatus({
  overCap,
  check,
  reviewIssues,
  checkError,
  outdated,
  amountNote,
  checking,
  busy,
  onQualityCheck,
}: Props) {
  return (
    <div className="flex flex-col gap-3">
      {outdated && (
        <Notice tone="amber" title="הטיוטה אינה עדכנית">
          השיחה המשיכה אחרי יצירת הטיוטה, ולכן ייתכן שהיא אינה משקפת את המידע העדכני. אפשר ליצור
          אותה מחדש.
          {amountNote && <p className="mt-1 font-medium">{amountNote}</p>}
        </Notice>
      )}

      <QualityCheck
        overCap={overCap}
        check={check}
        reviewIssues={reviewIssues}
        checkError={checkError}
        checking={checking}
        busy={busy}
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
  busy,
  onQualityCheck,
}: Omit<Props, "outdated" | "amountNote">) {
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
          disabled={busy}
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
            // Inline text with real spaces, so the label, the section and the message stay
            // apart when the text is copied or read aloud, not only on screen.
            <li key={index}>
              <span
                className={
                  "me-1 inline-block rounded px-1.5 text-xs font-medium " +
                  (issue.severity === "blocking"
                    ? "bg-red-100 text-red-800"
                    : "bg-slate-100 text-slate-700")
                }
              >
                {issue.severity === "blocking" ? "חשוב" : "לבדיקה"}
              </span>{" "}
              {issue.section !== "general" && (
                <span className="font-medium">{SECTION_TITLES[issue.section]}: </span>
              )}
              {issue.message}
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
