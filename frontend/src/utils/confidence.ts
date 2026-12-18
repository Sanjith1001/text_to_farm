// Confidence tiers for the current draft (mirror of backend app/agent/confidence.py).
// The server scores each item; here we only re-combine those scores after local changes:
// anything the user typed, picked or confirmed counts as certain (1.0).
//   high   (> 0.85)    -> review card "looks good", one tap on Save
//   medium (0.50-0.85) -> review card lists what to double-check (no extra tap needed)
//   low    (< 0.50)    -> the assistant asks for the one missing piece
import type { Draft, DraftField, FormDefs, NumberConf } from "../types";
import { numberFields } from "./validate";

export const HIGH = 0.85;
export const MEDIUM = 0.5;
export type Tier = "high" | "medium" | "low";
export const tierOf = (s: number): Tier => (s > HIGH ? "high" : s >= MEDIUM ? "medium" : "low");

export type ConfirmItem =
  | { kind: "pond"; reason: string }
  | { kind: "label"; form: string; key: string; field: DraftField; reason: string }
  | { kind: "warning"; form: string; key: string; field: DraftField; reason: string }
  | { kind: "number"; number: NumberConf; reason: string };

export interface Assessment {
  score: number;
  tier: Tier;
  /** Medium items the review card asks the user to double-check. */
  toConfirm: ConfirmItem[];
}

const sure = (x: { edited?: boolean; confirmed?: boolean }) => !!(x.edited || x.confirmed);

function fieldScore(f: DraftField | undefined): number {
  if (!f || f.value === null || f.value === "") return f?.status === "ambiguous" ? 0.3 : 0;
  if (f.status === "invalid") return 0.1;
  if (f.status === "ambiguous") return 0.3;
  if (sure(f) || f.label === "answered") return 1;
  return f.conf?.score ?? 0.95;
}

export function assessDraft(draft: Draft, defs: FormDefs): Assessment {
  const scores: number[] = [];
  const toConfirm: ConfirmItem[] = [];
  const unassigned = draft.unassigned ?? [];

  const pond = draft.pond;
  if (draft.forms.length || unassigned.length) {
    const s =
      !pond.value || (pond.status !== "ok" && pond.status !== "guessed")
        ? 0
        : pond.status === "guessed"
          ? 0.3
          : sure(pond)
            ? 1
            : pond.conf?.score ?? 0.95;
    scores.push(s);
    if (tierOf(s) === "medium") toConfirm.push({ kind: "pond", reason: pond.conf?.reason ?? `Is it ${pond.value}?` });
  }

  for (const form of draft.forms) {
    for (const def of numberFields(defs, form)) {
      const f = draft.fields[def.key];
      const s = fieldScore(f);
      scores.push(s);
      const kind = f?.conf?.kind;
      if (f && tierOf(s) === "medium" && (kind === "label" || kind === "warning")) {
        toConfirm.push({ kind, form, key: def.key, field: f, reason: f.conf?.reason ?? "" });
      }
    }
  }

  // Bare numbers are asked one at a time in chat.
  unassigned.forEach((u, i) => {
    const n = draft.confidence?.numbers?.find((c) => String(c.value) === String(u.value));
    const s = n?.score ?? 0.35;
    scores.push(s);
    if (i === 0 && n && tierOf(s) === "medium") toConfirm.push({ kind: "number", number: n, reason: n.reason ?? "" });
  });

  const score = scores.length ? Math.min(...scores) : 1;
  return { score, tier: tierOf(score), toConfirm };
}
