import { useEffect, useRef, useState } from "react";

import { CapNotice } from "@/components/CapNotice";
import { CaseSummary } from "@/components/CaseSummary";
import { ChatComposer } from "@/components/ChatComposer";
import { DraftView } from "@/components/DraftView";
import { MessageList } from "@/components/MessageList";
import { clearSession, loadSession, saveSession } from "@/lib/session";
import { ApiError, generateDraft, reviewDraft, sendChat, validateDraft } from "@/services/api";
import type { CapInfo, ChatMessage } from "@/types/chat";
import type {
  ClaimDraft,
  DraftCheck,
  DraftIssue,
  DraftResponse,
  ExportRequest,
} from "@/types/documents";

/** AI review findings for the current text, and the conversation length they reviewed. */
interface AiReview {
  issues: DraftIssue[];
  messageCount: number;
}

const UNEXPECTED_ERROR = "אירעה שגיאה בלתי צפויה. אפשר לנסות שוב.";

/**
 * The interview workspace. Holds the conversation, the monetary state and the draft in
 * React state, kept in sessionStorage so that a refresh restores them; the backend
 * re-checks everything on every request. Rendered only in the browser (see app/page.tsx).
 */
export function ChatInterface() {
  const [saved] = useState(loadSession); // read once, before the first render
  const [messages, setMessages] = useState<ChatMessage[]>(saved?.messages ?? []);
  const [claimAmount, setClaimAmount] = useState<string | null>(saved?.claimAmount ?? null);
  const [capAckAmount, setCapAckAmount] = useState<string | null>(saved?.capAckAmount ?? null);
  const [cap, setCap] = useState<CapInfo | null>(saved?.cap ?? null);
  const [ready, setReady] = useState(saved?.ready ?? false);
  const [input, setInput] = useState(saved?.input ?? "");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // `draft` is the generation result; `claim` is the current text, including the user's edits.
  const [draft, setDraft] = useState<DraftResponse | null>(saved?.draft ?? null);
  const [claim, setClaim] = useState<ClaimDraft | null>(saved?.claim ?? null);
  // Check and review results for `claim`, with the conversation length they checked;
  // null once the text is edited.
  const [check, setCheck] = useState<{ result: DraftCheck; messageCount: number } | null>(
    saved?.check ?? null,
  );
  const [aiReview, setAiReview] = useState<AiReview | null>(saved?.aiReview ?? null);
  // A failed quality check of `claim`, with the conversation length it tried to check.
  const [checkError, setCheckError] = useState<{ message: string; messageCount: number } | null>(
    null,
  );
  const [edited, setEdited] = useState(saved?.edited ?? false);
  // The conversation length the draft reflects.
  const [draftMessageCount, setDraftMessageCount] = useState(saved?.draftMessageCount ?? 0);
  const [drafting, setDrafting] = useState(false);
  const [checking, setChecking] = useState(false);
  const [view, setView] = useState<"chat" | "draft">(saved?.draft ? saved.view : "chat");
  const pendingRef = useRef(false); // blocks a second request before React re-renders
  const checkingRef = useRef(false);
  const editVersion = useRef(0); // discards results for text that changed meanwhile
  const inputRef = useRef<HTMLTextAreaElement>(null);

  const capAcknowledged = cap?.status === "exceeds" && capAckAmount === claimAmount;
  const showCapNotice = cap?.status === "exceeds" && !capAcknowledged && cap.notice_he;
  // The conversation continued after the draft was created.
  const draftOutdated = draft !== null && messages.length > draftMessageCount;
  // Results count only for the conversation they checked (edits clear them; see editClaim).
  // A result that arrives after the conversation changed is therefore never current.
  const currentCheck = check && check.messageCount === messages.length ? check.result : null;
  const currentReview = aiReview && aiReview.messageCount === messages.length ? aiReview : null;
  const currentCheckError =
    checkError && checkError.messageCount === messages.length ? checkError.message : null;

  // Warning labels carried into the Markdown export (no internal check details). The PDF
  // export gets the same information from the backend, which recomputes the checks.
  const labels: string[] = [];
  const blocking = (issues: DraftIssue[] = []) =>
    issues.some((issue) => issue.severity === "blocking");
  if (draft) {
    const unresolved = blocking(currentCheck?.issues) || blocking(currentReview?.issues);
    if (!currentCheck || !currentReview) {
      labels.push("בדיקות האיכות לא הורצו במלואן על הגרסה הנוכחית של הטיוטה.");
    }
    if (currentCheck && !currentCheck.complete) {
      labels.push("פרטים להשלמה: יש להשלים את הפרטים המסומנים בטיוטה.");
    }
    if (unresolved) labels.push("בבדיקת האיכות נמצאו נושאים שלא נפתרו.");
    if (draft.check.over_cap) labels.push("סכום התביעה עולה על תקרת התביעות הקטנות.");
    if (draftOutdated) labels.push("ייתכן שהטיוטה אינה משקפת את עדכוני השיחה האחרונים.");
  }

  // Save completed state only. While a chat reply is pending, the conversation is saved
  // without the unanswered message, which goes back into the input for the user to resend.
  // A draft is replaced only when generation succeeds, and a running quality check has
  // already cleared its earlier results, so an interrupted request never looks completed.
  useEffect(() => {
    const awaiting = pending ? messages[messages.length - 1] : undefined;
    const savedMessages = awaiting ? messages.slice(0, -1) : messages;
    const savedInput = awaiting ? awaiting.content : input;
    if (savedMessages.length === 0 && !savedInput.trim() && !claim) {
      clearSession();
      return;
    }
    saveSession({
      messages: savedMessages,
      input: savedInput,
      claimAmount,
      capAckAmount,
      cap,
      ready,
      draft,
      claim,
      check,
      aiReview,
      edited,
      draftMessageCount,
      view: draft ? view : "chat",
    });
  }, [
    pending,
    messages,
    input,
    claimAmount,
    capAckAmount,
    cap,
    ready,
    draft,
    claim,
    check,
    aiReview,
    edited,
    draftMessageCount,
    view,
  ]);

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
      setError(err instanceof ApiError ? err.message : UNEXPECTED_ERROR);
    } finally {
      pendingRef.current = false;
      setPending(false);
      inputRef.current?.focus();
    }
  }

  async function createDraft(incomplete: boolean) {
    if (pendingRef.current || messages.length === 0) return;
    if (edited && !window.confirm("יצירת טיוטה חדשה תחליף את השינויים שבוצעו בטיוטה. להמשיך?")) {
      return;
    }
    pendingRef.current = true;
    setError(null);
    setDrafting(true);
    setView("draft");

    try {
      const result = await generateDraft({
        messages,
        claim_amount: claimAmount,
        cap_ack_amount: capAckAmount,
        incomplete,
      });
      editVersion.current += 1;
      setDraft(result);
      setClaim(result.draft);
      setCheck({ result: result.check, messageCount: messages.length });
      setAiReview({ issues: result.review_issues, messageCount: messages.length });
      setCheckError(null);
      setEdited(false);
      setDraftMessageCount(messages.length);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : UNEXPECTED_ERROR);
      if (!draft) setView("chat");
    } finally {
      pendingRef.current = false;
      setDrafting(false);
    }
  }

  const exportRequest: ExportRequest | null = claim && {
    messages,
    claim_amount: claimAmount,
    cap_ack_amount: capAckAmount,
    incomplete: false,
    draft: claim,
    edited,
    review_current: currentReview !== null,
    review_blocking: blocking(currentReview?.issues),
    conversation_changed: draftOutdated,
  };

  function editClaim(next: ClaimDraft) {
    if (!claim) return;
    editVersion.current += 1;
    setClaim(next);
    setEdited(true);
    setCheck(null); // earlier results do not apply to the new text
    setAiReview(null);
    setCheckError(null);
  }

  /**
   * "בדיקת איכות הטיוטה": the deterministic checks and one AI review of the current text,
   * only at the user's request. The draft itself is never changed.
   */
  async function runQualityCheck() {
    if (!claim || checkingRef.current) return;
    checkingRef.current = true;
    const version = editVersion.current;
    const messageCount = messages.length;
    const request = {
      messages,
      claim_amount: claimAmount,
      cap_ack_amount: capAckAmount,
      incomplete: false,
      draft: claim,
      edited,
    };
    setChecking(true);
    setError(null);
    // A failed request must not leave an earlier result looking like this run's result.
    setCheck(null);
    setAiReview(null);
    setCheckError(null);

    const [validation, review] = await Promise.allSettled([
      validateDraft(request),
      reviewDraft(request),
    ]);
    // Results for text that changed meanwhile are dropped; results for a conversation that
    // changed meanwhile keep their message count and are therefore never shown as current.
    if (version === editVersion.current) {
      if (validation.status === "fulfilled") setCheck({ result: validation.value, messageCount });
      if (review.status === "fulfilled") {
        setAiReview({ issues: review.value.issues, messageCount });
      }
      const failed = [validation, review].find((outcome) => outcome.status === "rejected");
      if (failed) {
        const reason = failed.reason instanceof ApiError ? failed.reason.message : UNEXPECTED_ERROR;
        setCheckError({ message: reason, messageCount });
      }
    }
    checkingRef.current = false;
    setChecking(false);
  }

  function reset() {
    if (pendingRef.current) return;
    if (messages.length > 0 && !window.confirm("להתחיל תביעה חדשה? השיחה והטיוטה יימחקו.")) return;
    setMessages([]);
    setClaimAmount(null);
    setCapAckAmount(null);
    setCap(null);
    setReady(false);
    editVersion.current += 1;
    setDraft(null);
    setClaim(null);
    setCheck(null);
    setAiReview(null);
    setCheckError(null);
    setEdited(false);
    setView("chat");
    clearInput();
    setError(null);
    clearSession();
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
          <DraftView
            result={draft}
            claim={claim}
            claimAmount={claimAmount}
            exportRequest={exportRequest}
            check={currentCheck}
            reviewIssues={currentReview?.issues ?? null}
            checkError={currentCheckError}
            outdated={draftOutdated}
            labels={labels}
            drafting={drafting}
            checking={checking}
            onChange={editClaim}
            onQualityCheck={runQualityCheck}
          />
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
