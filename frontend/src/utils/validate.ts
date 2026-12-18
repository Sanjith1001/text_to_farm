// Mirror of backend app/agent/validation.py - re-checks values the user edits on the form.
// The server runs the same check again on Save, so this is only for instant feedback.
import type { Draft, FieldDef, FieldStatus, FormDefs } from "../types";

const fmt = (v: number | null) => (v === null ? "" : Number.isInteger(v) ? String(v) : String(v));

export function checkNumber(value: unknown, def: FieldDef): { status: FieldStatus; error?: string; warning?: string } {
  const unit = def.unit ?? "";
  const v = typeof value === "number" ? value : Number(String(value).trim());
  if (value === null || value === "" || Number.isNaN(v)) {
    return { status: "invalid", error: `'${value}' is not a number.` };
  }
  if ((def.min !== null && v < def.min) || (def.max !== null && v > def.max)) {
    return {
      status: "invalid",
      error: `${fmt(v)} ${unit} is outside the valid range (${fmt(def.min)}–${fmt(def.max)} ${unit}). Please re-check.`,
    };
  }
  if (def.warn_low !== null && v < def.warn_low) return { status: "ok", warning: def.warn_low_message ?? "Below normal." };
  if (def.warn_high !== null && v > def.warn_high) return { status: "ok", warning: def.warn_high_message ?? "Above normal." };
  return { status: "ok" };
}

export const numberFields = (defs: FormDefs, form: string) =>
  (defs[form]?.fields ?? []).filter((f) => f.kind === "number");

export const choiceFields = (defs: FormDefs, form: string) =>
  (defs[form]?.fields ?? []).filter((f) => f.kind === "choice");

/** Same slots as the backend's slot_for_hour. */
export function slotForHour(hour: number): string {
  if (hour >= 4 && hour < 7) return "Early morning";
  if (hour >= 7 && hour < 11) return "Morning";
  if (hour >= 11 && hour < 16) return "Afternoon";
  if (hour >= 16 && hour < 20) return "Evening";
  return "Night";
}

/** Canonical option for a typed/LLM value ("evening" -> "Evening"), or an error. */
export function checkChoice(value: unknown, def: FieldDef): { value?: string; error?: string } {
  const norm = (s: string) => s.trim().toLowerCase().replace(/[\s-]/g, "");
  const hit = (def.options ?? []).find((o) => norm(o) === norm(String(value)));
  return hit
    ? { value: hit }
    : { error: `'${value}' is not a valid ${def.label}. Choose one of: ${(def.options ?? []).join(", ")}.` };
}

export function validateDraft(draft: Draft, defs: FormDefs): { draft: Draft; issues: string[]; ready: boolean } {
  const d: Draft = JSON.parse(JSON.stringify(draft));
  const issues: string[] = [];
  d.forms = d.forms.filter((f) => defs[f]);
  const pond = d.pond;

  if (d.forms.length) {
    if (!pond.value) {
      pond.status = "missing";
      pond.message = "Please provide the pond name.";
    }
    if (pond.status === "invalid") issues.push(`Pond: ${pond.message ?? "unknown pond"}`);
    else if (pond.status === "missing") issues.push("Pond: missing");
    else if (pond.status === "guessed") issues.push(`Pond: guessed as ${pond.value}, waiting for confirmation`);
  }

  for (const u of d.unassigned ?? []) {
    issues.push(`Unclear number: ${u.value} - is it DO or temperature?`);
  }

  for (const form of d.forms) {
    for (const def of numberFields(defs, form)) {
      const f = (d.fields[def.key] ??= { value: null, status: "missing" });
      f.unit = def.unit;
      f.warning = null;
      if (f.value === null || f.value === "") {
        if (f.status === "ambiguous" && f.options?.length && !f.edited) {
          issues.push(`${def.label}: ${f.message ?? "please choose a value"}`);
          continue;
        }
        f.status = "missing";
        f.message = `Please provide ${def.label}.`;
        issues.push(`${def.label}: missing`);
        continue;
      }
      const res = checkNumber(f.value, def);
      if (res.status === "invalid") {
        f.status = "invalid";
        f.message = res.error;
        issues.push(`${def.label}: ${res.error}`);
        continue;
      }
      if ((f.status === "ambiguous" || f.status === "invalid") && !f.edited) {
        issues.push(`${def.label}: ${f.message ?? f.status}`);
        continue;
      }
      f.status = "ok";
      if (f.edited) f.message = "Edited by you.";
      if (res.warning) f.warning = res.warning;
    }

    // Choice fields (Time slot, Depth) - mirrors backend _validate_choices.
    for (const def of choiceFields(defs, form)) {
      const f = (d.fields[def.key] ??= { value: null, status: "missing" });
      f.warning = null;
      if (f.value === null || f.value === undefined || f.value === "") {
        const slot = slotForHour(new Date().getHours());
        if (def.auto_filled && def.options?.includes(slot)) {
          Object.assign(f, { value: slot, status: "ok", message: "From the current time." });
        } else if (def.required) {
          Object.assign(f, { value: null, status: "missing", message: `Please choose ${def.label}.` });
          issues.push(`${def.label}: missing`);
        } else {
          Object.assign(f, { value: null, status: "ok", message: null });
        }
        continue;
      }
      const res = checkChoice(f.value, def);
      if (res.error) {
        Object.assign(f, { status: "invalid", message: res.error });
        issues.push(`${def.label}: ${res.error}`);
        continue;
      }
      f.value = res.value!;
      f.status = "ok";
      if (f.edited) f.message = "Edited by you.";
    }
  }

  const ready = d.forms.length > 0 && pond.status === "ok" && issues.length === 0;
  return { draft: d, issues, ready };
}

export function emptyDraft(): Draft {
  return {
    forms: [],
    pond: { value: null, location: null, status: "missing" },
    fields: {},
    corrections: [],
    out_of_scope: [],
    unparsed: "",
    source_text: [],
  };
}
