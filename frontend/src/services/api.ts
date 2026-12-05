import type { ChatRequest, ChatResponse } from "@/types/chat";
import type {
  DraftCheck,
  DraftRequest,
  DraftResponse,
  DraftReview,
  ExportRequest,
  ValidateRequest,
} from "@/types/documents";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

/** An error with a Hebrew message that can be shown to the user as is. */
export class ApiError extends Error {}

// Time limits per request, never retried automatically. An interview turn may take up to
// three model calls (with the court lookup), and a draft up to four (draft, review, repair,
// final review); the deterministic checks and the PDF make none. Each model call is bounded
// by LLM_TIMEOUT_SECONDS and LLM_MAX_RETRIES in backend/config.py.
const SECOND = 1000;
const TIMEOUTS = {
  chat: 180 * SECOND,
  draft: 360 * SECOND,
  review: 180 * SECOND,
  validate: 30 * SECOND,
  pdf: 60 * SECOND,
};

export function sendChat(request: ChatRequest): Promise<ChatResponse> {
  return post("/api/chat", request, TIMEOUTS.chat);
}

export function generateDraft(request: DraftRequest): Promise<DraftResponse> {
  return post("/api/draft", request, TIMEOUTS.draft);
}

/** A new AI review of the current draft, at the user's request. The draft is not changed. */
export function reviewDraft(request: ValidateRequest): Promise<DraftReview> {
  return post("/api/review", request, TIMEOUTS.review);
}

/** Deterministic checks of an edited draft. The backend makes no LLM call. */
export function validateDraft(request: ValidateRequest): Promise<DraftCheck> {
  return post("/api/validate", request, TIMEOUTS.validate);
}

/** The current draft as the filled official form (PDF). The backend makes no LLM call. */
export async function exportPdf(request: ExportRequest): Promise<Blob> {
  return (await send("/api/export/pdf", request, TIMEOUTS.pdf)).blob();
}

async function post<T>(path: string, body: unknown, timeout: number): Promise<T> {
  return (await send(path, body, timeout)).json();
}

async function send(path: string, body: unknown, timeout: number): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(timeout),
    });
  } catch (err) {
    if ((err as Error)?.name === "TimeoutError") {
      throw new ApiError("הבקשה ארכה זמן רב מדי ולא הושלמה. אפשר לנסות שוב.");
    }
    throw new ApiError("לא ניתן להתחבר לשרת. יש לוודא שהשרת פועל ולנסות שוב.");
  }

  if (!response.ok) {
    const data = await response.json().catch(() => null);
    if (typeof data?.message_he === "string") throw new ApiError(data.message_he);
    if (response.status === 422) {
      throw new ApiError("לא ניתן לשלוח את הבקשה. ייתכן שההודעה או השיחה ארוכות מדי.");
    }
    throw new ApiError("אירעה שגיאה בלתי צפויה. אפשר לנסות שוב.");
  }
  return response;
}
