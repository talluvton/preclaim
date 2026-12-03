"use client";

import { useRef, useState } from "react";

import { CapNotice } from "@/components/CapNotice";
import { CaseSummary } from "@/components/CaseSummary";
import { ChatComposer } from "@/components/ChatComposer";
import { MessageList } from "@/components/MessageList";
import { ApiError, sendChat } from "@/services/api";
import type { CapInfo, ChatMessage } from "@/types/chat";

/**
 * The interview workspace. Holds the conversation and the monetary state in memory
 * only; the backend re-checks everything on every turn.
 */
export function ChatInterface() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [claimAmount, setClaimAmount] = useState<string | null>(null);
  const [capAckAmount, setCapAckAmount] = useState<string | null>(null);
  const [cap, setCap] = useState<CapInfo | null>(null);
  const [ready, setReady] = useState(false);
  const [input, setInput] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pendingRef = useRef(false); // blocks a second submit before React re-renders
  const inputRef = useRef<HTMLTextAreaElement>(null);

  const capAcknowledged = cap?.status === "exceeds" && capAckAmount === claimAmount;
  const showCapNotice = cap?.status === "exceeds" && !capAcknowledged && cap.notice_he;

  async function send() {
    const text = input.trim();
    if (!text || pendingRef.current) return;
    pendingRef.current = true;

    const previous = messages;
    const conversation: ChatMessage[] = [...previous, { role: "user", content: text }];
    setMessages(conversation);
    clearInput();
    setError(null);
    setPending(true);

    try {
      const response = await sendChat({
        messages: conversation,
        claim_amount: claimAmount,
        cap_ack_amount: capAckAmount,
      });
      setMessages([...conversation, { role: "assistant", content: response.message }]);
      setClaimAmount(response.claim_amount);
      setCap(response.cap);
      setReady(response.ready_to_draft);
      // The acknowledgement holds only while the backend confirms it for this exact amount.
      setCapAckAmount(response.cap.acknowledged ? response.claim_amount : null);
    } catch (err) {
      // Restore the message so the user can send it again, unless the user has
      // already typed something new while the request was in flight.
      setMessages(previous);
      setInput((current) => (current.trim() ? current : text));
      setError(err instanceof ApiError ? err.message : "אירעה שגיאה בלתי צפויה. נסו שוב.");
    } finally {
      pendingRef.current = false;
      setPending(false);
      inputRef.current?.focus();
    }
  }

  function reset() {
    if (pendingRef.current) return;
    if (messages.length > 0 && !window.confirm("להתחיל תביעה חדשה? השיחה הנוכחית תימחק.")) return;
    setMessages([]);
    setClaimAmount(null);
    setCapAckAmount(null);
    setCap(null);
    setReady(false);
    clearInput();
    setError(null);
    inputRef.current?.focus();
  }

  function clearInput() {
    setInput("");
    // The composer grows with its content on typing; shrink it back to one row.
    if (inputRef.current) inputRef.current.style.height = "";
  }

  return (
    <div className="mx-auto flex h-full w-full max-w-6xl flex-col lg:grid lg:grid-cols-[minmax(0,1fr)_18rem] lg:gap-6 lg:p-6">
      <div className="lg:order-2">
        <CaseSummary
          claimAmount={claimAmount}
          cap={cap}
          capAcknowledged={capAcknowledged}
          ready={ready}
          onReset={reset}
        />
      </div>

      <section
        aria-label="שיחה"
        className="flex min-h-0 flex-1 flex-col overflow-hidden bg-slate-50 lg:order-1 lg:rounded-xl lg:border lg:border-slate-200 lg:shadow-sm"
      >
        <MessageList messages={messages} pending={pending} />

        {error && (
          <div role="alert" className="border-t border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-800 sm:px-6">
            <p className="mx-auto max-w-3xl">{error}</p>
          </div>
        )}

        {showCapNotice && (
          <CapNotice
            notice={cap.notice_he!}
            onContinue={() => setCapAckAmount(claimAmount)}
            onUpdate={() => inputRef.current?.focus()}
          />
        )}

        <ChatComposer
          value={input}
          onChange={setInput}
          onSend={send}
          disabled={pending}
          inputRef={inputRef}
        />
      </section>
    </div>
  );
}
