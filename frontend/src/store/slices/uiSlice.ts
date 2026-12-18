import { createSlice, PayloadAction } from "@reduxjs/toolkit";
import { isLlmProvider, type LlmProvider } from "../../types";

export type PageView = "history";
const PROVIDER_KEY = "ttf.llmProvider";

function loadProvider(): LlmProvider {
  const saved = typeof localStorage !== "undefined" ? localStorage.getItem(PROVIDER_KEY) : null;
  return isLlmProvider(saved) ? saved : "groq";
}

interface Toast {
  id: number;
  text: string;
  kind: "success" | "error" | "info";
}

interface UiState {
  currentPage: PageView;
  chatOpen: boolean;
  llmProvider: LlmProvider;
  toast: Toast | null;
}

const initialState: UiState = { currentPage: "history", chatOpen: false, llmProvider: loadProvider(), toast: null };

const uiSlice = createSlice({
  name: "ui",
  initialState,
  reducers: {
    setCurrentPage: (state, action: PayloadAction<PageView>) => {
      state.currentPage = action.payload;
    },
    setChatOpen: (state, action: PayloadAction<boolean>) => {
      state.chatOpen = action.payload;
    },
    setLlmProvider: (state, action: PayloadAction<LlmProvider>) => {
      state.llmProvider = action.payload;
      localStorage.setItem(PROVIDER_KEY, action.payload);
    },
    showToast: (state, action: PayloadAction<{ text: string; kind?: Toast["kind"] }>) => {
      state.toast = { id: Date.now(), text: action.payload.text, kind: action.payload.kind ?? "info" };
    },
    hideToast: (state) => {
      state.toast = null;
    },
  },
});

export const { setCurrentPage, setChatOpen, setLlmProvider, showToast, hideToast } = uiSlice.actions;
export default uiSlice.reducer;
