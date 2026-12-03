import type { ChatRequest, ChatResponse } from "@/types/chat";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

/** An error with a Hebrew message that can be shown to the user as is. */
export class ApiError extends Error {}

export async function sendChat(request: ChatRequest): Promise<ChatResponse> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/api/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request),
    });
  } catch {
    throw new ApiError("לא ניתן להתחבר לשרת. ודאו שהשרת פועל ונסו שוב.");
  }

  if (!response.ok) {
    const body = await response.json().catch(() => null);
    if (typeof body?.message_he === "string") throw new ApiError(body.message_he);
    if (response.status === 422) {
      throw new ApiError("לא ניתן לשלוח את ההודעה. ייתכן שההודעה או השיחה ארוכות מדי.");
    }
    throw new ApiError("אירעה שגיאה בלתי צפויה. נסו שוב.");
  }
  return response.json();
}
