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

export function sendChat(request: ChatRequest): Promise<ChatResponse> {
  return post("/api/chat", request);
}

export function generateDraft(request: DraftRequest): Promise<DraftResponse> {
  return post("/api/draft", request);
}

/** A new AI review of the current draft, at the user's request. The draft is not changed. */
export function reviewDraft(request: ValidateRequest): Promise<DraftReview> {
  return post("/api/review", request);
}

/** Deterministic checks of an edited draft. The backend makes no LLM call. */
export function validateDraft(request: ValidateRequest): Promise<DraftCheck> {
  return post("/api/validate", request);
}

/** The current draft as the filled official form (PDF). The backend makes no LLM call. */
export async function exportPdf(request: ExportRequest): Promise<Blob> {
  return (await send("/api/export/pdf", request)).blob();
}

async function post<T>(path: string, body: unknown): Promise<T> {
  return (await send(path, body)).json();
}

async function send(path: string, body: unknown): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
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
