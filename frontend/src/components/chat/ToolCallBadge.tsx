import { useState } from "react";

const LABELS: Record<string, string> = {
  classify: "Relevance check",
  extract_readings: "Extract readings",
  resolve_pond: "Pond lookup",
  validate: "Range check",
};

export function ToolCallBadge({ tool, args }: { tool: string; args: unknown }) {
  const [open, setOpen] = useState(false);
  const intent = tool === "classify" ? (args as { intent?: string })?.intent : null;
  // Small talk needs no "what the agent did" badge.
  if (intent === "chat") return null;

  return (
    <div>
      <button className="tool-badge" onClick={() => setOpen(!open)} title="Show what the agent did">
        🛠 {LABELS[tool] ?? tool}
        {intent ? `: ${intent.replace(/_/g, " ")}` : ""}
      </button>
      {open && (
        <div className="entities-panel">
          <pre style={{ margin: 0, whiteSpace: "pre-wrap" }}>{JSON.stringify(args, null, 2)}</pre>
        </div>
      )}
    </div>
  );
}
