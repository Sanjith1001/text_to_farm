export type FieldStatus = "ok" | "guessed" | "ambiguous" | "invalid" | "missing";

export interface DraftField {
  value: number | string | null;
  unit?: string | null;
  status: FieldStatus;
  message?: string | null;
  warning?: string | null;
  options?: Array<number | string>;
  suggestion?: number | null;
  source?: string | null;
  edited?: boolean;
  /** How the reading was named: "exact" ("DO 5"), "corrected" ("oxgen 5"), "answered" (user said). */
  label?: "exact" | "corrected" | "answered" | "range";
  /** User tapped "yes, that's right" on the quick-pick card. */
  confirmed?: boolean;
  conf?: ItemConf;
}

export interface DraftPond {
  value: string | null;
  location: string | null;
  status: FieldStatus;
  message?: string | null;
  edited?: boolean;
  match?: "exact" | "corrected";
  confirmed?: boolean;
  conf?: ItemConf;
}

/** Confidence of one item, computed on the server (backend app/agent/confidence.py). */
export interface ItemConf {
  score: number;
  kind?: "pond" | "label" | "warning" | "number" | "missing" | "invalid" | "ambiguous" | null;
  reason?: string | null;
}

export interface NumberConf extends ItemConf {
  value: number | string;
  /** The only reading whose valid range this bare number fits (null = could be several / none). */
  likely: string | null;
  fits: string[];
}

export interface DraftConfidence {
  score: number;
  tier: "high" | "medium" | "low";
  numbers?: NumberConf[];
}

export interface Draft {
  forms: string[];
  pond: DraftPond;
  fields: Record<string, DraftField>;
  /** Numbers sent without saying what they are (e.g. "p3 9") - the assistant asks. */
  unassigned?: Array<{ value: number | string; source: string }>;
  corrections?: Array<{ from: string; to: string }>;
  out_of_scope?: string[];
  unparsed?: string;
  source_text?: string[];
  llm?: { provider: string; model: string | null };
  confidence?: DraftConfidence;
  /** Checked on the review card ("Save P1 · 1 of 3"); written only by "Save all". */
  reviewed?: boolean;
}

export interface FieldDef {
  key: string;
  label: string;
  kind: "pond" | "location" | "number" | "choice";
  unit: string | null;
  required: boolean;
  auto_filled: boolean;
  min: number | null;
  max: number | null;
  warn_low: number | null;
  warn_high: number | null;
  warn_low_message: string | null;
  warn_high_message: string | null;
  /** Choice fields only (e.g. Time slot, Depth). */
  options?: string[] | null;
}

export type FormDefs = Record<string, { label: string; fields: FieldDef[] }>;

export interface Pond {
  id: number;
  name: string;
  location: string;
}

export interface PendingQuestion {
  type: "choose_form" | "confirm_pond" | "choose_pond" | "clarify_value" | "choose_value" | "fix_value";
  form?: string;
  key?: string;
  /** choose_value: the values to pick from. */
  options?: Array<number | string>;
  /** Which pond (index in the drafts list) the question is about. */
  entry?: number;
  pond?: string | null;
  name?: string;
  value?: number | string;
  source?: string;
}

export interface ToolCall {
  tool: string;
  args: unknown;
}

export interface Reading {
  id: number;
  form: string;
  pond: string;
  pond_location: string;
  value: number;
  unit: string;
  recorded_at: string;
  llm_provider: string | null;
  model_used: string | null;
  raw_text: string;
  time_slot?: string | null;
  depth?: string | null;
  /** Corrected later from Readings History. */
  edited?: boolean;
}

export type LlmProvider = "groq" | "groq2" | "gemini";

/** "Groq 2" = same Groq models on a second API key. */
export const PROVIDER_LABELS: Record<LlmProvider, string> = { groq: "Groq", groq2: "Groq 2", gemini: "Gemini" };
export const isLlmProvider = (p: unknown): p is LlmProvider => typeof p === "string" && p in PROVIDER_LABELS;
