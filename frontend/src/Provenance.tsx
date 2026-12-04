import { useEffect, useState } from "react";
import { careRequest, facilityPath } from "./api";
import { Table } from "./LabConsole";
import { time } from "./presentation";

interface Provenance {
  analyte_id: string;
  run_id: string;
  version: number;
  profile: string;
  mapping_id: string;
  received_at: string;
  source: {
    code: string;
    value: string;
    unit: string;
    comparator: string;
    flags: string;
    reference_range: string;
    status: string;
    instrument_time: string;
  };
}
export function ProvenancePanel({
  facility,
  report,
  close,
}: {
  facility: string;
  report: string;
  close: () => void;
}) {
  const [rows, setRows] = useState<Provenance[]>();
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setRows(undefined);
    setError("");
    careRequest<Provenance[]>(
      facilityPath(
        facility,
        "clinical/provenance/?report=" + encodeURIComponent(report),
      ),
      { signal: controller.signal },
    )
      .then(setRows)
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      });
    return () => controller.abort();
  }, [facility, report]);
  return (
    <section className="lc-panel">
      <div className="lc-panel-head">
        <h2>Instrument result provenance</h2>
        <button className="lc-btn" onClick={close}>
          Close
        </button>
      </div>
      {error && (
        <p role="alert" className="lc-alert">
          {error}
        </p>
      )}
      {rows ? (
        <Table
          heads={[
            "Assay / run",
            "Source value",
            "Interval / flag",
            "Source status",
            "Instrument time / receipt",
            "Profile / mapping revision",
          ]}
          empty="No instrument provenance for this report."
        >
          {rows.map((r) => (
            <tr key={r.analyte_id}>
              <td>
                {r.source.code}
                <small>{r.run_id}</small>
              </td>
              <td>
                {r.source.comparator}
                {r.source.value} {r.source.unit}
              </td>
              <td>
                {r.source.reference_range} · {r.source.flags}
              </td>
              <td>{r.source.status}</td>
              <td>
                {time(r.source.instrument_time)}
                <small>{time(r.received_at)}</small>
              </td>
              <td>
                {r.profile}
                <small>
                  Work v{r.version} · Mapping {r.mapping_id}
                </small>
              </td>
            </tr>
          ))}
        </Table>
      ) : (
        !error && <p className="lc-empty">Loading provenance…</p>
      )}
    </section>
  );
}
