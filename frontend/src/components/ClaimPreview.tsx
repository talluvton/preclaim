import { claimOutline } from "@/lib/claimOutline";
import { DOCUMENT_TITLE, type ClaimDraft } from "@/types/documents";

interface Props {
  claim: ClaimDraft;
  claimAmount: string | null; // the validated amount; the draft has no amount field
}

/** The formatted statement of claim, in the order of the official form. */
export function ClaimPreview({ claim, claimAmount }: Props) {
  return (
    <article
      dir="rtl"
      className="rounded-xl border border-slate-200 bg-white px-5 py-7 text-start text-[15px] leading-7 text-slate-900 shadow-sm sm:px-8"
    >
      <h2 className="whitespace-pre-wrap text-center text-xl font-bold leading-8">
        {DOCUMENT_TITLE}
      </h2>
      {claimOutline(claim, claimAmount).map((section) => (
        <section key={section.title} className="mt-5">
          <h3 className="mb-1.5 text-base font-bold text-navy-900">{section.title}</h3>
          {section.rows && (
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-0.5">
              {section.rows.map(([label, value], index) => (
                <div key={index} className="contents">
                  <dt className="text-slate-500">{label}</dt>
                  <dd className="whitespace-pre-wrap">
                    <WithPlaceholders text={value} />
                  </dd>
                </div>
              ))}
            </dl>
          )}
          {section.items &&
            (section.items.length > 0 ? (
              <ol start={section.start} className="list-decimal space-y-1.5 ps-6">
                {section.items.map((item, index) => (
                  <li key={index} className="whitespace-pre-wrap">
                    <WithPlaceholders text={item} />
                  </li>
                ))}
              </ol>
            ) : (
              <p className="text-slate-500">{section.empty}</p>
            ))}
        </section>
      ))}
    </article>
  );
}

/** Highlights [להשלים: …] placeholders and missing required details without changing the text. */
function WithPlaceholders({ text }: { text: string }) {
  return text.split(/(\[להשלים:?[^\]]*\]|^לא צוין$)/).map((part, index) =>
    index % 2 === 1 ? (
      <mark key={index} className="rounded bg-amber-100 px-0.5 text-amber-900">
        {part}
      </mark>
    ) : (
      part
    ),
  );
}
