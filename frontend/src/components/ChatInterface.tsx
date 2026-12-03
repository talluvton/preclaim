"use client";

import { useRef, useState } from "react";

import { CapNotice } from "@/components/CapNotice";
import { CaseSummary } from "@/components/CaseSummary";
import { ChatComposer } from "@/components/ChatComposer";
import { ClaimPreview } from "@/components/ClaimPreview";
import { MessageList } from "@/components/MessageList";
import { ApiError, generateDraft, sendChat } from "@/services/api";
import type { CapInfo, ChatMessage } from "@/types/chat";
import type { DraftResponse } from "@/types/documents";

/**
 * The interview workspace. Holds the conversation, the monetary state and the draft
 * in memory only; the backend re-checks everything on every request.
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
  const [draft, setDraft] = useState<DraftResponse | null>(null);
  const [draftMessageCount, setDraftMessageCount] = useState(0); // conversation length it reflects
  const [drafting, setDrafting] = useState(false);
  const [view, setView] = useState<"chat" | "draft">("chat");
  const pendingRef = useRef(false); // blocks a second request before React re-renders
  const inputRef = useRef<HTMLTextAreaElement>(null);

  const capAcknowledged = cap?.status === "exceeds" && capAckAmount === claimAmount;
  const showCapNotice = cap?.status === "exceeds" && !capAcknowledged && cap.notice_he;
  // The conversation continued after the draft was created.
  const draftOutdated = draft !== null && messages.length > draftMessageCount;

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
      setError(err instanceof ApiError ? err.message : "אירעה שגיאה בלתי צפויה. אפשר לנסות שוב.");
    } finally {
      pendingRef.current = false;
      setPending(false);
      inputRef.current?.focus();
    }
  }

  async function createDraft(incomplete: boolean) {
    if (pendingRef.current || messages.length === 0) return;
    pendingRef.current = true;
    setError(null);
    setDrafting(true);
    setView("draft");

    try {
      setDraft(
        await generateDraft({
          messages,
          claim_amount: claimAmount,
          cap_ack_amount: capAckAmount,
          incomplete,
        }),
      );
      setDraftMessageCount(messages.length);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "אירעה שגיאה בלתי צפויה. אפשר לנסות שוב.");
      if (!draft) setView("chat");
    } finally {
      pendingRef.current = false;
      setDrafting(false);
    }
  }

  function reset() {
    if (pendingRef.current) return;
    if (messages.length > 0 && !window.confirm("להתחיל תביעה חדשה? השיחה והטיוטה יימחקו.")) return;
    setMessages([]);
    setClaimAmount(null);
    setCapAckAmount(null);
    setCap(null);
    setReady(false);
    setDraft(null);
    setView("chat");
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
    <div className="mx-auto flex h-full w-full max-w-7xl flex-col lg:grid lg:grid-cols-[minmax(0,1fr)_18rem] lg:gap-6 lg:p-6">
      <div className="lg:order-2">
        <CaseSummary
          claimAmount={claimAmount}
          cap={cap}
          capAcknowledged={capAcknowledged}
          ready={ready}
          hasConversation={messages.length > 0}
          hasDraft={draft !== null}
          draftOutdated={draftOutdated}
          busy={pending || drafting}
          onDraft={createDraft}
          onReset={reset}
        />
      </div>

      <section
        aria-label="סביבת עבודה"
        className="flex min-h-0 flex-1 flex-col overflow-hidden bg-slate-50 lg:order-1 lg:rounded-xl lg:border lg:border-slate-200 lg:shadow-sm"
      >
        {(draft || drafting) && (
          <div role="tablist" className="flex shrink-0 gap-1 border-b border-slate-200 bg-white px-4 sm:px-6">
            {(
              [
                ["chat", "שיחה"],
                ["draft", "טיוטה"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={view === key}
                onClick={() => setView(key)}
                className={
                  "-mb-px border-b-2 px-3 py-2.5 text-sm font-medium " +
                  (view === key
                    ? "border-navy-800 text-navy-900"
                    : "border-transparent text-slate-500 hover:text-slate-800")
                }
              >
                {label}
              </button>
            ))}
          </div>
        )}

        {view === "draft" ? (
          <ClaimPreview result={draft} drafting={drafting} outdated={draftOutdated} />
        ) : (
          <MessageList messages={messages} pending={pending} />
        )}

        {error && (
          <div role="alert" className="border-t border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-800 sm:px-6">
            <p className="mx-auto max-w-3xl">{error}</p>
          </div>
        )}

        {view === "chat" && showCapNotice && (
          <CapNotice
            notice={cap.notice_he!}
            onContinue={() => setCapAckAmount(claimAmount)}
            onUpdate={() => inputRef.current?.focus()}
          />
        )}

        {view === "chat" && (
          <ChatComposer
            value={input}
            onChange={setInput}
            onSend={send}
            disabled={pending || drafting}
            inputRef={inputRef}
          />
        )}
      </section>
    </div>
  );
}
