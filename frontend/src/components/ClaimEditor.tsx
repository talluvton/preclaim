"use client";

import { DOCUMENT_TITLE, SECTIONS, type ClaimDraft, type SectionKey } from "@/types/documents";

interface Props {
  claim: ClaimDraft;
  onChange: (key: SectionKey, value: string) => void;
}

/** One plain text field per section, in the fixed order. The title is fixed, not editable. */
export function ClaimEditor({ claim, onChange }: Props) {
  return (
    <div className="flex flex-col gap-5 rounded-xl border border-slate-200 bg-white px-5 py-6 shadow-sm sm:px-8">
      <p className="whitespace-pre-wrap text-center text-lg font-bold leading-7 text-slate-900">
        {DOCUMENT_TITLE}
      </p>
      {SECTIONS.slice(1).map(({ key, title }) => (
        <div key={key}>
          <label htmlFor={`section-${key}`} className="mb-1.5 block text-sm font-bold text-navy-900">
            {title}
          </label>
          <textarea
            id={`section-${key}`}
            dir="rtl"
            value={claim[key]}
            rows={Math.max(4, claim[key].split("\n").length + 1)}
            onChange={(event) => onChange(key, event.target.value)}
            className="w-full resize-y rounded-lg border border-slate-300 px-3 py-2 text-start text-[15px] leading-7 text-slate-900 focus:border-navy-700 focus:outline-none focus:ring-2 focus:ring-navy-700/15"
          />
        </div>
      ))}
      <p className="text-xs text-slate-500">
        מידע חסר מסומן בצורה [להשלים: …]. אפשר להחליף אותו בפרטים הנכונים.
      </p>
    </div>
  );
}
