import { useDispatch, useStore } from "react-redux";
import type { AppDispatch, RootState } from "../store/store";
import { agentApi } from "../store/api/agentApi";
import { addMessage, setPendingQuestion } from "../store/slices/chatSlice";
import { clearDraft, setSaveError, setSaving } from "../store/slices/draftSlice";
import { showToast } from "../store/slices/uiSlice";
import { summarizeDraft } from "../utils/reviewPages";
import type { FormDefs } from "../types";

/** ["P1", "P3", "P2"] -> "P1, P3 and P2" */
export const joinNames = (names: string[]) =>
  names.length < 2 ? (names[0] ?? "") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;

export function useSaveDraft() {
  const dispatch = useDispatch<AppDispatch>();
  const store = useStore<RootState>();

  /** "Save all": writes every pond on the card in one go (all or nothing). */
  const save = async (defs: FormDefs): Promise<boolean> => {
    const { draft, chat } = store.getState();
    if (!draft.drafts.length || draft.saving || !draft.ready) return false;
    dispatch(setSaving(true));
    dispatch(setSaveError(null));
    try {
      const res = await fetch("/api/agent/save", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: chat.sessionId, drafts: draft.drafts, index: null }),
      });
      const body = await res.json();
      if (!res.ok) {
        const detail = body.detail ?? {};
        const msg = [detail.message ?? "Save failed.", ...(detail.issues ?? [])].join(" ");
        dispatch(setSaveError(msg));
        dispatch(showToast({ text: detail.message ?? "Save failed", kind: "error" }));
        return false;
      }
      dispatch(agentApi.util.invalidateTags(["Readings", "Me"]));

      const total = draft.drafts.length;
      const now = Date.now();
      const text =
        total > 1
          ? `✅ Thank you! **${total} of ${total} ponds saved:**\n` +
            draft.drafts
              .map((d) => `- **${d.pond.value}**${d.pond.location ? ` (${d.pond.location})` : ""}: ${summarizeDraft(d, defs)}`)
              .join("\n")
          : body.message;
      dispatch(addMessage({ id: `saved-${now}`, sender: "agent", text }));
      dispatch(showToast({ text: total > 1 ? `All ${total} ponds saved` : "Saved to database", kind: "success" }));
      dispatch(
        addMessage({
          id: `next-${now}`,
          sender: "agent",
          text: "Is there anything else you'd like to enter? Just send the next reading, e.g. **P2 DO 5.8**.",
        }),
      );
      dispatch(clearDraft());
      dispatch(setPendingQuestion(null));
      return true;
    } catch {
      dispatch(setSaveError("Could not reach the server."));
      return false;
    } finally {
      dispatch(setSaving(false));
    }
  };

  /** Discard the card. With `ponds`, the reply names them: "Discarded P1, P3 and P2. …" */
  const cancel = async (ponds?: string[]) => {
    const { chat } = store.getState();
    dispatch(clearDraft());
    dispatch(setPendingQuestion(null));
    const text = ponds?.length
      ? `Discarded ${joinNames(ponds)}. None of these readings were stored.`
      : "Draft discarded. Nothing was saved.";
    dispatch(addMessage({ id: `cancel-${Date.now()}`, sender: "agent", text }));
    try {
      await fetch("/api/agent/cancel", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: chat.sessionId }),
      });
    } catch {
      /* local state is already cleared */
    }
  };

  return { save, cancel };
}
