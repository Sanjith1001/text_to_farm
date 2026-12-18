import { useEffect, useRef, useState } from "react";
import { useDispatch, useSelector } from "react-redux";
import type { RootState } from "../../store/store";
import { useGetFormsQuery, useGetPondsQuery } from "../../store/api/agentApi";
import { joinNames, useSaveDraft } from "../../hooks/useSaveDraft";
import { choosePond, editField, openReview, removeDraft, removeForm, setReviewed } from "../../store/slices/draftSlice";
import { setPendingQuestion } from "../../store/slices/chatSlice";
import { choiceFields, numberFields, validateDraft } from "../../utils/validate";
import { assessDraft } from "../../utils/confidence";
import { summarizeDraft } from "../../utils/reviewPages";
import type { Draft, DraftField, FieldDef, FormDefs } from "../../types";

const STATUS_ICON: Record<string, string> = { ok: "✅", guessed: "🔵", ambiguous: "🟡", invalid: "❌", missing: "⚪" };
const FORM_ICON: Record<string, string> = { DO: "💧", Temperature: "🌡️" };

/** Same value? "4." and "4" are the same number, so a half-typed decimal isn't overwritten. */
const sameValue = (a: string, b: string) => a.trim() === b.trim() || (a.trim() !== "" && Number(a) === Number(b));

/** One editable number. Every keystroke updates the draft, so Save turns on as soon as the value is valid. */
function NumberInput({ def, field, onCommit }: { def: FieldDef; field?: DraftField; onCommit: (v: string) => void }) {
  const external = field?.value === null || field?.value === undefined ? "" : String(field.value);
  const [text, setText] = useState(external);
  // Take the value from outside (agent reply, "Use 5.2" chip) unless it's what the user is typing.
  useEffect(() => setText((t) => (sameValue(t, external) ? t : external)), [external]);
  const change = (v: string) => {
    setText(v);
    if (!sameValue(v, external)) onCommit(v);
  };
  const status = field?.status ?? "missing";

  return (
    <div className="review-edit">
      <span className="review-icon">{STATUS_ICON[status]}</span>
      <input
        className={`form-input review-input status-${status}`}
        inputMode="decimal"
        placeholder={def.min !== null && def.max !== null ? `${def.min}–${def.max}` : ""}
        value={text}
        onChange={(e) => change(e.target.value)}
        aria-label={def.label}
      />
      <span className="unit">{def.unit}</span>
    </div>
  );
}

/** True when another section on the card has the same pond. */
const isDuplicate = (drafts: Draft[], index: number) => {
  const name = drafts[index]?.pond.value?.trim().toUpperCase();
  return !!name && drafts.some((d, i) => i !== index && d.pond.value?.trim().toUpperCase() === name);
};

/** Can this pond alone be saved? Its values are valid, it isn't listed twice and nothing is being asked about it. */
function pondReady(drafts: Draft[], index: number, defs: FormDefs, pendingEntry: number | null) {
  const d = drafts[index];
  return !!d && d.forms.length > 0 && !isDuplicate(drafts, index) && pendingEntry !== index && validateDraft(d, defs).ready;
}

/** One pond's part of the review card: its pond picker, readings, time slot and depth. */
function PondSection({ index }: { index: number }) {
  const dispatch = useDispatch();
  const draft = useSelector((s: RootState) => s.draft.drafts[index]);
  const drafts = useSelector((s: RootState) => s.draft.drafts);
  const pending = useSelector((s: RootState) => s.chat.pendingQuestion);
  const { data: defs } = useGetFormsQuery();
  const { data: ponds = [] } = useGetPondsQuery();
  if (!draft || !defs) return null;

  const pond = draft.pond;
  const pondKnown = !!pond.value && ponds.some((p) => p.name === pond.value);
  const missingForms = Object.keys(defs).filter((f) => !draft.forms.includes(f));
  const duplicate = isDuplicate(drafts, index);

  const onPond = (name: string) => {
    dispatch(choosePond({ index, pond: ponds.find((p) => p.name === name) ?? null, defs }));
    if ((pending?.type === "confirm_pond" || pending?.type === "choose_pond") && (pending.entry ?? 0) === index) {
      dispatch(setPendingQuestion(null));
    }
  };

  return (
    <div>
      {duplicate && (
        <div className="review-note invalid">
          ⚠️ {pond.value} is listed more than once. Change the pond or remove one section before saving.
        </div>
      )}
      <table className="review-table">
        <tbody>
          <tr>
            <td>Pond</td>
            <td>
              <div className="review-edit">
                <span className="review-icon">{STATUS_ICON[pond.value ? pond.status : "missing"]}</span>
                <select
                  className={`form-input review-input status-${pond.value ? pond.status : "missing"}`}
                  value={pond.value ?? ""}
                  onChange={(e) => onPond(e.target.value)}
                  aria-label="Pond"
                >
                  <option value="">Select pond…</option>
                  {pond.value && !pondKnown && <option value={pond.value}>{pond.value} (not found)</option>}
                  {ponds.map((p) => (
                    <option key={p.id} value={p.name}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </div>
              {pond.message && pond.status !== "ok" && <div className={`review-note ${pond.status}`}>{pond.message}</div>}
              {pond.status === "guessed" && pondKnown && (
                <div className="review-chips">
                  <button className="option-chip" onClick={() => onPond(pond.value!)}>
                    ✓ Yes, it's {pond.value}
                  </button>
                </div>
              )}
            </td>
          </tr>
          <tr>
            <td>Pond location</td>
            <td className="review-auto">
              {pond.location ?? "—"} <span className="review-hint">auto</span>
            </td>
          </tr>

          {draft.forms.flatMap((form) => [
            ...numberFields(defs, form).map((def) => {
              const f = draft.fields[def.key];
              return (
                <tr key={def.key}>
                  <td title={defs[form].label}>
                    {FORM_ICON[form] ?? "📋"} {def.label}
                    <button
                      className="link-btn review-remove"
                      title={`Remove ${defs[form].label}`}
                      onClick={() => dispatch(removeForm({ index, form, defs }))}
                    >
                      ✕
                    </button>
                  </td>
                  <td>
                    <NumberInput
                      def={def}
                      field={f}
                      onCommit={(value) => dispatch(editField({ index, form, key: def.key, value, defs }))}
                    />
                    {f?.status !== "ok" && f?.message && <div className={`review-note ${f.status}`}>{f.message}</div>}
                    {f?.status === "ok" && f?.message && <div className="review-note ok">{f.message}</div>}
                    {f?.warning && <div className="review-note warning">⚠️ {f.warning}</div>}
                    {(f?.status === "invalid" || f?.status === "ambiguous") && (f.options?.length ?? 0) > 0 && (
                      <div className="review-chips">
                        {f.options!.map((o) => (
                          <button
                            key={String(o)}
                            className="option-chip"
                            onClick={() => dispatch(editField({ index, form, key: def.key, value: String(o), defs }))}
                          >
                            Use {o} {def.unit}
                          </button>
                        ))}
                      </div>
                    )}
                  </td>
                </tr>
              );
            }),
            // Time slot / Depth for this reading
            ...choiceFields(defs, form).map((def) => {
              const f = draft.fields[def.key];
              const status = f?.status ?? "missing";
              return (
                <tr key={def.key} className="review-subrow">
                  <td>{def.label}</td>
                  <td>
                    <div className="review-edit">
                      <span className="review-icon">{status === "ok" ? "" : STATUS_ICON[status]}</span>
                      <select
                        className={`form-input review-input status-${status}`}
                        value={f?.value == null ? "" : String(f.value)}
                        onChange={(e) => dispatch(editField({ index, form, key: def.key, value: e.target.value, defs }))}
                        aria-label={`${defs[form].label} ${def.label}`}
                      >
                        <option value="">{def.required ? "Select…" : "— not given —"}</option>
                        {(def.options ?? []).map((o) => (
                          <option key={o} value={o}>
                            {o}
                          </option>
                        ))}
                      </select>
                    </div>
                    {f?.message && <div className={`review-note ${status}`}>{f.message}</div>}
                  </td>
                </tr>
              );
            }),
          ])}
        </tbody>
      </table>

      {missingForms.length > 0 && (
        <div className="review-add">
          {missingForms.map((form) => (
            <button
              key={form}
              className="link-btn"
              onClick={() => dispatch(editField({ index, form, key: numberFields(defs, form)[0].key, value: "", defs }))}
            >
              + Add {defs[form].label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/**
 * The review card inside the chat. With several ponds it pages through them one at a time:
 * "Save P1 · 1 of 3" checks a pond (nothing is written yet), the bar shows "1 of 3 saved", and
 * "Save all" appears once every pond is checked; it writes all of them together.
 */
export function ReviewMessage() {
  const dispatch = useDispatch();
  const { drafts, ready, issues, saving, saveError, reviewOpen } = useSelector((s: RootState) => s.draft);
  const isStreaming = useSelector((s: RootState) => s.chat.isStreaming);
  const pending = useSelector((s: RootState) => s.chat.pendingQuestion);
  const { data: defs } = useGetFormsQuery();
  const { save, cancel } = useSaveDraft();
  const [page, setPage] = useState(0);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const cardRef = useRef<HTMLDivElement>(null);
  // Going to another pond (chip, ‹ ›, after "Save P1"): show that pond from its top.
  const firstPage = useRef(true);
  useEffect(() => {
    if (firstPage.current) {
      firstPage.current = false;
      return;
    }
    cardRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [page]);

  const withForms = drafts.filter((d) => d.forms.length > 0);
  const complete = !!defs && withForms.length > 0 && ready;
  useEffect(() => {
    if (complete && !reviewOpen) dispatch(openReview());
  }, [complete, reviewOpen, dispatch]);

  // The review appears only after all details are asked; once open it stays while editing.
  if (!defs || withForms.length === 0 || !(reviewOpen || complete)) return null;

  const total = drafts.length;
  const many = total > 1;
  const current = Math.min(page, total - 1);
  const pendingEntry = pending ? (pending.entry ?? 0) : null;

  // Medium-confidence items to double-check, per pond.
  const toCheckOf = (i: number) =>
    assessDraft(drafts[i], defs)
      .toConfirm.filter((c) => c.kind !== "number")
      .map((c) => c.reason || (c.kind === "pond" ? `Pond ${drafts[i].pond.value}` : c.kind));
  const toCheckCount = drafts.reduce((n, _, i) => n + toCheckOf(i).length, 0);

  const unique = <T,>(xs: T[], key: (x: T) => string) => xs.filter((x, i) => xs.findIndex((y) => key(y) === key(x)) === i);
  const corrections = unique(drafts.flatMap((d) => d.corrections ?? []), (c) => `${c.from}>${c.to}`);
  const outOfScope = unique(drafts.flatMap((d) => d.out_of_scope ?? []), (x) => x);
  const unassignedCount = drafts.reduce((n, d) => n + (d.unassigned?.length ?? 0), 0);
  const hasDuplicate = drafts.some((_, i) => isDuplicate(drafts, i));
  const canSave = complete && !hasDuplicate;
  const busy = saving || isStreaming;

  // ---- one pond only: the plain card ----
  if (!many) {
    const toCheck = toCheckOf(0);
    return (
      <div className={`review-card ${canSave ? "" : "not-ready"}`}>
        <div className="review-title">
          {canSave ? "📋 Review before saving" : "📋 Draft – needs attention"}
          {canSave && toCheck.length === 0 && <span className="confidence-chip high">✅ Looks good</span>}
          {canSave && toCheck.length > 0 && <span className="confidence-chip medium">🟡 Please double-check</span>}
          <span className="review-hint">You can edit any value here</span>
        </div>
        <PondSection index={0} />
        <Notes corrections={corrections} outOfScope={outOfScope} />
        {!ready && issues.length > 0 && (
          <div className="review-blocked">
            {unassignedCount > 0 && issues.length === unassignedCount
              ? "Say what the unclear number is (DO or temperature) to enable Save."
              : `Fix the ${issues.length === 1 ? "item" : `${issues.length} items`} marked to enable Save.`}
          </div>
        )}
        {canSave && toCheck.length > 0 && <CheckList items={toCheck} />}
        <div className="review-actions">
          <button className="btn btn-save" disabled={!canSave || busy} onClick={() => save(defs)}>
            {saving ? "Saving…" : "Save"}
          </button>
          <button className="btn btn-cancel" disabled={saving} onClick={() => cancel()}>
            Cancel
          </button>
        </div>
        {saveError && <div className="save-error">{saveError}</div>}
      </div>
    );
  }

  // ---- several ponds: one page per pond, Save all at the end ----
  const done = drafts.filter((d) => d.reviewed).length;
  const allDone = done === total;
  const shown = drafts[current];
  const shownName = shown.pond.value ?? "this pond";
  const shownReady = pondReady(drafts, current, defs, pendingEntry);
  const shownCheck = toCheckOf(current);
  const shownIssues = validateDraft(shown, defs).issues;

  /** After checking the pond on page `from`, go to the next pond not checked yet. */
  const nextOpen = (from: number) => {
    const open = [...drafts.keys()].filter((i) => i !== from && !drafts[i].reviewed);
    return open.find((i) => i > from) ?? open[0] ?? from;
  };
  const checkShown = () => {
    dispatch(setReviewed({ index: current, value: true }));
    setPage(nextOpen(current));
  };

  return (
    <div ref={cardRef} className="review-card review-paged">
      <div className="review-title">
        📋 Review before saving
        {toCheckCount === 0 && canSave && <span className="confidence-chip high">✅ Looks good</span>}
        {toCheckCount > 0 && <span className="confidence-chip medium">🟡 Please double-check</span>}
      </div>

      {/* Progress: 1 of 3 saved */}
      <div className="review-progress" aria-label={`${done} of ${total} ponds saved`}>
        <div className="review-progress-bar">
          {drafts.map((d, i) => (
            <span key={i} className={`seg ${d.reviewed ? "done" : ""} ${i === current ? "current" : ""}`} />
          ))}
        </div>
        <span className="review-progress-text">
          <b>{done}</b> of <b>{total}</b> saved
        </span>
      </div>

      {/* One chip per pond */}
      <div className="review-tabs" role="tablist">
        {drafts.map((d, i) => {
          const name = d.pond.value ?? "No pond";
          const state = d.reviewed ? "saved" : pondReady(drafts, i, defs, pendingEntry) ? "ready" : "fix";
          const icon = state === "saved" ? "✅" : state === "fix" ? "⚠️" : "";
          return (
            <button
              key={i}
              role="tab"
              aria-selected={i === current}
              className={`review-tab ${state} ${i === current ? "active" : ""}`}
              onClick={() => setPage(i)}
              title={state === "saved" ? `${name} is done` : state === "fix" ? `${name} needs a fix` : `${name} is ready`}
            >
              {icon && <span>{icon}</span>} {name}
            </button>
          );
        })}
      </div>

      <div className="review-page-head">
        <span>
          Pond {current + 1} of {total}
        </span>
        <button
          className="link-btn review-remove"
          title={`Remove ${shownName} from this save`}
          onClick={() => {
            dispatch(removeDraft({ index: current, defs }));
            setPage(Math.max(0, current - (current === total - 1 ? 1 : 0)));
          }}
        >
          ✕ Remove pond
        </button>
      </div>

      {shown.reviewed ? (
        <div className="review-saved">
          <div className="review-saved-title">✅ {shownName} done</div>
          {shown.pond.location && <div className="review-hint">{shown.pond.location}</div>}
          <div className="review-saved-values">{summarizeDraft(shown, defs)}</div>
          <button className="link-btn review-edit-again" onClick={() => dispatch(setReviewed({ index: current, value: false }))}>
            ✏️ Edit {shownName}
          </button>
        </div>
      ) : (
        <>
          <PondSection key={`${current}-${shown.pond.value ?? "none"}`} index={current} />
          {!isDuplicate(drafts, current) && shownIssues.length > 0 && (
            <div className="review-blocked">
              Fix the {shownIssues.length === 1 ? "item" : `${shownIssues.length} items`} marked to save {shownName}.
            </div>
          )}
          {shownCheck.length > 0 && <CheckList items={shownCheck} />}
        </>
      )}

      {current === 0 && <Notes corrections={corrections} outOfScope={outOfScope} />}

      {/* ‹ Save P3 · 2 of 3 › - checks this pond only, nothing is written yet */}
      {!allDone && (
        <div className="review-pager">
          <button className="btn btn-cancel btn-nav" disabled={current === 0} onClick={() => setPage(current - 1)} aria-label="Previous pond">
            ‹
          </button>
          {shown.reviewed ? (
            <button className="btn btn-cancel review-pager-main" onClick={() => setPage(nextOpen(current))}>
              Next pond ›
            </button>
          ) : (
            <button
              className="btn btn-save review-pager-main"
              disabled={!shownReady || busy}
              title={shownReady ? `Mark ${shownName} as done` : `Fix the items marked for ${shownName} first`}
              onClick={checkShown}
            >
              💾 Save {shownName} · {done + 1} of {total}
            </button>
          )}
          <button
            className="btn btn-cancel btn-nav"
            disabled={current === total - 1}
            onClick={() => setPage(current + 1)}
            aria-label="Next pond"
          >
            ›
          </button>
        </div>
      )}

      <div className="review-actions">
        {allDone && (
          <button
            className="btn btn-save btn-save-all"
            disabled={!canSave || busy}
            title="Write all ponds to the database"
            onClick={() => save(defs)}
          >
            {saving ? "Saving…" : `💾 Save all (${total} ponds)`}
          </button>
        )}
        <button
          className="btn btn-cancel"
          disabled={saving || confirmCancel}
          onClick={() => (done > 0 ? setConfirmCancel(true) : cancel())}
        >
          Cancel
        </button>
      </div>
      {confirmCancel && done > 0 && (
        <div className="review-confirm" role="alertdialog" aria-label="Discard all ponds?">
          <div>
            {joinNames(drafts.filter((d) => d.reviewed).map((d) => d.pond.value ?? "a pond"))}{" "}
            {done === 1 ? "is" : "are"} marked as saved but not stored yet. Discard all {total} ponds?
          </div>
          <div className="review-actions">
            <button className="btn btn-save" autoFocus onClick={() => setConfirmCancel(false)}>
              Keep reviewing
            </button>
            <button
              className="btn btn-danger"
              onClick={() => {
                setConfirmCancel(false);
                cancel(drafts.map((d) => d.pond.value ?? "a pond"));
              }}
            >
              Discard all
            </button>
          </div>
        </div>
      )}
      {!allDone && (
        <div className="review-hint review-save-all-hint">
          Save all appears after all {total} ponds are saved one by one ({total - done} to go).
        </div>
      )}
      {hasDuplicate && (
        <div className="review-blocked">The same pond is listed twice. Change the pond or remove one to save.</div>
      )}
      {saveError && <div className="save-error">{saveError}</div>}
    </div>
  );
}

function CheckList({ items }: { items: string[] }) {
  return (
    <div className="review-check">
      Please check before saving:
      <ul>
        {items.map((c, i) => (
          <li key={i}>{c}</li>
        ))}
      </ul>
    </div>
  );
}

function Notes({ corrections, outOfScope }: { corrections: Array<{ from: string; to: string }>; outOfScope: string[] }) {
  if (!corrections.length && !outOfScope.length) return null;
  return (
    <div className="review-info">
      {corrections.length > 0 && <div>Spelling understood: {corrections.map((c) => `"${c.from}" → ${c.to}`).join(", ")}</div>}
      {outOfScope.length > 0 && <div>Ignored (not supported yet): {outOfScope.join(", ")}</div>}
    </div>
  );
}
