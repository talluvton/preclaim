"use client";

interface Props {
  notice: string;
  onContinue: () => void;
  onUpdate: () => void;
}

/** The backend's over-cap notice with its two options. The amount is never changed here. */
export function CapNotice({ notice, onContinue, onUpdate }: Props) {
  return (
    <div role="alert" className="border-t border-amber-200 bg-amber-50 px-4 py-3 sm:px-6">
      <div className="mx-auto max-w-3xl">
        <p className="text-sm font-semibold text-amber-900">סכום התביעה גבוה מהתקרה</p>
        <p className="mt-1 text-sm leading-6 text-amber-900">{notice}</p>
        <div className="mt-3 flex flex-wrap gap-2">
          <button
            type="button"
            onClick={onUpdate}
            className="rounded-lg bg-navy-800 px-4 py-2 text-sm font-medium text-white hover:bg-navy-900"
          >
            עדכון הסכום
          </button>
          <button
            type="button"
            onClick={onContinue}
            className="rounded-lg border border-amber-300 bg-white px-4 py-2 text-sm font-medium text-amber-900 hover:bg-amber-100"
          >
            המשך עם הסכום הנוכחי
          </button>
        </div>
      </div>
    </div>
  );
}
