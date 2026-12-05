import type { CapInfo, ChatMessage } from "@/types/chat";
import type { ClaimDraft, DraftCheck, DraftIssue, DraftResponse } from "@/types/documents";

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
const V1_KEY = "preclaim-session-v1"; // before the official form structure

export function loadSession(): SavedSession | null {
  try {
    const raw = window.sessionStorage.getItem(KEY);
    if (!raw) return upgradeV1();
    const saved = JSON.parse(raw) as SavedSession;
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
    window.sessionStorage.removeItem(V1_KEY);
  } catch {
    // Nothing to clear.
  }
}

/**
 * A session saved before the official form structure: keep the conversation, the claim
 * amount, the cap state and the unsent input. The old draft and its check results do not
 * fit the new structure and are dropped, and readiness is reassessed by the next interview
 * turn under the new requirements. The user can create the draft again.
 */
function upgradeV1(): SavedSession | null {
  const raw = window.sessionStorage.getItem(V1_KEY);
  if (!raw) return null;
  window.sessionStorage.removeItem(V1_KEY);
  const old = JSON.parse(raw) as Partial<SavedSession>;
  const upgraded: SavedSession = {
    messages: old.messages ?? [],
    input: old.input ?? "",
    claimAmount: old.claimAmount ?? null,
    capAckAmount: old.capAckAmount ?? null,
    cap: old.cap ?? null,
    ready: false,
    draft: null,
    claim: null,
    check: null,
    aiReview: null,
    edited: false,
    draftMessageCount: 0,
    view: "chat",
  };
  if (!isValid(upgraded)) return null;
  saveSession(upgraded);
  return upgraded;
}

/** A light shape check, enough to render safely; the backend re-checks everything anyway. */
function isValid(saved: SavedSession): boolean {
  const isClaim = (claim: unknown): claim is ClaimDraft => {
    const c = claim as Record<string, unknown> | null;
    return (
      typeof c === "object" &&
      c !== null &&
      Array.isArray(c.plaintiffs) &&
      Array.isArray(c.defendants) &&
      Array.isArray(c.hearing_preferences) &&
      ["factual_background", "cause_of_action", "requested_relief", "appendices", "witnesses",
        "court_locality", "court", "hearing_reason"].every((key) => typeof c[key] === "string")
    );
  };
  return (
    typeof saved === "object" &&
    saved !== null &&
    Array.isArray(saved.messages) &&
    saved.messages.every(
      (m) => (m?.role === "user" || m?.role === "assistant") && typeof m.content === "string",
    ) &&
    typeof saved.input === "string" &&
    (saved.claimAmount === null || typeof saved.claimAmount === "string") &&
    (saved.capAckAmount === null || typeof saved.capAckAmount === "string") &&
    typeof saved.ready === "boolean" &&
    typeof saved.edited === "boolean" &&
    typeof saved.draftMessageCount === "number" &&
    (saved.view === "chat" || saved.view === "draft") &&
    (saved.claim === null || isClaim(saved.claim)) &&
    (saved.draft === null || (isClaim(saved.draft?.draft) && typeof saved.draft.check === "object"))
  );
}
