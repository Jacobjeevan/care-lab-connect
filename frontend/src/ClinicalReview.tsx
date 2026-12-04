import { useEffect, useState } from "react";
import { careRequest, facilityPath, type Action, type Dashboard } from "./api";
import { Table } from "./LabConsole";
import { time } from "./presentation";

interface OpenCase {
  id: string;
  receipt_id: string;
  code: string;
  reason: string;
  device_id: string;
}
interface Preview {
  id: string;
  code: string;
  reason: string;
  source: {
    value: string;
    raw_value: string;
    comparator: string;
    unit: string;
    flags: string;
    status: string;
    reference_range: string;
    instrument_time: string;
  };
  original_value: { value?: string | number; unit?: { code: string } } | null;
  assignment_id: string | null;
  mapping_id: string | null;
  version?: number;
  can_reprocess: boolean;
  preview: string;
}
export function ClinicalReview({
  facility,
  data,
  act,
}: {
  facility: string;
  data: Dashboard;
  act: Action;
}) {
  const [rows, setRows] = useState<OpenCase[]>();
  const [selected, setSelected] = useState("");
  const [preview, setPreview] = useState<Preview>();
  const [action, setAction] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    if (!data.permissions.review) return;
    const controller = new AbortController();
    careRequest<OpenCase[]>(facilityPath(facility, "clinical/cases/"), {
      signal: controller.signal,
    })
      .then((r) => {
        setRows(r);
        setError("");
      })
      .catch((e) => {
        if (!controller.signal.aborted) {
          setRows(undefined);
          setError(e.message);
        }
      });
    return () => controller.abort();
  }, [facility, data]);
  useEffect(() => {
    setPreview(undefined);
    setAction("");
    if (!selected) return;
    const controller = new AbortController();
    careRequest<Preview>(
      facilityPath(facility, `clinical/cases/${selected}/`),
      { signal: controller.signal },
    )
      .then((r) => {
        setPreview(r);
        setError("");
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      });
    return () => controller.abort();
  }, [facility, selected]);
  return (
    <>
      <section className="lc-panel">
        <div className="lc-panel-head">
          <h2>Held clinical results</h2>
        </div>
        {error && (
          <p role="alert" className="lc-alert">
            {error}
          </p>
        )}
        {rows ? (
          <Table
            heads={["Instrument", "Assay", "Reason for review", "Action"]}
            empty="No clinical results await a decision."
          >
            {rows.map((r) => (
              <tr key={r.id}>
                <td>{data.devices.find((d) => d.id === r.device_id)?.name}</td>
                <td>{r.code}</td>
                <td>{r.reason}</td>
                <td>
                  <button className="lc-btn" onClick={() => setSelected(r.id)}>
                    Preview result
                  </button>
                </td>
              </tr>
            ))}
          </Table>
        ) : (
          !error && <p className="lc-empty">Loading clinical cases…</p>
        )}
      </section>
      {preview && (
        <section className="lc-panel">
          <div className="lc-panel-head">
            <h2>Decision for {preview.code}</h2>
          </div>
          <form
            className="lc-form"
            onSubmit={async (e) => {
              e.preventDefault();
              const note = String(
                new FormData(e.currentTarget).get("note") ?? "",
              ).trim();
              const result = await act(
                `clinical/cases/${preview.id}/`,
                { action, note, preview: preview.preview },
                "Clinical review decision recorded.",
              );
              if (result) setSelected("");
            }}
          >
            <p className="lc-full">{preview.reason}</p>
            <dl className="lc-preview lc-full">
              <div>
                <dt>Original CARE result</dt>
                <dd>
                  {preview.original_value?.value ?? "None"}{" "}
                  {preview.original_value?.unit?.code}
                </dd>
              </div>
              <div>
                <dt>Incoming result</dt>
                <dd>
                  {preview.source.comparator}
                  {preview.source.value || "Missing"} {preview.source.unit}
                </dd>
              </div>
              <div>
                <dt>Instrument flag</dt>
                <dd>{preview.source.flags || "—"}</dd>
              </div>
              <div>
                <dt>Reference interval</dt>
                <dd>{preview.source.reference_range || "—"}</dd>
              </div>
              <div>
                <dt>Source status</dt>
                <dd>{preview.source.status}</dd>
              </div>
              <div>
                <dt>Instrument time</dt>
                <dd>{time(preview.source.instrument_time)}</dd>
              </div>
            </dl>
            <label>
              Clinical decision
              <select
                value={action}
                onChange={(e) => setAction(e.target.value)}
                required
              >
                <option value="">Choose a decision</option>
                {preview.can_reprocess && (
                  <option value="reprocess">
                    Post using the previewed mapping
                  </option>
                )}
                <option value="document_amendment">
                  Document laboratory amendment
                </option>
                <option value="dismiss">Dismiss proposed result</option>
              </select>
            </label>
            <label>
              Review note or amendment reference
              <textarea required name="note" minLength={5} maxLength={1000} />
            </label>
            <div className="lc-full lc-row">
              <button
                className="lc-btn"
                type="button"
                onClick={() => setSelected("")}
              >
                Cancel
              </button>
              <button className="lc-primary" disabled={!action}>
                Record decision
              </button>
            </div>
          </form>
        </section>
      )}
    </>
  );
}
