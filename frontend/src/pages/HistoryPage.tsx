import { useState } from "react";
import { useDispatch } from "react-redux";
import {
  useGetFormsQuery,
  useGetPondsQuery,
  useGetReadingsQuery,
  useUpdateReadingMutation,
} from "../store/api/agentApi";
import { showToast } from "../store/slices/uiSlice";
import { checkNumber, choiceFields, numberFields } from "../utils/validate";
import type { Reading } from "../types";
import "./pages.css";

const rowKey = (r: Reading) => `${r.form}-${r.id}`;

/** Choice field of a form for a Reading column ("time_slot" -> do_time_slot / temp_time_slot). */
const choiceDef = (defs: ReturnType<typeof useGetFormsQuery>["data"], form: string, column: "time_slot" | "depth") =>
  defs ? choiceFields(defs, form).find((f) => f.key.endsWith(`_${column}`)) : undefined;

/** One saved reading in edit mode: value, pond, time slot, depth. Location follows the pond. */
function EditRow({ reading, onDone }: { reading: Reading; onDone: () => void }) {
  const dispatch = useDispatch();
  const { data: defs } = useGetFormsQuery();
  const { data: ponds = [] } = useGetPondsQuery();
  const [updateReading, { isLoading }] = useUpdateReadingMutation();
  const [value, setValue] = useState(String(reading.value));
  const [pond, setPond] = useState(reading.pond);
  const [timeSlot, setTimeSlot] = useState(reading.time_slot ?? "");
  const [depth, setDepth] = useState(reading.depth ?? "");
  const [serverError, setServerError] = useState<string | null>(null);

  const def = defs ? numberFields(defs, reading.form)[0] : undefined;
  const check = def ? checkNumber(value, def) : { status: "ok" as const };
  const location = ponds.find((p) => p.name === pond)?.location ?? "—";
  const slotDef = choiceDef(defs, reading.form, "time_slot");
  const depthDef = choiceDef(defs, reading.form, "depth");
  // Old readings may have no time slot: only required once the user touches slot/depth.
  const extrasChanged = timeSlot !== (reading.time_slot ?? "") || depth !== (reading.depth ?? "");
  const slotMissing = extrasChanged && !!slotDef?.required && !timeSlot;
  const changed = Number(value) !== reading.value || pond !== reading.pond || extrasChanged;
  const canSave = check.status === "ok" && changed && !slotMissing && !isLoading;

  const save = async () => {
    setServerError(null);
    try {
      const res = await updateReading({
        form: reading.form, id: reading.id, value: Number(value), pond,
        ...(extrasChanged ? { time_slot: timeSlot || null, depth: depth || null } : {}),
      }).unwrap();
      dispatch(showToast({ text: res.warning ? `Updated. ⚠️ ${res.warning}` : "Reading updated", kind: "success" }));
      onDone();
    } catch (e) {
      const detail = (e as { data?: { detail?: unknown } })?.data?.detail;
      setServerError(typeof detail === "string" ? detail : "Could not update the reading.");
    }
  };

  return (
    <tr className="history-edit-row">
      <td style={{ whiteSpace: "nowrap" }}>{new Date(reading.recorded_at).toLocaleString()}</td>
      <td>
        <span className={`form-badge ${reading.form.toLowerCase()}`}>{reading.form}</span>
      </td>
      <td>
        <select className="form-input history-input" value={pond} onChange={(e) => setPond(e.target.value)} aria-label="Pond">
          {ponds.map((p) => (
            <option key={p.id} value={p.name}>
              {p.name}
            </option>
          ))}
        </select>
      </td>
      <td style={{ color: "var(--text-secondary)" }}>{location}</td>
      <td>
        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <input
            className={`form-input history-input status-${check.status}`}
            inputMode="decimal"
            value={value}
            onChange={(e) => setValue(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && canSave) save();
              if (e.key === "Escape") onDone();
            }}
            aria-label="Value"
            autoFocus
          />
          <span className="unit">{reading.unit}</span>
        </div>
        {check.status !== "ok" && "error" in check && <div className="review-note invalid">{check.error}</div>}
        {check.status === "ok" && "warning" in check && check.warning && (
          <div className="review-note warning">⚠️ {check.warning}</div>
        )}
        {serverError && <div className="review-note invalid">{serverError}</div>}
      </td>
      {([
        [slotDef, timeSlot, setTimeSlot],
        [depthDef, depth, setDepth],
      ] as const).map(([d, v, set], i) => (
        <td key={i}>
          <select className="form-input history-input" value={v} onChange={(e) => set(e.target.value)} aria-label={d?.label}>
            <option value="">{d?.required ? "Select…" : "—"}</option>
            {(d?.options ?? []).map((o) => (
              <option key={o} value={o}>
                {o}
              </option>
            ))}
          </select>
          {i === 0 && slotMissing && <div className="review-note invalid">Please choose a time slot.</div>}
        </td>
      ))}
      <td colSpan={2} style={{ color: "var(--text-secondary)", fontSize: 13 }}>
        {reading.raw_text || "—"}
      </td>
      <td>
        <div className="history-actions">
          <button className="btn btn-save btn-sm" disabled={!canSave} onClick={save}>
            {isLoading ? "Saving…" : "Save"}
          </button>
          <button className="btn btn-cancel btn-sm" disabled={isLoading} onClick={onDone}>
            Cancel
          </button>
        </div>
      </td>
    </tr>
  );
}

export function HistoryPage() {
  const { data: readings = [], isLoading, isError, refetch } = useGetReadingsQuery();
  const [editing, setEditing] = useState<string | null>(null);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <span className="panel-subtitle">Saved DO and temperature readings (newest first) · click ✎ to correct one</span>
        <button className="btn btn-cancel" onClick={() => refetch()}>
          ↻ Refresh
        </button>
      </div>
      <div className="history-card">
        {isLoading ? (
          <div className="empty-state">Loading…</div>
        ) : isError ? (
          <div className="empty-state">Could not load readings. Is the backend running?</div>
        ) : readings.length === 0 ? (
          <div className="empty-state">No readings saved yet. Tap 💬 at the bottom right to log one.</div>
        ) : (
          <table className="history-table">
            <thead>
              <tr>
                <th>Time</th>
                <th>Form</th>
                <th>Pond</th>
                <th>Location</th>
                <th>Value</th>
                <th>Time slot</th>
                <th>Depth</th>
                <th>Entered as</th>
                <th>LLM</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {readings.map((r) =>
                editing === rowKey(r) ? (
                  <EditRow key={rowKey(r)} reading={r} onDone={() => setEditing(null)} />
                ) : (
                  <tr key={rowKey(r)}>
                    <td style={{ whiteSpace: "nowrap" }}>{new Date(r.recorded_at).toLocaleString()}</td>
                    <td>
                      <span className={`form-badge ${r.form.toLowerCase()}`}>{r.form}</span>
                    </td>
                    <td>{r.pond}</td>
                    <td>{r.pond_location}</td>
                    <td style={{ whiteSpace: "nowrap" }}>
                      <strong>{r.value}</strong> {r.unit}
                      {r.edited && (
                        <span className="edited-tag" title="Corrected from Readings History">
                          edited
                        </span>
                      )}
                    </td>
                    <td style={{ whiteSpace: "nowrap" }}>{r.time_slot ?? "—"}</td>
                    <td>{r.depth ?? "—"}</td>
                    <td style={{ color: "var(--text-secondary)", fontSize: 13 }}>{r.raw_text || "—"}</td>
                    <td style={{ fontSize: 12, color: "var(--text-secondary)" }} title={r.model_used ?? undefined}>
                      {r.llm_provider ?? "—"}
                    </td>
                    <td>
                      <button
                        className="link-btn history-edit-btn"
                        title="Edit this reading"
                        aria-label="Edit"
                        disabled={editing !== null}
                        onClick={() => setEditing(rowKey(r))}
                      >
                        ✎ Edit
                      </button>
                    </td>
                  </tr>
                ),
              )}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
