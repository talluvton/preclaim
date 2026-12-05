import type { KeyboardEvent, RefObject } from "react";

const MAX_ROWS_HEIGHT = 200; // px
// The longest message the backend accepts (MAX_MESSAGE_CHARS in backend/models/chat.py).
const MAX_MESSAGE_CHARS = 4000;

interface Props {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  disabled: boolean;
  inputRef: RefObject<HTMLTextAreaElement | null>;
}

export function ChatComposer({ value, onChange, onSend, disabled, inputRef }: Props) {
  const canSend = !disabled && value.trim().length > 0;

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    // Enter sends; Shift+Enter adds a new line.
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      if (canSend) onSend();
    }
  }

  return (
    <form
      className="border-t border-slate-200 bg-white px-4 py-3 sm:px-6"
      onSubmit={(event) => {
        event.preventDefault();
        if (canSend) onSend();
      }}
    >
      <div className="mx-auto flex max-w-3xl items-end gap-3">
        <label htmlFor="chat-input" className="sr-only">
          הודעה
        </label>
        <textarea
          id="chat-input"
          ref={inputRef}
          value={value}
          rows={1}
          maxLength={MAX_MESSAGE_CHARS}
          dir="rtl"
          readOnly={disabled} // no typing while a reply is pending, so nothing typed is lost
          aria-busy={disabled}
          placeholder="כאן אפשר לכתוב את פרטי המקרה..."
          onChange={(event) => {
            onChange(event.target.value);
            const el = event.target;
            el.style.height = "auto";
            el.style.height = `${Math.min(el.scrollHeight, MAX_ROWS_HEIGHT)}px`;
          }}
          onKeyDown={handleKeyDown}
          className="min-h-11 flex-1 resize-none rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-start text-[15px] leading-6 text-slate-900 placeholder:text-slate-400 focus:border-navy-700 focus:outline-none focus:ring-2 focus:ring-navy-700/15"
        />
        <button
          type="submit"
          disabled={!canSend}
          className="h-11 shrink-0 rounded-xl bg-navy-800 px-5 text-sm font-medium text-white transition-colors hover:bg-navy-900 disabled:cursor-not-allowed disabled:bg-slate-300"
        >
          שליחה
        </button>
      </div>
      <p className="mx-auto mt-2 max-w-3xl text-xs text-slate-400">
        Enter לשליחה, Shift+Enter לשורה חדשה
      </p>
    </form>
  );
}
