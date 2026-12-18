import { useDispatch, useSelector, useStore } from "react-redux";
import type { AppDispatch, RootState } from "../store/store";
import {
  addMessage,
  addToolCallToLastMessage,
  setPendingQuestion,
  setStatus,
  setStreaming,
  updateLastAgentMessage,
} from "../store/slices/chatSlice";
import { setDraftsFromAgent } from "../store/slices/draftSlice";

// One reply streams at a time; shared so any component can stop it.
let controller: AbortController | null = null;

export function useAgentStream() {
  const dispatch = useDispatch<AppDispatch>();
  const store = useStore<RootState>();
  const isStreaming = useSelector((s: RootState) => s.chat.isStreaming);
  const currentStatus = useSelector((s: RootState) => s.chat.currentStatus);

  const sendMessage = async (text: string) => {
    const state = store.getState();
    if (state.chat.isStreaming) return;
    const provider = state.ui.llmProvider;

    dispatch(addMessage({ id: `msg-${Date.now()}-user`, sender: "user", text }));
    dispatch(addMessage({ id: `msg-${Date.now()}-agent`, sender: "agent", text: "", provider }));
    dispatch(setStreaming(true));
    dispatch(setStatus("Connecting..."));

    let reply = "";
    controller = new AbortController();
    try {
      const response = await fetch("/api/agent/invoke", {
        method: "POST",
        signal: controller.signal,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: state.chat.sessionId,
          raw_input: text,
          llm_provider: provider,
          drafts: state.draft.drafts, // one per pond, incl. any manual edits on the review card
        }),
      });
      if (!response.ok || !response.body) throw new Error(`Server returned ${response.status}`);

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() ?? "";

        for (const line of lines) {
          if (!line.startsWith("data: ")) continue;
          let data: any;
          try {
            data = JSON.parse(line.substring(6));
          } catch {
            continue;
          }
          switch (data.event) {
            case "status":
              dispatch(setStatus(data.text));
              break;
            case "tool_end":
              dispatch(addToolCallToLastMessage({ tool: data.tool, args: data.args }));
              break;
            case "draft":
              dispatch(setDraftsFromAgent({ drafts: data.drafts, ready: data.ready, issues: data.issues }));
              dispatch(setPendingQuestion(data.pending_question ?? null));
              break;
            case "token":
              reply += data.token;
              dispatch(updateLastAgentMessage({ text: reply }));
              break;
            case "error":
              reply = data.text;
              dispatch(updateLastAgentMessage({ text: reply, isError: true }));
              break;
            case "final":
              dispatch(updateLastAgentMessage({
                text: data.text || reply,
                provider: data.llm_provider,
                model: data.model_used ?? null,
                ...(data.error ? { isError: true } : {}),
              }));
              break;
          }
        }
      }
    } catch (err) {
      if ((err as Error)?.name === "AbortError") {
        // Stopped by the user: keep whatever arrived, say it was stopped.
        dispatch(updateLastAgentMessage({ text: reply ? `${reply} … (stopped)` : "Stopped. Send your message again whenever you're ready." }));
      } else {
        console.error("Streaming error:", err);
        dispatch(updateLastAgentMessage({
          text: "⚠️ Unable to reach the Text to Farm server. Is the backend running?",
          isError: true,
        }));
      }
    } finally {
      controller = null;
      dispatch(setStreaming(false));
      dispatch(setStatus(""));
    }
  };

  /** Stop button: cancel the reply that is streaming now. */
  const stop = () => controller?.abort();

  return { sendMessage, stop, isStreaming, currentStatus };
}
