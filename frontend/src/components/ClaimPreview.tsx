import { DOCUMENT_TITLE, SECTIONS, type ClaimDraft } from "@/types/documents";

interface Props {
  claim: ClaimDraft;
  labels?: string[]; // warnings shown above the document (e.g. in the printed copy)
}

/** The formatted statement of claim. Used on screen and for printing to PDF. */
export function ClaimPreview({ claim, labels = [] }: Props) {
  return (
    <article
      dir="rtl"
      className="rounded-xl border border-slate-200 bg-white px-5 py-7 text-start text-[15px] leading-7 text-slate-900 shadow-sm sm:px-8 print:rounded-none print:border-0 print:p-0 print:text-[12pt] print:shadow-none"
    >
      {labels.length > 0 && (
        <ul className="mb-6 list-disc rounded-lg border border-amber-300 bg-amber-50 py-2 pe-4 ps-8 text-sm text-amber-900 print:break-inside-avoid">
          {labels.map((label) => (
            <li key={label}>{label}</li>
          ))}
        </ul>
      )}
      <h2 className="whitespace-pre-wrap text-center text-xl font-bold leading-8">
        {DOCUMENT_TITLE}
      </h2>
      {SECTIONS.slice(1).map(({ key, title }) => (
        <section key={key} className="mt-5">
          <h3 className="mb-1.5 text-base font-bold text-navy-900 print:break-after-avoid">
            {title}
          </h3>
          {/* Blank lines separate paragraphs; render them with a small gap instead. */}
          {claim[key].split(/\n\s*\n/).map((paragraph, index) => (
            <p key={index} className="mb-1.5 whitespace-pre-wrap last:mb-0">
              <WithPlaceholders text={paragraph} />
            </p>
          ))}
        </section>
      ))}
    </article>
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
