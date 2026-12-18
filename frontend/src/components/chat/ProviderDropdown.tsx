import { useDispatch, useSelector } from "react-redux";
import type { RootState } from "../../store/store";
import { useGetProvidersQuery } from "../../store/api/agentApi";
import { setLlmProvider, showToast } from "../../store/slices/uiSlice";
import { PROVIDER_LABELS, type LlmProvider } from "../../types";

const OPTIONS: Array<{ id: LlmProvider; label: string }> = [
  { id: "groq", label: "Groq (dev)" },
  { id: "groq2", label: "Groq 2 (dev)" },
  { id: "gemini", label: "Gemini (test)" },
];

/** Sits beside the "AI Assistant" title. The choice applies from the next message. */
export function ProviderDropdown() {
  const dispatch = useDispatch();
  const provider = useSelector((s: RootState) => s.ui.llmProvider);
  const isStreaming = useSelector((s: RootState) => s.chat.isStreaming);
  const { data } = useGetProvidersQuery();

  const info = data?.providers.find((p) => p.id === provider);
  const title = info
    ? `${info.label}: ${info.router_model} (reading) · ${info.responder_model} (reply)${info.configured ? "" : " - API key missing!"}`
    : "Choose the LLM provider";

  return (
    <select
      className="provider-select"
      value={provider}
      disabled={isStreaming}
      title={title}
      aria-label="LLM provider"
      onChange={(e) => {
        const next = e.target.value as LlmProvider;
        dispatch(setLlmProvider(next));
        dispatch(showToast({ text: `Next messages will use ${PROVIDER_LABELS[next]}`, kind: "info" }));
      }}
    >
      {OPTIONS.map((o) => {
        const configured = data?.providers.find((p) => p.id === o.id)?.configured ?? true;
        return (
          <option key={o.id} value={o.id}>
            {o.label}
            {configured ? "" : " – no key"}
          </option>
        );
      })}
    </select>
  );
}
