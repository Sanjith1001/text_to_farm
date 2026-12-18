import type { Draft, FormDefs } from "../types";
import { choiceFields, numberFields } from "./validate";

/** "DO 5.6 mg/L (Afternoon), Water Temperature 28 °C (Afternoon)" */
export function summarizeDraft(draft: Draft, defs: FormDefs): string {
  return draft.forms
    .flatMap((form) => {
      const extra = choiceFields(defs, form)
        .map((def) => draft.fields[def.key]?.value)
        .filter((v) => v !== null && v !== undefined && v !== "")
        .join(", ");
      return numberFields(defs, form).map((def) => {
        const v = draft.fields[def.key]?.value;
        const text = `${def.label} ${v ?? "—"} ${def.unit ?? ""}`.trim();
        return extra ? `${text} (${extra})` : text;
      });
    })
    .join(", ");
}
