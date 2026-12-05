import { claimOutline, type OutlineSection } from "@/lib/claimOutline";
import { DOCUMENT_TITLE, type ClaimDraft } from "@/types/documents";

interface Props {
  claim: ClaimDraft;
  claimAmount: string | null; // the amount the draft was created with; not a draft field
}

const GROUP_TITLES = { plaintiffs: "התובעים", defendants: "הנתבעים" };

/** The formatted statement of claim, in the order of the official form. Each party is a
 * card, two side by side where there is room; the rest are sections of rows or lists. */
export function ClaimPreview({ claim, claimAmount }: Props) {
  const sections = claimOutline(claim, claimAmount);
  const groups = (["plaintiffs", "defendants"] as const).map((group) => ({
    group,
    parties: sections.filter((section) => section.group === group),
  }));

  return (
    <article
      dir="rtl"
      className="rounded-xl border border-slate-200 bg-white px-5 py-7 text-start text-[15px] leading-7 text-slate-900 shadow-sm sm:px-8"
    >
      <h2 className="whitespace-pre-wrap text-center text-xl font-bold leading-8">
        {DOCUMENT_TITLE}
      </h2>
      {groups.map(({ group, parties }) => (
        <section key={group} className="mt-5">
          <h3 className="mb-2 text-base font-bold text-navy-900">{GROUP_TITLES[group]}</h3>
          <div className="grid gap-3 sm:grid-cols-2">
            {parties.map((party) => (
              <section
                key={party.title}
                aria-label={party.title}
                className="rounded-lg border border-slate-200 bg-slate-50/60 px-4 py-3"
              >
                <h4 className="mb-1 text-sm font-bold text-navy-800">{party.title}</h4>
                <Rows rows={party.rows ?? []} />
              </section>
            ))}
          </div>
        </section>
      ))}
      {sections
        .filter((section) => !section.group)
        .map((section) => (
          <section key={section.title} className="mt-5">
            <h3 className="mb-1.5 text-base font-bold text-navy-900">{section.title}</h3>
            {section.rows && <Rows rows={section.rows} />}
            {section.items && <Items section={section} />}
          </section>
        ))}
    </article>
  );
}

function Rows({ rows }: { rows: [string, string][] }) {
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-0.5">
      {rows.map(([label, value], index) => (
        <div key={index} className="contents">
          <dt className="text-slate-500">{label}</dt>
          <dd className="whitespace-pre-wrap break-words">
            <WithPlaceholders text={value} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

function Items({ section }: { section: OutlineSection }) {
  const items = section.items ?? [];
  if (items.length === 0) return <p className="text-slate-500">{section.empty}</p>;
  return (
    <ol start={section.start} className="list-decimal space-y-2 ps-6">
      {items.map((item, index) => (
        // Line breaks inside a paragraph (for example the parts of the requested relief)
        // are kept, as in the PDF.
        <li key={index} className="whitespace-pre-line">
          <WithPlaceholders text={item} />
        </li>
      ))}
    </ol>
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
