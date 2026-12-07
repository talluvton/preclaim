import type { ReactNode } from "react";

import { formatIls } from "@/lib/format";
import {
  COURT_BASIS_LABELS,
  DEMAND_LABELS,
  DOCUMENT_TITLE,
  HEARING_LABELS,
  ID_TYPE_LABELS,
  ID_TYPES,
  KIND_LABELS,
  NARRATIVE_TITLES,
  emptyParty,
  type AdditionalDemand,
  type ClaimDraft,
  type CourtBasis,
  type HearingPreference,
  type IdType,
  type NarrativeKey,
  type Party,
  type PartyKind,
} from "@/types/documents";

interface Props {
  claim: ClaimDraft;
  claimAmount: string | null;
  onChange: (next: ClaimDraft) => void;
}

const MAX_PARTIES = 10; // as the backend allows
const inputClass =
  "w-full rounded-lg border border-slate-300 px-3 py-2 text-start text-[15px] text-slate-900 focus:border-navy-700 focus:outline-none focus:ring-2 focus:ring-navy-700/15";

/** The draft's fields in the order of the official form. The title is fixed. */
export function ClaimEditor({ claim, claimAmount, onChange }: Props) {
  const set = <K extends keyof ClaimDraft>(key: K, value: ClaimDraft[K]) =>
    onChange({ ...claim, [key]: value });

  return (
    <div className="flex flex-col gap-6 rounded-xl border border-slate-200 bg-white px-5 py-6 shadow-sm sm:px-8">
      <p className="whitespace-pre-wrap text-center text-lg font-bold leading-7 text-slate-900">
        {DOCUMENT_TITLE}
      </p>

      <PartyList
        role="plaintiffs"
        parties={claim.plaintiffs}
        onChange={(next) => set("plaintiffs", next)}
      />
      <PartyList
        role="defendants"
        parties={claim.defendants}
        onChange={(next) => set("defendants", next)}
      />

      <Group title="סכום התביעה">
        <p className="text-[15px] text-slate-900">
          {claimAmount ? formatIls(claimAmount) : "טרם נקבע"}{" "}
          <span className="text-xs text-slate-500">
            (נקבע ביצירת הטיוטה; שינוי בסכום נעשה בשיחה וביצירת טיוטה חדשה)
          </span>
        </p>
        <fieldset className="mt-3">
          <legend className="mb-1 text-sm text-slate-600">דרישה נוספת מהנתבע (רשות)</legend>
          <div className="flex flex-wrap gap-4">
            {([null, "replace", "repair", "cancel"] as (AdditionalDemand | null)[]).map((value) => (
              <label key={value ?? "none"} className="inline-flex items-center gap-1.5 text-sm">
                <input
                  type="radio"
                  name="additional_demand"
                  checked={claim.additional_demand === value}
                  onChange={() => set("additional_demand", value)}
                />
                {value ? DEMAND_LABELS[value] : "ללא"}
              </label>
            ))}
          </div>
        </fieldset>
      </Group>

      <Group title="נימוקי התביעה" hint="כל פסקה, מופרדת בשורה ריקה, היא נימוק ממוספר בטופס. המספור נוסף אוטומטית, ואין צורך להקליד אותו.">
        {(Object.keys(NARRATIVE_TITLES) as NarrativeKey[]).map((key) => (
          <TextArea
            key={key}
            label={NARRATIVE_TITLES[key]}
            value={claim[key]}
            onChange={(value) => set(key, value)}
          />
        ))}
      </Group>

      <Group title="מסמכים ועדים" hint="מסמך אחד או עד אחד בכל שורה.">
        <TextArea label="רשימת מסמכים" value={claim.appendices} onChange={(v) => set("appendices", v)} />
        <TextArea label="רשימת עדים" value={claim.witnesses} onChange={(v) => set("witnesses", v)} />
      </Group>

      <Group title="שאלות נוספות">
        <Field
          label={
            claim.plaintiffs.length > 1
              ? "כמה תביעות קטנות הגיש/ה התובע/ת הראשון/ה בשנה האחרונה?"
              : "כמה תביעות קטנות הוגשו בשנה האחרונה?"
          }
        >
          <input
            type="number"
            min={0}
            max={999}
            value={claim.claims_last_year ?? ""}
            onChange={(e) =>
              set("claims_last_year", e.target.value === "" ? null : Math.max(0, Math.trunc(Number(e.target.value))))
            }
            className={`${inputClass} max-w-32`}
          />
        </Field>
      </Group>

      <Group title="בחירת בית המשפט">
        <Field label="הבסיס לבחירה">
          <select
            value={claim.court_basis ?? ""}
            onChange={(e) => set("court_basis", (e.target.value || null) as CourtBasis | null)}
            className={inputClass}
          >
            <option value="">לא נבחר</option>
            {Object.entries(COURT_BASIS_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </Field>
        <TextInput
          label="היישוב שעליו התבססה הבחירה"
          value={claim.court_locality}
          onChange={(v) => set("court_locality", v)}
        />
        <TextInput label="בית המשפט" value={claim.court} onChange={(v) => set("court", v)} />
      </Group>

      <Group title="אופן ניהול המשפט (רשות)">
        <div className="flex flex-col gap-1.5">
          {(Object.keys(HEARING_LABELS) as HearingPreference[]).map((value) => (
            <label key={value} className="inline-flex items-center gap-1.5 text-sm">
              <input
                type="checkbox"
                checked={claim.hearing_preferences.includes(value)}
                onChange={(e) =>
                  set(
                    "hearing_preferences",
                    e.target.checked
                      ? [...claim.hearing_preferences, value]
                      : claim.hearing_preferences.filter((p) => p !== value),
                  )
                }
              />
              {HEARING_LABELS[value]}
            </label>
          ))}
        </div>
        <TextArea
          label="פירוט ההעדפה"
          value={claim.hearing_reason}
          onChange={(v) => set("hearing_reason", v)}
        />
      </Group>

      <p className="text-xs text-slate-500">
        מידע חסר מסומן בצורה [להשלים: …]. אפשר להחליף אותו בפרטים הנכונים. חתימות ותאריכים
        ממולאים בטופס עצמו לפני ההגשה.
      </p>
    </div>
  );
}

function PartyList({
  role,
  parties,
  onChange,
}: {
  role: "plaintiffs" | "defendants";
  parties: Party[];
  onChange: (next: Party[]) => void;
}) {
  const noun = role === "plaintiffs" ? "התובע/ת" : "הנתבע/ת";
  return (
    <Group title={role === "plaintiffs" ? "פרטי התובעים" : "פרטי הנתבעים"}>
      {parties.map((party, index) => (
        <div key={index} className="rounded-lg border border-slate-200 p-4">
          <div className="mb-3 flex items-center justify-between">
            <p className="text-sm font-bold text-slate-800">
              {parties.length > 1 ? `${noun} ${index + 1}` : noun}
            </p>
            {parties.length > 1 && (
              <button
                type="button"
                onClick={() => onChange(parties.filter((_, i) => i !== index))}
                className="text-xs text-red-700 hover:underline"
              >
                הסרה
              </button>
            )}
          </div>
          <PartyFields
            party={party}
            defendant={role === "defendants"}
            onChange={(next) => onChange(parties.map((p, i) => (i === index ? next : p)))}
          />
        </div>
      ))}
      {parties.length < MAX_PARTIES && (
        <button
          type="button"
          onClick={() => onChange([...parties, emptyParty()])}
          className="self-start rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50"
        >
          הוספת {role === "plaintiffs" ? "תובע/ת" : "נתבע/ת"}
        </button>
      )}
    </Group>
  );
}

/** The fields of one party; plaintiffs are always individuals identified by ID or passport. */
function PartyFields({
  party,
  defendant,
  onChange,
}: {
  party: Party;
  defendant: boolean;
  onChange: (next: Party) => void;
}) {
  const set = <K extends keyof Party>(key: K, value: Party[K]) => onChange({ ...party, [key]: value });
  const idTypes = party.kind
    ? ID_TYPES[party.kind].filter((t) => defendant || t !== "business_number")
    : [];

  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {defendant && (
        <Field label="סוג הנתבע" wide>
          <select
            value={party.kind ?? ""}
            onChange={(e) => {
              const kind = (e.target.value || null) as PartyKind | null;
              onChange({ ...party, kind, id_type: null });
            }}
            className={inputClass}
          >
            <option value="">לא ידוע</option>
            {Object.entries(KIND_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </Field>
      )}
      {party.kind === "organization" || (party.kind === null && party.name) ? (
        <TextInput label="שם" value={party.name} onChange={(v) => set("name", v)} wide />
      ) : null}
      {party.kind !== "organization" && (
        <>
          <TextInput label="שם פרטי" value={party.first_name} onChange={(v) => set("first_name", v)} />
          <TextInput label="שם משפחה" value={party.last_name} onChange={(v) => set("last_name", v)} />
        </>
      )}
      {party.kind && (
        <Field label="סוג זיהוי">
          <select
            value={party.id_type ?? ""}
            onChange={(e) => set("id_type", (e.target.value || null) as IdType | null)}
            className={inputClass}
          >
            <option value="">לא ידוע</option>
            {idTypes.map((value) => (
              <option key={value} value={value}>
                {ID_TYPE_LABELS[value]}
              </option>
            ))}
          </select>
        </Field>
      )}
      <TextInput label="מספר זיהוי" value={party.id_number} onChange={(v) => set("id_number", v)} />
      <TextInput label="כתובת (רחוב ומספר)" value={party.street} onChange={(v) => set("street", v)} />
      {party.kind !== "organization" && (
        <TextInput label="מספר דירה" value={party.apartment} onChange={(v) => set("apartment", v)} />
      )}
      <TextInput label="יישוב" value={party.city} onChange={(v) => set("city", v)} />
      <TextInput label="טלפון" value={party.phone} onChange={(v) => set("phone", v)} />
      <TextInput label="כתובת דוא״ל" value={party.email} onChange={(v) => set("email", v)} />
      {party.kind !== "organization" && (
        <label className="inline-flex items-center gap-1.5 text-sm sm:col-span-2">
          <input type="checkbox" checked={party.minor} onChange={(e) => set("minor", e.target.checked)} />
          {defendant ? "הנתבע/ת קטין/ה" : "התובע/ת קטין/ה"}
        </label>
      )}
    </div>
  );
}

function Group({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <div>
        <h3 className="text-sm font-bold text-navy-900">{title}</h3>
        {hint && <p className="text-xs text-slate-500">{hint}</p>}
      </div>
      {children}
    </section>
  );
}

function Field({ label, wide, children }: { label: string; wide?: boolean; children: ReactNode }) {
  return (
    <label className={`flex flex-col gap-1 text-sm text-slate-600 ${wide ? "sm:col-span-2" : ""}`}>
      {label}
      {children}
    </label>
  );
}

function TextInput(props: { label: string; value: string; onChange: (v: string) => void; wide?: boolean }) {
  return (
    <Field label={props.label} wide={props.wide}>
      <input
        type="text"
        dir="rtl"
        value={props.value}
        onChange={(e) => props.onChange(e.target.value)}
        className={inputClass}
      />
    </Field>
  );
}

function TextArea(props: { label: string; value: string; onChange: (v: string) => void }) {
  return (
    <Field label={props.label} wide>
      <textarea
        dir="rtl"
        value={props.value}
        rows={Math.max(3, props.value.split("\n").length + 1)}
        onChange={(e) => props.onChange(e.target.value)}
        className={`${inputClass} resize-y leading-7`}
      />
    </Field>
  );
}
