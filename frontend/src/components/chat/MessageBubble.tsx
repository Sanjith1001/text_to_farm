import type { ReactNode } from "react";
import type { Message } from "../../store/slices/chatSlice";
import { PROVIDER_LABELS, isLlmProvider } from "../../types";
import { AgentTypingIndicator } from "./AgentTypingIndicator";
import { ToolCallBadge } from "./ToolCallBadge";

export function MessageBubble({ message }: { message: Message }) {
  const isUser = message.sender === "user";
  const providerLabel = isLlmProvider(message.provider) ? PROVIDER_LABELS[message.provider] : null;

  return (
    <div className={`message-bubble ${message.sender} ${message.isError ? "error" : ""}`}>
      <span className="bubble-sender">
        {isUser ? "You" : "AI Assistant"}
        {!isUser && providerLabel && (
          <span className={`provider-tag ${message.provider}`} title={message.model ?? undefined}>
            via {providerLabel}
            {message.model ? ` · ${message.model}` : ""}
          </span>
        )}
      </span>
      <div className="bubble-content">
        {message.toolCalls && message.toolCalls.length > 0 && (
          <div className="tool-badge-container">
            {message.toolCalls.map((t, i) => (
              <ToolCallBadge key={i} tool={t.tool} args={t.args} />
            ))}
          </div>
        )}
        {message.text ? <div>{renderMarkdown(message.text)}</div> : <AgentTypingIndicator />}
      </div>
    </div>
  );
}

/** Models sometimes write narrow/no-break spaces and hyphens (U+202F, U+00A0, U+2011…).
 *  U+202F is almost invisible in this font: "P1\u202F6.5" showed as "P16.5". Use plain ones. */
const plainText = (text: string) =>
  text.replace(/[\u00A0\u2007\u2009\u200A\u202F]/g, " ").replace(/[\u2010\u2011]/g, "-");

// Minimal markdown (bold, inline code, bullet lines) - same approach as the CRM project.
function renderMarkdown(text: string): ReactNode[] {
  return plainText(text).split("\n").map((line, i) => {
    if (line.startsWith("- ") || line.startsWith("* ")) {
      return (
        <li key={i} style={{ marginLeft: 16 }}>
          {inline(line.substring(2))}
        </li>
      );
    }
    if (line.trim() === "") return <div key={i} style={{ height: 6 }} />;
    return (
      <p key={i} style={{ margin: "2px 0" }}>
        {inline(line)}
      </p>
    );
  });
}

function inline(text: string): ReactNode[] {
  return text.split(/(\*\*.*?\*\*|`.*?`)/g).map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**")) return <strong key={i}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("`") && part.endsWith("`")) return <code key={i}>{part.slice(1, -1)}</code>;
    return part;
  });
}
