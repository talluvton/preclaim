// Mirrors backend/models/documents.py.

import type { ChatMessage } from "@/types/chat";

export type PartyKind = "individual" | "organization";
export type IdType =
  | "id_card"
  | "passport"
  | "business_number"
  | "company"
  | "association"
  | "local_council"
  | "government_office"
  | "other";
export type AdditionalDemand = "replace" | "repair" | "cancel";
export type CourtBasis =
  | "defendant_residence"
  | "defendant_business"
  | "obligation_place"
  | "plaintiff_residence"
  | "plaintiff_business";
export type HearingPreference = "courtroom" | "video" | "written";

/** A plaintiff or a defendant, as the form's party tables record them. */
export interface Party {
  kind: PartyKind | null; // null: unknown (defendants only)
  first_name: string; // individuals, including sole traders
  last_name: string;
  name: string; // organizations
  id_type: IdType | null;
  id_number: string;
  street: string;
  apartment: string;
  city: string;
  phone: string;
  email: string;
  minor: boolean;
}

/** The statement of claim, in the structure of the official form (טופס 114). */
export interface ClaimDraft {
  title: string;
  plaintiffs: Party[];
  defendants: Party[];
  factual_background: string; // paragraphs separated by blank lines
  cause_of_action: string;
  requested_relief: string;
  additional_demand: AdditionalDemand | null;
  appendices: string; // one per line
  witnesses: string; // one per line
  claims_last_year: number | null;
  court_basis: CourtBasis | null;
  court_locality: string;
  court: string;
  hearing_preferences: HearingPreference[];
  hearing_reason: string;
}

export type NarrativeKey = "factual_background" | "cause_of_action" | "requested_relief";

/** The fixed title of the only document type (also enforced by the backend). */
export const DOCUMENT_TITLE = "כתב תביעה\nבבית משפט לתביעות קטנות";

// Option labels, as worded on the form.
export const KIND_LABELS: Record<PartyKind, string> = {
  individual: "אדם פרטי, עוסק פטור או עוסק מורשה",
  organization: "חברה או גוף ציבורי",
};
export const ID_TYPE_LABELS: Record<IdType, string> = {
  id_card: "תעודת זיהוי",
  passport: "דרכון",
  business_number: "מספר עוסק",
  company: "חברה",
  association: "עמותה",
  local_council: "מועצה מקומית",
  government_office: "משרד ממשלתי",
  other: "אחר",
};
export const ID_TYPES: Record<PartyKind, IdType[]> = {
  individual: ["id_card", "passport", "business_number"],
  organization: ["company", "association", "local_council", "government_office", "other"],
};
export const DEMAND_LABELS: Record<AdditionalDemand, string> = {
  replace: "החלפת מוצר",
  repair: "תיקון מוצר",
  cancel: "ביטול עסקה",
};
export const COURT_BASIS_LABELS: Record<CourtBasis, string> = {
  defendant_residence: "היישוב שבו גר הנתבע",
  defendant_business: "היישוב שבו נמצא העסק של הנתבע",
  obligation_place: "היישוב שבו הנתבע ביצע, או נמנע מלבצע, את המעשה שבו עוסקת התביעה",
  plaintiff_residence: "היישוב שבו גר התובע (בתביעה שעוסקת בפרסום או סחר באינטרנט)",
  plaintiff_business: "היישוב שבו נמצא העסק של התובע (בתביעה שעוסקת בפרסום או סחר באינטרנט)",
};
export const HEARING_LABELS: Record<HearingPreference, string> = {
  courtroom: "קיום דיון באולם הדיונים",
  video: "קיום דיון בשיחת וידאו",
  written: "ניהול המשפט בכתב, ללא דיון בעל פה",
};
export const NARRATIVE_TITLES: Record<NarrativeKey, string> = {
  factual_background: "רקע עובדתי",
  cause_of_action: "עילת התביעה",
  requested_relief: "הסעד המבוקש",
};

/** Headings for the parts of the draft that check findings refer to. */
export const SECTION_TITLES: Record<string, string> = {
  title: "כותרת",
  parties: "פרטי הצדדים",
  ...NARRATIVE_TITLES,
  appendices: "רשימת מסמכים",
  witnesses: "רשימת עדים",
  court: "בחירת בית המשפט",
  proceedings: "שאלות נוספות ואופן ניהול המשפט",
};

export function emptyParty(kind: PartyKind | null = "individual"): Party {
  return {
    kind,
    first_name: "",
    last_name: "",
    name: "",
    id_type: kind === "individual" ? "id_card" : null,
    id_number: "",
    street: "",
    apartment: "",
    city: "",
    phone: "",
    email: "",
    minor: false,
  };
}

export interface DraftIssue {
  section: string; // a key of SECTION_TITLES, or "general"
  severity: "blocking" | "warning";
  message: string;
}

export interface DraftCheck {
  claim_amount: string | null;
  complete: boolean;
  missing: string[];
  over_cap: boolean;
  issues: DraftIssue[];
}

export interface DraftRequest {
  messages: ChatMessage[];
  claim_amount: string | null;
  cap_ack_amount: string | null;
  incomplete: boolean;
}

export interface DraftReview {
  issues: DraftIssue[];
}

export interface ValidateRequest extends DraftRequest {
  draft: ClaimDraft;
  edited: boolean; // the user changed the generated text (selects the review mode)
}

/** The PDF export. The server recomputes the amounts and the deterministic checks; the
 * rest is what it cannot know. `claim_amount` is the conversation's current amount (for
 * the checks); `draft_amount` is the amount the draft was created with (printed). */
export interface ExportRequest extends ValidateRequest {
  draft_amount: string | null;
  review_issues: DraftIssue[] | null; // the AI review of this exact text; null if none is current
  conversation_changed: boolean;
  sign: boolean; // the user approved the textual signature for this exact text
}

export interface DraftResponse {
  draft: ClaimDraft;
  check: DraftCheck;
  review_issues: DraftIssue[];
  passed: boolean;
  repaired: boolean;
}
