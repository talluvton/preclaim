import type { CapInfo, ChatMessage } from "@/types/chat";
import {
  COURT_BASIS_LABELS,
  DEMAND_LABELS,
  HEARING_LABELS,
  ID_TYPE_LABELS,
  ID_TYPES,
  SECTION_TITLES,
  type ClaimDraft,
  type DraftCheck,
  type DraftIssue,
  type DraftResponse,
} from "@/types/documents";

/**
 * The claim as kept in sessionStorage, so that a page refresh does not lose it. Only
 * completed state is stored: no pending requests, loading flags or errors. sessionStorage
 * is per tab and is cleared when the tab closes; it is not encrypted.
 */
export interface SavedSession {
  messages: ChatMessage[];
  input: string;
  claimAmount: string | null;
  capAckAmount: string | null;
  cap: CapInfo | null;
  ready: boolean;
  draft: DraftResponse | null;
  claim: ClaimDraft | null;
  check: { result: DraftCheck; messageCount: number } | null;
  aiReview: { issues: DraftIssue[]; messageCount: number } | null;
  edited: boolean;
  draftMessageCount: number;
  view: "chat" | "draft";
}

const KEY = "preclaim-session-v2";

export function loadSession(): SavedSession | null {
  try {
    const raw = window.sessionStorage.getItem(KEY);
    if (!raw) return null;
    const saved: unknown = JSON.parse(raw);
    if (isValid(saved)) return saved;
    console.warn("Stored claim session discarded: unexpected data shape.");
  } catch (err) {
    // Unavailable storage or unreadable data: start a new claim. Log the error type only.
    console.warn("Could not restore the claim session:", (err as Error)?.name);
  }
  clearSession();
  return null;
}

export function saveSession(session: SavedSession): void {
  try {
    window.sessionStorage.setItem(KEY, JSON.stringify(session));
  } catch (err) {
    // Storage unavailable or full: the claim stays in memory only. Log the error type only.
    console.warn("Could not save the claim session:", (err as Error)?.name);
  }
}

export function clearSession(): void {
  try {
    window.sessionStorage.removeItem(KEY);
  } catch {
    // Nothing to clear.
  }
}

// A shape check of everything the UI reads from storage, so that a damaged or outdated
// session starts a new claim instead of breaking the page. The backend re-checks the
// content itself on every request.
type Data = Record<string, unknown>;

const isObject = (value: unknown): value is Data => typeof value === "object" && value !== null;
const isText = (value: unknown) => typeof value === "string";
const isTextOrNull = (value: unknown) => value === null || typeof value === "string";
const isCount = (value: unknown) => Number.isInteger(value) && (value as number) >= 0;
const isOneOf = (value: unknown, options: readonly unknown[]) => options.includes(value);
const isListOf = (value: unknown, check: (item: unknown) => boolean) =>
  Array.isArray(value) && value.every(check);

const PARTY_TEXT = ["first_name", "last_name", "name", "id_number", "street", "apartment",
  "city", "phone", "email"];
const CLAIM_TEXT = ["title", "factual_background", "cause_of_action", "requested_relief",
  "appendices", "witnesses", "court_locality", "court", "hearing_reason"];

function isParty(value: unknown): boolean {
  return (
    isObject(value) &&
    PARTY_TEXT.every((key) => isText(value[key])) &&
    typeof value.minor === "boolean" &&
    isOneOf(value.kind, [null, ...Object.keys(ID_TYPES)]) &&
    isOneOf(value.id_type, [null, ...Object.keys(ID_TYPE_LABELS)])
  );
}

function isClaim(value: unknown): value is ClaimDraft {
  return (
    isObject(value) &&
    CLAIM_TEXT.every((key) => isText(value[key])) &&
    isListOf(value.plaintiffs, isParty) &&
    (value.plaintiffs as unknown[]).length > 0 &&
    isListOf(value.defendants, isParty) &&
    (value.defendants as unknown[]).length > 0 &&
    isOneOf(value.additional_demand, [null, ...Object.keys(DEMAND_LABELS)]) &&
    (value.claims_last_year === null || isCount(value.claims_last_year)) &&
    isOneOf(value.court_basis, [null, ...Object.keys(COURT_BASIS_LABELS)]) &&
    isListOf(value.hearing_preferences, (p) => isOneOf(p, Object.keys(HEARING_LABELS)))
  );
}

function isIssue(value: unknown): boolean {
  return (
    isObject(value) &&
    isOneOf(value.section, [...Object.keys(SECTION_TITLES), "general"]) &&
    isOneOf(value.severity, ["blocking", "warning"]) &&
    isText(value.message)
  );
}

function isCheck(value: unknown): boolean {
  return (
    isObject(value) &&
    isTextOrNull(value.claim_amount) &&
    typeof value.complete === "boolean" &&
    typeof value.over_cap === "boolean" &&
    isListOf(value.missing, isText) &&
    isListOf(value.issues, isIssue)
  );
}

/** A result with the conversation length it applies to. */
function isCounted(value: unknown, check: (data: Data) => boolean): boolean {
  return value === null || (isObject(value) && isCount(value.messageCount) && check(value));
}

function isCap(value: unknown): boolean {
  return (
    value === null ||
    (isObject(value) &&
      isOneOf(value.status, ["unknown", "within", "exceeds"]) &&
      isText(value.cap_amount) &&
      isTextOrNull(value.excess) &&
      typeof value.acknowledged === "boolean" &&
      isTextOrNull(value.notice_he))
  );
}

function isValid(saved: unknown): saved is SavedSession {
  if (!isObject(saved)) return false;
  const draft = saved.draft;
  return (
    isListOf(saved.messages, (m) => isObject(m) && isOneOf(m.role, ["user", "assistant"]) &&
      isText(m.content)) &&
    isText(saved.input) &&
    isTextOrNull(saved.claimAmount) &&
    isTextOrNull(saved.capAckAmount) &&
    isCap(saved.cap) &&
    typeof saved.ready === "boolean" &&
    typeof saved.edited === "boolean" &&
    isCount(saved.draftMessageCount) &&
    isOneOf(saved.view, ["chat", "draft"]) &&
    (saved.claim === null || isClaim(saved.claim)) &&
    (draft === null ||
      (isObject(draft) &&
        isClaim(draft.draft) &&
        isCheck(draft.check) &&
        isListOf(draft.review_issues, isIssue) &&
        typeof draft.passed === "boolean")) &&
    // A draft and its current text go together.
    (draft === null) === (saved.claim === null) &&
    isCounted(saved.check, (c) => isCheck(c.result)) &&
    isCounted(saved.aiReview, (r) => isListOf(r.issues, isIssue))
  );
}
