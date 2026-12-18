import { createSlice, PayloadAction } from "@reduxjs/toolkit";
import type { Draft, FormDefs, Pond } from "../../types";
import { validateDraft } from "../../utils/validate";

/** One draft per pond: a single message can carry readings for several ponds. */
interface DraftState {
  drafts: Draft[];
  ready: boolean;
  issues: string[];
  saving: boolean;
  saveError: string | null;
  /** The review card is shown only once every detail is settled; then it stays while the user
   *  edits values on it (so it doesn't vanish mid-typing) until the next agent reply. */
  reviewOpen: boolean;
}

const initialState: DraftState = {
  drafts: [],
  ready: false,
  issues: [],
  saving: false,
  saveError: null,
  reviewOpen: false,
};

const values = (d: Draft) => Object.fromEntries(Object.entries(d.fields).map(([k, f]) => [k, f?.value ?? null]));

const hasContent = (d: Draft | null | undefined): d is Draft =>
  !!d && (d.forms.length > 0 || !!d.pond?.value || (d.unassigned?.length ?? 0) > 0);

/** Re-check every pond; Save is on only when every pond is valid. */
function revalidate(state: DraftState, defs: FormDefs) {
  const many = state.drafts.length > 1;
  const issues: string[] = [];
  let ready = state.drafts.length > 0;
  state.drafts = state.drafts.map((d) => {
    const res = validateDraft(d, defs);
    const pond = res.draft.pond.value ?? "No pond";
    issues.push(...res.issues.map((i) => (many ? `${pond} - ${i}` : i)));
    ready = ready && res.ready;
    return res.draft;
  });
  state.issues = issues;
  state.ready = ready;
}

const draftSlice = createSlice({
  name: "draft",
  initialState,
  reducers: {
    setDraftsFromAgent: (state, action: PayloadAction<{ drafts: Draft[] | null; ready: boolean; issues: string[] }>) => {
      // Keep the "checked" mark of a pond the reply didn't change.
      const before = state.drafts;
      const same = (a: Draft, b: Draft) =>
        a.pond.value === b.pond.value && JSON.stringify(values(a)) === JSON.stringify(values(b));
      state.drafts = (action.payload.drafts ?? []).filter(hasContent).map((d) => ({
        ...d,
        reviewed: before.some((b) => b.reviewed && same(b, d)),
      }));
      state.ready = action.payload.ready && state.drafts.length > 0;
      state.issues = action.payload.issues ?? [];
      state.saveError = null;
      state.reviewOpen = false; // re-opens by itself if this reply completes the drafts
    },
    openReview: (state) => {
      state.reviewOpen = true;
    },
    // Manual edit on the review card: field turns "edited", the agent won't overwrite it.
    editField: (
      state,
      action: PayloadAction<{ index: number; form: string; key: string; value: string; defs: FormDefs }>,
    ) => {
      const { index, form, key, value, defs } = action.payload;
      const d = state.drafts[index];
      if (!d) return;
      if (!d.forms.includes(form)) d.forms.push(form);
      d.reviewed = false;
      const trimmed = value.trim();
      const num = trimmed === "" ? null : Number(trimmed);
      d.fields[key] = {
        ...(d.fields[key] ?? { status: "ok" }),
        value: num === null ? null : Number.isNaN(num) ? trimmed : num,
        status: "ok",
        message: null,
        options: [],
        suggestion: null,
        edited: true,
      };
      revalidate(state, defs);
    },
    choosePond: (state, action: PayloadAction<{ index: number; pond: Pond | null; defs: FormDefs }>) => {
      const { index, pond, defs } = action.payload;
      const d = state.drafts[index];
      if (!d) return;
      d.reviewed = false;
      d.pond = pond
        ? { value: pond.name, location: pond.location, status: "ok", message: "Selected by you.", edited: true }
        : { value: null, location: null, status: "missing" };
      revalidate(state, defs);
    },
    removeForm: (state, action: PayloadAction<{ index: number; form: string; defs: FormDefs }>) => {
      const { index, form, defs } = action.payload;
      const d = state.drafts[index];
      if (!d) return;
      d.forms = d.forms.filter((f) => f !== form);
      if (!d.forms.length && !(d.unassigned?.length ?? 0)) state.drafts.splice(index, 1);
      revalidate(state, defs);
    },
    // "✕ Remove pond" on the review card (only shown when there are several ponds).
    removeDraft: (state, action: PayloadAction<{ index: number; defs: FormDefs }>) => {
      state.drafts.splice(action.payload.index, 1);
      revalidate(state, action.payload.defs);
    },
    // "Save P1 · 1 of 3" on the review card: the pond is checked (nothing is written yet);
    // "Save all" appears once every pond is checked. Edit un-checks it.
    setReviewed: (state, action: PayloadAction<{ index: number; value: boolean }>) => {
      const d = state.drafts[action.payload.index];
      if (d) d.reviewed = action.payload.value;
    },
    clearDraft: () => initialState,
    setSaving: (state, action: PayloadAction<boolean>) => {
      state.saving = action.payload;
    },
    setSaveError: (state, action: PayloadAction<string | null>) => {
      state.saveError = action.payload;
    },
  },
});

export const { setDraftsFromAgent, openReview, editField, choosePond, removeForm, removeDraft, setReviewed, clearDraft, setSaving, setSaveError } =
  draftSlice.actions;
export default draftSlice.reducer;
