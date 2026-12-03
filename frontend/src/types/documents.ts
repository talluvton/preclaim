// Mirrors backend/models/documents.py.

import type { ChatMessage } from "@/types/chat";

export interface ClaimDraft {
  title: string;
  parties: string;
  factual_background: string;
  cause_of_action: string;
  requested_relief: string;
  appendices: string;
}

export type SectionKey = keyof ClaimDraft;

/** The fixed title of the only document type (also enforced by the backend). */
export const DOCUMENT_TITLE = "כתב תביעה\nבבית משפט לתביעות קטנות";

/** The six sections in their fixed order, with their Hebrew headings. */
export const SECTIONS: { key: SectionKey; title: string }[] = [
  { key: "title", title: "כותרת" },
  { key: "parties", title: "פרטי הצדדים" },
  { key: "factual_background", title: "רקע עובדתי" },
  { key: "cause_of_action", title: "עילת התביעה" },
  { key: "requested_relief", title: "הסעד המבוקש" },
  { key: "appendices", title: "רשימת נספחים" },
];

export interface DraftIssue {
  section: SectionKey | "general";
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
  edited?: boolean; // the user changed the generated text (selects the review mode)
}

export interface DraftResponse {
  draft: ClaimDraft;
  check: DraftCheck;
  review_issues: DraftIssue[];
  passed: boolean;
  repaired: boolean;
}
