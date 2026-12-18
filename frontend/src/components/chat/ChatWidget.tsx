import { useDispatch, useSelector } from "react-redux";
import type { RootState } from "../../store/store";
import { setChatOpen } from "../../store/slices/uiSlice";
import { ChatPanel } from "./ChatPanel";

/** Launcher button + small chat window. The panel stays mounted so a running reply isn't lost. */
export function ChatWidget() {
  const dispatch = useDispatch();
  const open = useSelector((s: RootState) => s.ui.chatOpen);
  const hasDraft = useSelector((s: RootState) => s.draft.drafts.some((d) => d.forms.length > 0));

  return (
    <>
      <div className={`chat-widget ${open ? "open" : ""}`} aria-hidden={!open}>
        <ChatPanel onClose={() => dispatch(setChatOpen(false))} />
      </div>
      <button
        className={`chat-launcher ${open ? "open" : ""}`}
        onClick={() => dispatch(setChatOpen(!open))}
        aria-label={open ? "Close assistant" : "Open assistant"}
        title={open ? "Close assistant" : "Log a reading"}
      >
        {open ? "✕" : "💬"}
        {!open && hasDraft && <span className="chat-launcher-dot" aria-label="Draft waiting" />}
      </button>
    </>
  );
}
