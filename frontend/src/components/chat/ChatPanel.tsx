import { useEffect, useRef, useState, type FormEvent } from "react";
import { useDispatch, useSelector } from "react-redux";
import type { RootState } from "../../store/store";
import { clearChat } from "../../store/slices/chatSlice";
import { clearDraft } from "../../store/slices/draftSlice";
import { useAgentStream } from "../../hooks/useAgentStream";
import { MessageBubble } from "./MessageBubble";
import { ProviderDropdown } from "./ProviderDropdown";
import { ReviewMessage } from "./ReviewMessage";

const EXAMPLES = ["P2 do 4.8", "oxgen 6 pnd 3, tempreture 30", "DO 5", "temp 45 p1", "the pond is good"];

export function ChatPanel({ onClose }: { onClose?: () => void }) {
  const messages = useSelector((s: RootState) => s.chat.messages);
  const pendingQuestion = useSelector((s: RootState) => s.chat.pendingQuestion);
  const drafts = useSelector((s: RootState) => s.draft.drafts);
  const reviewOpen = useSelector((s: RootState) => s.draft.reviewOpen);
  const open = useSelector((s: RootState) => s.ui.chatOpen);
  const { sendMessage, stop, isStreaming, currentStatus } = useAgentStream();
  const dispatch = useDispatch();
  const [input, setInput] = useState("");
  const listRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  // Keep the newest message in view: on a new message, when a reply ends, when the review card
  // first opens and when the window is opened. NOT on edits inside the review card (typing a
  // value, picking a time slot, paging between ponds) - that used to jump to the bottom.
  useEffect(() => {
    const el = listRef.current;
    if (!el) return;
    const id = requestAnimationFrame(() => el.scrollTo({ top: el.scrollHeight, behavior: "smooth" }));
    return () => cancelAnimationFrame(id);
  }, [messages, currentStatus, reviewOpen, isStreaming, open]);

  useEffect(() => {
    if (open && !isStreaming) inputRef.current?.focus();
  }, [open, isStreaming]);

  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    const text = input.trim();
    if (!text || isStreaming) return;
    setInput("");
    sendMessage(text);
  };

  // Fresh chat: new session id, so the agent's short-term memory starts empty.
  // Long-term memory (facts about the user, saved readings) is kept.
  const newChat = () => {
    if (isStreaming) return;
    if (drafts.some((d) => d.forms.length) && !window.confirm("Start a new chat? The unsaved draft will be discarded.")) return;
    dispatch(clearDraft());
    dispatch(clearChat());
    setInput("");
  };

  const placeholder =
    pendingQuestion?.type === "fix_value"
      ? `Send the correct ${pendingQuestion.form ?? "value"}${pendingQuestion.pond ? ` for ${pendingQuestion.pond}` : ""}…`
      : pendingQuestion?.type === "choose_value"
      ? `Which is right${pendingQuestion.pond ? ` for ${pendingQuestion.pond}` : ""}: ${(pendingQuestion.options ?? []).join(" or ")}?`
      : pendingQuestion?.type === "clarify_value"
      ? `Is ${pendingQuestion.value ?? "it"}${pendingQuestion.pond ? ` (${pendingQuestion.pond})` : ""} DO or temperature? Reply, or type "ignore"…`
      : pendingQuestion?.type === "confirm_pond"
      ? `Reply "yes" for ${pendingQuestion.pond}, or type another pond…`
      : pendingQuestion?.type === "choose_form"
        ? "Reply DO or temperature, with the value…"
        : pendingQuestion?.type === "choose_pond"
          ? "Type a valid pond name (P1–P4)…"
          : "e.g. P3 DO 5.2, temp 29";

  return (
    <div className="panel-card chat-panel">
      <div className="panel-header">
        <div className="chat-header-left">
          <h3 className="panel-title">🤖 Assistant</h3>
          <ProviderDropdown />
        </div>
        <div className="chat-header-right">
          {currentStatus && <span className="chat-status">● {currentStatus}</span>}
          {messages.length > 0 && (
            <button type="button" className="chat-close chat-new" onClick={newChat} disabled={isStreaming}
              aria-label="New chat" title="Start a new chat">
              ✎ New
            </button>
          )}
          {onClose && (
            <button type="button" className="chat-close" onClick={onClose} aria-label="Close assistant">
              ✕
            </button>
          )}
        </div>
      </div>

      <div ref={listRef} className="chat-messages">
        {messages.length === 0 ? (
          <div className="chat-welcome">
            <h4>👋 Hello!</h4>
            <p style={{ fontSize: 14 }}>
              Type your pond reading the way you'd text it. I can log <strong>DO</strong> and{" "}
              <strong>Temperature</strong> for now.
            </p>
            <div className="example-chips">
              {EXAMPLES.map((ex) => (
                <button key={ex} className="example-chip" onClick={() => sendMessage(ex)} disabled={isStreaming}>
                  “{ex}”
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((m) => <MessageBubble key={m.id} message={m} />)
        )}
        {!isStreaming && <ReviewMessage />}
      </div>

      <form className="chat-input-container" onSubmit={submit}>
        <input
          ref={inputRef}
          type="text"
          className="chat-textarea"
          placeholder={placeholder}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          disabled={isStreaming}
          aria-label="Message"
        />
        {isStreaming ? (
          // While the AI is answering, Send becomes Stop (■).
          <button type="button" className="chat-stop-btn" onClick={stop} aria-label="Stop" title="Stop">
            <span className="chat-stop-icon" />
          </button>
        ) : (
          <button type="submit" className="chat-send-btn" disabled={!input.trim()} aria-label="Send">
            ➔
          </button>
        )}
      </form>
    </div>
  );
}
