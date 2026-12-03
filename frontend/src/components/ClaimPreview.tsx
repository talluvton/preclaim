"use client";

import { SECTIONS, type DraftIssue, type DraftResponse } from "@/types/documents";

interface Props {
  result: DraftResponse | null;
  drafting: boolean;
  outdated: boolean; // the conversation continued after this draft was created
}

const SECTION_TITLES: Record<string, string> = Object.fromEntries(
  SECTIONS.map(({ key, title }) => [key, title]),
);

/** The generated draft, its status labels and the quality check results (read-only). */
export function ClaimPreview({ result, drafting, outdated }: Props) {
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
  if (!result) return null;

  const { draft, check, review_issues: reviewIssues, passed } = result;
  const issues = [...check.issues, ...reviewIssues].sort(
    (a, b) => Number(b.severity === "blocking") - Number(a.severity === "blocking"),
  );

  return (
    <div className="flex-1 overflow-y-auto px-4 py-6 sm:px-6">
      <div className="mx-auto flex max-w-4xl flex-col gap-3">
        {outdated && (
          <Notice tone="amber" title="הטיוטה אינה עדכנית">
            השיחה המשיכה אחרי יצירת הטיוטה, ולכן ייתכן שהטיוטה אינה משקפת את המידע העדכני. אפשר
            ליצור אותה מחדש.
          </Notice>
        )}

        <Notice tone="neutral">
          טיוטה לעריכה בלבד, ואינה מהווה ייעוץ משפטי. בדיקות האיכות בודקות את הטיוטה מול השיחה, ואינן
          אישור משפטי.
        </Notice>

        {!check.complete && (
          <Notice tone="amber" title="טיוטה חלקית">
            {check.claim_amount ? "" : "סכום התביעה לא נקבע. "}
            יש להשלים את הפרטים המסומנים בטיוטה לפני שימוש בה.
            {check.missing.length > 0 && (
              <ul className="mt-2 list-disc ps-5">
                {check.missing.map((item, index) => (
                  <li key={index}>{item || "פרט חסר"}</li>
                ))}
              </ul>
            )}
          </Notice>
        )}

        {check.over_cap && (
          <Notice tone="amber" title="הסכום עולה על התקרה">
            סכום התביעה גבוה מתקרת התביעות הקטנות, ונבחר להמשיך עם הסכום הנוכחי.
          </Notice>
        )}

        <Notice
          tone={passed && issues.length === 0 ? "green" : passed ? "neutral" : "red"}
          title={
            issues.length === 0
              ? "בדיקת האיכות לא זיהתה בעיות"
              : passed
                ? "בדיקת איכות הטיוטה: נמצאו נושאים לתשומת לב"
                : "בדיקת איכות הטיוטה: נמצאו נושאים שלא נפתרו"
          }
        >
          {issues.length > 0 && <IssueList issues={issues} />}
        </Notice>

        <article
          dir="rtl"
          className="mt-2 rounded-xl border border-slate-200 bg-white px-5 py-7 text-start text-[15px] leading-7 text-slate-900 shadow-sm sm:px-8"
        >
          <h2 className="whitespace-pre-wrap text-center text-xl font-bold leading-8">
            <WithPlaceholders text={draft.title} />
          </h2>
          {SECTIONS.slice(1).map(({ key, title }) => (
            <section key={key} className="mt-5">
              <h3 className="mb-1.5 text-base font-bold text-navy-900">{title}</h3>
              {/* Blank lines separate paragraphs; render them with a small gap instead. */}
              {draft[key].split(/\n\s*\n/).map((paragraph, index) => (
                <p key={index} className="mb-1.5 whitespace-pre-wrap last:mb-0">
                  <WithPlaceholders text={paragraph} />
                </p>
              ))}
            </section>
          ))}
        </article>
      </div>
    </div>
  );
}

function IssueList({ issues }: { issues: DraftIssue[] }) {
  return (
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
  );
}

/** Highlights [להשלים: …] placeholders without changing the text. */
function WithPlaceholders({ text }: { text: string }) {
  return text.split(/(\[להשלים:[^\]]*\])/).map((part, index) =>
    index % 2 === 1 ? (
      <mark key={index} className="rounded bg-amber-100 px-0.5 text-amber-900">
        {part}
      </mark>
    ) : (
      part
    ),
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
  title?: string;
  children?: React.ReactNode;
}) {
  return (
    <div className={`rounded-lg border px-4 py-3 text-sm leading-6 ${TONES[tone]}`}>
      {title && <p className="font-semibold">{title}</p>}
      {children && <div className={title ? "mt-1" : ""}>{children}</div>}
    </div>
  );
}
