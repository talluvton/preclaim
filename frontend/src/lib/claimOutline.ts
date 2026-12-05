import { formatIls } from "@/lib/format";
import {
  COURT_BASIS_LABELS,
  DEMAND_LABELS,
  HEARING_LABELS,
  ID_TYPE_LABELS,
  KIND_LABELS,
  NARRATIVE_TITLES,
  type ClaimDraft,
  type NarrativeKey,
  type Party,
} from "@/types/documents";

/** One part of the document: labelled rows, and/or numbered items starting at `start`. */
export interface OutlineSection {
  title: string;
  group?: "plaintiffs" | "defendants"; // a party's details (the preview shows them as cards)
  rows?: [label: string, value: string][];
  items?: string[];
  start?: number;
  empty?: string; // shown when a list has no items
}

const NOT_GIVEN = "לא צוין";

/** The form has one claims-count field; with several plaintiffs it is the first one's
 * (an application convention, not a rule of the form). */
export function claimsCountLabel(claim: ClaimDraft): string {
  return claim.plaintiffs.length > 1
    ? "מספר התביעות הקטנות שהגיש/ה התובע/ת הראשון/ה בשנה האחרונה"
    : "מספר התביעות הקטנות שהוגשו בשנה האחרונה";
}

/**
 * The statement of claim in the order of the official form (טופס 114), shared by the
 * preview and the Markdown export so that both show the same information. The PDF
 * (backend/services/pdf_service.py) fills the same fields into the form itself. The claim
 * amount is the validated amount, not draft text. Required details that are empty show
 * "לא צוין"; empty optional details are left out.
 */
export function claimOutline(claim: ClaimDraft, claimAmount: string | null): OutlineSection[] {
  const sections: OutlineSection[] = [];
  const many = (list: Party[]) => list.length > 1;

  claim.plaintiffs.forEach((party, i) =>
    sections.push({
      title: many(claim.plaintiffs) ? `פרטי התובע/ת ${i + 1}` : "פרטי התובע/ת",
      group: "plaintiffs",
      rows: partyRows(party, false),
    }),
  );
  claim.defendants.forEach((party, i) =>
    sections.push({
      title: many(claim.defendants) ? `פרטי הנתבע/ת ${i + 1}` : "פרטי הנתבע/ת",
      group: "defendants",
      rows: partyRows(party, true),
    }),
  );

  const relief: [string, string][] = [
    ["סכום התביעה", claimAmount ? formatIls(claimAmount) : "[להשלים: סכום התביעה]"],
  ];
  if (claim.additional_demand) {
    relief.push(["דרישה נוספת מהנתבע", DEMAND_LABELS[claim.additional_demand]]);
  }
  sections.push({ title: "סכום התביעה", rows: relief });

  // The form's numbered "נימוקי התביעה": facts, then grounds, then relief, numbered on.
  let next = 1;
  for (const key of Object.keys(NARRATIVE_TITLES) as NarrativeKey[]) {
    const items = paragraphs(claim[key]);
    sections.push({ title: NARRATIVE_TITLES[key], items, start: next });
    next += items.length;
  }

  sections.push({ title: "רשימת מסמכים", items: lines(claim.appendices), empty: "לא צוינו מסמכים." });
  sections.push({ title: "רשימת עדים", items: lines(claim.witnesses), empty: "לא צוינו עדים." });
  sections.push({
    title: "שאלות נוספות",
    rows: [
      [
        claimsCountLabel(claim),
        claim.claims_last_year === null ? NOT_GIVEN : String(claim.claims_last_year),
      ],
    ],
  });
  sections.push({
    title: "בחירת בית המשפט",
    rows: [
      ["הבסיס לבחירה", claim.court_basis ? COURT_BASIS_LABELS[claim.court_basis] : NOT_GIVEN],
      ["היישוב שעליו התבססה הבחירה", claim.court_locality.trim() || NOT_GIVEN],
      ["בית המשפט", claim.court.trim() || NOT_GIVEN],
    ],
  });
  const hearing: [string, string][] = claim.hearing_preferences.map((p) => [
    "העדפה",
    HEARING_LABELS[p],
  ]);
  if (claim.hearing_reason.trim()) hearing.push(["פירוט", claim.hearing_reason.trim()]);
  if (hearing.length > 0) sections.push({ title: "אופן ניהול המשפט", rows: hearing });
  return sections;
}

function partyRows(party: Party, defendant: boolean): [string, string][] {
  const rows: [string, string][] = [];
  const required = (label: string, value: string) => rows.push([label, value.trim() || NOT_GIVEN]);
  const optional = (label: string, value: string) => {
    if (value.trim()) rows.push([label, value.trim()]);
  };

  if (defendant) required("סוג", party.kind ? KIND_LABELS[party.kind] : "");
  if (party.kind === "organization") {
    required("שם", party.name);
  } else if (party.kind === null) {
    optional("שם", party.name);
    optional("שם פרטי", party.first_name);
    optional("שם משפחה", party.last_name);
    if (!`${party.name}${party.first_name}${party.last_name}`.trim()) required("שם", "");
  } else {
    required("שם פרטי", party.first_name);
    required("שם משפחה", party.last_name);
  }
  if (party.id_type) rows.push(["סוג זיהוי", ID_TYPE_LABELS[party.id_type]]);
  (defendant ? optional : required)("מספר זיהוי", party.id_number);
  required("כתובת", party.street);
  optional("מספר דירה", party.apartment);
  required("יישוב", party.city);
  (defendant ? optional : required)("טלפון", party.phone);
  optional("כתובת דוא״ל", party.email);
  if (party.minor) rows.push(["קטין/ה", "כן"]);
  return rows;
}

function paragraphs(text: string): string[] {
  return text
    .split(/\n\s*\n/)
    .map((p) => p.trim())
    .filter(Boolean);
}

function lines(text: string): string[] {
  return text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}
