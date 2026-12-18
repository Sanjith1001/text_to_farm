import { createSlice, PayloadAction } from "@reduxjs/toolkit";
import type { PendingQuestion, ToolCall } from "../../types";

export interface Message {
  id: string;
  sender: "user" | "agent";
  text: string;
  toolCalls?: ToolCall[];
  provider?: string;
  model?: string | null;
  isError?: boolean;
}

interface ChatState {
  messages: Message[];
  sessionId: string;
  isStreaming: boolean;
  currentStatus: string;
  pendingQuestion: PendingQuestion | null;
}

const newSessionId = () => `session-${Math.random().toString(36).substring(2, 11)}`;

const initialState: ChatState = {
  messages: [],
  sessionId: newSessionId(),
  isStreaming: false,
  currentStatus: "",
  pendingQuestion: null,
};

const lastAgent = (state: ChatState) => [...state.messages].reverse().find((m) => m.sender === "agent");

const chatSlice = createSlice({
  name: "chat",
  initialState,
  reducers: {
    addMessage: (state, action: PayloadAction<Message>) => {
      state.messages.push(action.payload);
    },
    updateLastAgentMessage: (state, action: PayloadAction<Partial<Message>>) => {
      const last = lastAgent(state);
      if (last) Object.assign(last, action.payload);
    },
    addToolCallToLastMessage: (state, action: PayloadAction<ToolCall>) => {
      const last = lastAgent(state);
      if (last) last.toolCalls = [...(last.toolCalls ?? []), action.payload];
    },
    setStreaming: (state, action: PayloadAction<boolean>) => {
      state.isStreaming = action.payload;
    },
    setStatus: (state, action: PayloadAction<string>) => {
      state.currentStatus = action.payload;
    },
    setPendingQuestion: (state, action: PayloadAction<PendingQuestion | null>) => {
      state.pendingQuestion = action.payload;
    },
    clearChat: (state) => {
      state.messages = [];
      state.pendingQuestion = null;
      state.currentStatus = "";
      state.sessionId = newSessionId();
    },
  },
});

export const {
  addMessage,
  updateLastAgentMessage,
  addToolCallToLastMessage,
  setStreaming,
  setStatus,
  setPendingQuestion,
  clearChat,
} = chatSlice.actions;
export default chatSlice.reducer;
