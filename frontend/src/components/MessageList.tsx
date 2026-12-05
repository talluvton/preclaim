import { useEffect, useRef } from "react";

import type { ChatMessage } from "@/types/chat";

const WELCOME =
  "שלום! כאן אפשר להכין טיוטת כתב תביעה לבית משפט לתביעות קטנות.\n" +
  "כדי להתחיל, אשמח לשמוע מה קרה, מול מי התעוררה המחלוקת ומה נעשה עד כה כדי לפתור אותה.\n" +
  "במהלך השיחה אשאל מספר שאלות ממוקדות, כדי לאסוף את המידע הדרוש להכנת כתב התביעה.";

interface Props {
  messages: ChatMessage[];
  pending: boolean;
}

export function MessageList({ messages, pending }: Props) {
  const listRef = useRef<HTMLDivElement>(null);
  const contentRef = useRef<HTMLOListElement>(null);
  const atBottom = useRef(true); // false once the user scrolls up to read earlier messages

  // A new message or a change in the pending indicator: go to the very bottom of this
  // panel (never the page), bottom padding included.
  useEffect(() => {
    atBottom.current = true;
    scrollToBottom(listRef.current);
  }, [messages, pending]);

  // The panel's height also changes after a message arrives (the composer grows and shrinks
  // with its text, notices appear), and so can the messages' layout. Follow every such change
  // while the user is at the bottom, so the end of the conversation stays in view.
  useEffect(() => {
    const list = listRef.current;
    const content = contentRef.current;
    if (!list || !content) return;
    const observer = new ResizeObserver(() => {
      if (atBottom.current) scrollToBottom(list);
    });
    observer.observe(list);
    observer.observe(content);
    return () => observer.disconnect();
  }, []);

  return (
    // `relative` makes this the containing block of the absolutely positioned sr-only labels,
    // so they are clipped here instead of extending the page and adding a page scrollbar.
    <div
      ref={listRef}
      className="relative flex-1 overflow-y-auto px-4 py-6 sm:px-6"
      aria-live="polite"
      onScroll={(event) => {
        const list = event.currentTarget;
        atBottom.current = list.scrollHeight - list.scrollTop - list.clientHeight < 2;
      }}
    >
      <ol ref={contentRef} className="mx-auto flex max-w-3xl flex-col gap-4">
        {/* The welcome message is shown only; the conversation sent to the backend starts with the user. */}
        <Bubble role="assistant" content={WELCOME} />
        {messages.map((message, index) => (
          <Bubble key={index} role={message.role} content={message.content} />
        ))}
        {pending && (
          <li className="flex justify-start">
            <div
              dir="rtl"
              className="rounded-2xl rounded-ss-sm border border-slate-200 bg-white px-4 py-3 text-start text-sm text-slate-500"
            >
              <span className="inline-flex items-center gap-2">
                <span className="size-2 animate-pulse rounded-full bg-navy-700" />
                מכין תשובה...
              </span>
            </div>
          </li>
        )}
      </ol>
    </div>
  );
}

/** Instant, so no animation can end short of a bottom that moved meanwhile. */
function scrollToBottom(list: HTMLElement | null) {
  if (list) list.scrollTop = list.scrollHeight;
}

function Bubble({ role, content }: ChatMessage) {
  const isUser = role === "user";
  return (
    <li className={`flex ${isUser ? "justify-end" : "justify-start"}`}>
      {/* Screen-reader label kept outside the message text so it cannot affect its direction. */}
      <span className="sr-only">{isUser ? "ההודעה שלך:" : "תשובה:"}</span>
      {/* Explicit RTL: Hebrew paragraphs, numbered lists and amounts render in the right order;
          embedded English or numbers keep their own order through the Unicode bidi algorithm. */}
      <div
        dir="rtl"
        className={
          "max-w-[85%] whitespace-pre-wrap break-words rounded-2xl px-4 py-3 text-start text-[15px] leading-7 " +
          (isUser
            ? "rounded-se-sm bg-navy-800 text-white"
            : "rounded-ss-sm border border-slate-200 bg-white text-slate-800")
        }
      >
        {content}
      </div>
    </li>
  );
}
