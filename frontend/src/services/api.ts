import type { ChatRequest, ChatResponse } from "@/types/chat";
import type { DraftRequest, DraftResponse } from "@/types/documents";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

/** An error with a Hebrew message that can be shown to the user as is. */
export class ApiError extends Error {}

export function sendChat(request: ChatRequest): Promise<ChatResponse> {
  return post("/api/chat", request);
}

export function generateDraft(request: DraftRequest): Promise<DraftResponse> {
  return post("/api/draft", request);
}

async function post<T>(path: string, body: unknown): Promise<T> {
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
  return response.json();
}
