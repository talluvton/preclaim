// Mirrors backend/models/chat.py. Decimal amounts arrive as strings ("3200").

export type Role = "user" | "assistant";

export interface ChatMessage {
  role: Role;
  content: string;
}

export type AmountNote = "invalid" | "needs_clarification" | "withdrawn";

export interface CapInfo {
  status: "unknown" | "within" | "exceeds";
  cap_amount: string;
  effective_from: string; // ISO date
  excess: string | null;
  acknowledged: boolean;
  notice_he: string | null;
}

export interface ChatRequest {
  messages: ChatMessage[];
  claim_amount: string | null;
  cap_ack_amount: string | null;
}

export interface ChatResponse {
  message: string;
  ready_to_draft: boolean;
  claim_amount: string | null;
  amount_note: AmountNote | null;
  cap: CapInfo;
}
