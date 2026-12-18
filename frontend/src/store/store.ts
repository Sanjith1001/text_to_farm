import { configureStore } from "@reduxjs/toolkit";
import chatReducer from "./slices/chatSlice";
import draftReducer from "./slices/draftSlice";
import uiReducer from "./slices/uiSlice";
import { agentApi } from "./api/agentApi";

// Short-term memory in the browser: the chat (same session id), its messages and the draft
// survive a page reload. The server keeps the matching history for that session id.
const STORAGE_KEY = "text-to-farm:chat";

function loadSaved() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return undefined;
    const saved = JSON.parse(raw);
    if (!saved?.chat?.sessionId) return undefined;
    return {
      chat: {
        messages: saved.chat.messages ?? [],
        sessionId: saved.chat.sessionId,
        pendingQuestion: saved.chat.pendingQuestion ?? null,
        isStreaming: false,
        currentStatus: "",
      },
      draft: {
        // Older saves had a single `draft`; now there is one per pond.
        drafts: saved.draft?.drafts ?? (saved.draft?.draft ? [saved.draft.draft] : []),
        ready: saved.draft?.ready ?? false,
        issues: saved.draft?.issues ?? [],
        saving: false,
        saveError: null,
        reviewOpen: saved.draft?.reviewOpen ?? false,
      },
    };
  } catch {
    return undefined;
  }
}

export const store = configureStore({
  reducer: {
    chat: chatReducer,
    draft: draftReducer,
    ui: uiReducer,
    [agentApi.reducerPath]: agentApi.reducer,
  },
  preloadedState: loadSaved(),
  middleware: (getDefault) => getDefault().concat(agentApi.middleware),
});

let saveTimer: ReturnType<typeof setTimeout> | undefined;
store.subscribe(() => {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    const { chat, draft } = store.getState();
    if (chat.isStreaming) return; // save once the reply has finished
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify({
        chat: { messages: chat.messages.slice(-100), sessionId: chat.sessionId, pendingQuestion: chat.pendingQuestion },
        draft: { drafts: draft.drafts, ready: draft.ready, issues: draft.issues, reviewOpen: draft.reviewOpen },
      }));
    } catch {
      /* storage full or blocked - memory just won't survive a reload */
    }
  }, 300);
});

export type RootState = ReturnType<typeof store.getState>;
export type AppDispatch = typeof store.dispatch;
