import { TubeRoutes } from "./TubeRoutes";
import { ProvenancePanel } from "./Provenance";
import { ClinicalReview } from "./ClinicalReview";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  Activity,
  ArrowRight,
  Cable,
  CircleAlert,
  Clock3,
  FlaskConical,
  Layers3,
  RefreshCw,
  Search,
} from "lucide-react";
import {
  careRequest,
  facilityPath,
  type Action,
  type Assignment,
  type Dashboard,
} from "./api";
import { elapsed, label, oldest, time } from "./presentation";
import { FacilitySetup, MappingApprovals } from "./Setup";

export function Chip({ value }: { value: string }) {
  return (
    <span className="lc-chip" data-status={value}>
      {label(value)}
    </span>
  );
}
export function Table({
  heads,
  children,
  empty,
}: {
  heads: string[];
  children: ReactNode;
  empty: string;
}) {
  return (
    <div className="lc-scroll">
      <table>
        <thead>
          <tr>
            {heads.map((h) => (
              <th key={h}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
      {(!children || (Array.isArray(children) && !children.length)) && (
        <p className="lc-empty">{empty}</p>
      )}
    </div>
  );
}
function Metric({
  title,
  value,
  icon,
}: {
  title: string;
  value: ReactNode;
  icon: ReactNode;
}) {
  return (
    <div className="lc-metric">
      <div>
        {title}
        {icon}
      </div>
      <strong>{value}</strong>
    </div>
  );
}
function orderLink(facility: string, assignment: Assignment) {
  const requests = new Set(
    [
      assignment.service_request_id,
      ...assignment.assays.map((a) =>
        typeof a === "object" ? a.service_request_id : undefined,
      ),
    ].filter((id): id is string => !!id),
  );
  if (!requests.size) return null;
  return Array.from(requests).map((id, i) => (
    <a
      className="lc-order-link"
      key={id}
      href={`/facility/${encodeURIComponent(facility)}/service_requests/${encodeURIComponent(id)}`}
    >
      Open CARE order {requests.size > 1 ? i + 1 : ""}
      <ArrowRight size={13} />
    </a>
  ));
}
const tabs = [
  "Bench overview",
  "Worklist",
  "Clinical review",
  "Mapping approvals",
  "Facility setup",
] as const;
export function LabConsole({ facility }: { facility: string }) {
  const [tab, setTab] = useState<(typeof tabs)[number]>(tabs[0]);
  const [data, setData] = useState<Dashboard>();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [stamp, setStamp] = useState<string>();
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("");
  const [report, setReport] = useState("");
  const [decision, setDecision] = useState<{
    id: string;
    type: "resolve" | "rerun";
    title: string;
    uncertain?: boolean;
  }>();
  const [reason, setReason] = useState("");
  const sequence = useRef(0);
  const load = useCallback(async () => {
    const seq = ++sequence.current;
    setRefreshing(true);
    try {
      const next = await careRequest<Dashboard>(
        facilityPath(facility, "dashboard/"),
      );
      if (seq !== sequence.current) return;
      setData(next);
      setError("");
      setStamp(new Date().toISOString());
    } catch (e) {
      if (seq === sequence.current) {
        setError(e instanceof Error ? e.message : "CARE is unreachable.");
        setData(undefined);
      }
    } finally {
      if (seq === sequence.current) setRefreshing(false);
    }
  }, [facility]);
  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), 30000);
    return () => {
      sequence.current++;
      window.clearInterval(timer);
    };
  }, [load]);
  const act: Action = async (path, payload, message) => {
    setBusy(true);
    setNotice("");
    setError("");
    try {
      const result = await careRequest<Record<string, unknown>>(
        facilityPath(facility, path),
        { method: "POST", body: JSON.stringify(payload) },
      );
      setNotice(message);
      await load();
      return result ?? {};
    } catch (e) {
      setError(e instanceof Error ? e.message : "CARE is unreachable.");
      return undefined;
    } finally {
      setBusy(false);
    }
  };
  const name = (id: string) =>
    data?.devices.find((d) => d.id === id)?.name ?? "Unassigned";
  const open = data?.exceptions.filter((e) => e.open) ?? [];
  return (
    <div className="lc">
      <header className="lc-header">
        <div className="lc-heading-group">
          <span className="lc-mark">
            <FlaskConical />
          </span>
          <div>
            <span className="lc-context">Laboratory</span>
            <h1>Lab Connect</h1>
          </div>
          {data?.demo && <span className="lc-demo">Synthetic demo</span>}
        </div>
        <div className="lc-refresh">
          {stamp && (
            <small>
              Updated{" "}
              {new Date(stamp).toLocaleTimeString(undefined, {
                hour: "2-digit",
                minute: "2-digit",
              })}
            </small>
          )}
          <button
            className="lc-btn"
            disabled={refreshing || busy}
            onClick={() => void load()}
          >
            <RefreshCw size={15} /> Refresh
          </button>
        </div>
      </header>
      <nav aria-label="Lab Connect sections" className="lc-tabs">
        {tabs
          .filter((t) => t !== "Clinical review" || data?.permissions.review)
          .map((t) => (
            <button
              key={t}
              aria-current={t === tab ? "page" : undefined}
              onClick={() => {
                setTab(t);
                setDecision(undefined);
                setNotice("");
              }}
            >
              {t}
            </button>
          ))}
      </nav>
      {error && (
        <div role="alert" className="lc-alert">
          <CircleAlert size={17} />
          {error}
        </div>
      )}
      {notice && (
        <div role="status" className="lc-notice">
          {notice}
        </div>
      )}
      {!data && !error && <p role="status">Loading facility instruments…</p>}
      {data && (
        <fieldset disabled={busy} className="lc-body">
          {tab === "Bench overview" && (
            <>
              <div className="lc-metrics">
                <Metric
                  icon={<Cable />}
                  title="Bound instruments"
                  value={data.devices.length}
                />
                <Metric
                  icon={<Layers3 />}
                  title="Pending items"
                  value={data.devices.reduce(
                    (a, d) => a + (d.queue_depth ?? 0),
                    0,
                  )}
                />
                <Metric
                  icon={<Clock3 />}
                  title="Oldest pending"
                  value={elapsed(
                    oldest(data.devices.map((d) => d.oldest_pending)),
                  )}
                />
                <Metric
                  icon={<CircleAlert />}
                  title="Open exceptions"
                  value={open.length}
                />
              </div>
              <section className="lc-panel">
                <div className="lc-panel-head">
                  <h2>Instruments</h2>
                  <span className="lc-count">{data.devices.length}</span>
                </div>
                <Table
                  heads={[
                    "Instrument",
                    "Workflow",
                    "Qualification",
                    "Connection",
                    "Last receipt",
                    "Queue",
                  ]}
                  empty="No instruments have been assigned to this facility."
                >
                  {data.devices.map((d) => (
                    <tr key={d.id}>
                      <td>
                        <div className="lc-device">
                          <Activity size={17} />
                          <div>
                            <b>{d.name}</b>
                            <small>{d.profile}</small>
                          </div>
                        </div>
                      </td>
                      <td>{label(d.mode)}</td>
                      <td>
                        <Chip value={d.paused ? "paused" : d.status} />
                      </td>
                      <td>
                        <b>
                          {d.telemetry?.connected === undefined
                            ? "No telemetry"
                            : d.telemetry.connected
                              ? "Last reported connected"
                              : "Last reported disconnected"}
                        </b>
                        <small>
                          Gateway contact{" "}
                          {time(
                            data.gateways.find((g) => g.id === d.gateway_id)
                              ?.last_seen ?? null,
                          )}
                        </small>
                        <small>
                          Last message{" "}
                          {time(d.telemetry?.last_message_at ?? null)}
                        </small>
                        {d.telemetry?.last_error && (
                          <small>{label(d.telemetry.last_error)}</small>
                        )}
                      </td>
                      <td>{time(d.last_receipt)}</td>
                      <td>{d.queue_depth}</td>
                    </tr>
                  ))}
                </Table>
              </section>
              <section className="lc-panel">
                <div className="lc-panel-head">
                  <h2>Exceptions needing review</h2>
                  <span className="lc-count">{open.length}</span>
                </div>
                <Table
                  heads={["Instrument", "Issue", "Next step"]}
                  empty="No open exceptions."
                >
                  {open.map((e) => (
                    <tr key={e.id}>
                      <td>{name(e.device_id)}</td>
                      <td>
                        <b>{label(e.code)}</b>
                        {typeof e.detail === "string" && (
                          <small>{e.detail}</small>
                        )}
                        {e.detail &&
                        typeof e.detail === "object" &&
                        "message" in e.detail &&
                        typeof e.detail.message === "string" ? (
                          <small>{e.detail.message}</small>
                        ) : null}
                      </td>
                      <td>
                        {data.permissions.review && (
                          <button
                            className="lc-btn"
                            onClick={() => {
                              if (e.code === "clinical_review") {
                                setTab("Clinical review");
                                return;
                              }
                              setReason("");
                              setDecision({
                                id: e.id,
                                type: "resolve",
                                uncertain:
                                  !!e.assignment_id &&
                                  data.assignments.some(
                                    (a) =>
                                      a.id === e.assignment_id &&
                                      [
                                        "unknown",
                                        "reconciliation",
                                        "rejected",
                                      ].includes(a.status),
                                  ),
                                title: label(e.code),
                              });
                            }}
                          >
                            Review
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </Table>
              </section>
              <section className="lc-panel">
                <div className="lc-panel-head">
                  <h2>Recent receipts</h2>
                </div>
                <Table
                  heads={[
                    "Instrument",
                    "CARE receipt",
                    "Received",
                    "Processing",
                  ]}
                  empty="No result messages received."
                >
                  {data.receipts.map((r) => (
                    <tr key={r.id}>
                      <td>{name(r.device_id)}</td>
                      <td className="lc-mono">{r.id}</td>
                      <td>{time(r.received_at)}</td>
                      <td>
                        <Chip value={r.status} />
                      </td>
                    </tr>
                  ))}
                </Table>
              </section>
            </>
          )}
          {tab === "Worklist" && (
            <section className="lc-panel">
              <div className="lc-panel-head">
                <h2>Assigned work</h2>
                <span className="lc-count">{data.assignments.length}</span>
              </div>
              <div className="lc-filters">
                <label className="lc-search">
                  <Search size={16} />
                  <input
                    aria-label="Find accession"
                    placeholder="Find accession"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                  />
                </label>
                <select
                  aria-label="Filter instrument"
                  value={filter}
                  onChange={(e) => setFilter(e.target.value)}
                >
                  <option value="">All instruments</option>
                  {data.devices.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name}
                    </option>
                  ))}
                </select>
              </div>
              <Table
                heads={[
                  "Accession",
                  "Instrument / assays",
                  "Revision",
                  "Delivery evidence",
                  "Actions",
                ]}
                empty="No matching assignments."
              >
                {data.assignments
                  .filter(
                    (a) =>
                      (!filter || a.device_id === filter) &&
                      a.accession.toLowerCase().includes(search.toLowerCase()),
                  )
                  .map((a) => (
                    <tr key={a.id}>
                      <td>
                        <b className="lc-mono">{a.accession}</b>
                        {orderLink(facility, a)}
                        {Array.from(
                          new Map(
                            data.clinical_links
                              .filter(
                                (l) =>
                                  l.assignment_id === a.id &&
                                  l.observation__diagnostic_report__external_id,
                              )
                              .map((l) => [
                                l.observation__diagnostic_report__external_id,
                                l,
                              ]),
                          ).values(),
                        ).map((l) => (
                          <div
                            key={l.observation__diagnostic_report__external_id}
                          >
                            <a
                              key={
                                l.observation__diagnostic_report__external_id
                              }
                              className="lc-order-link"
                              href={`/facility/${facility}/patient/${l.observation__patient__external_id}/diagnostic_reports/${l.observation__diagnostic_report__external_id}`}
                            >
                              View CARE report
                              <ArrowRight size={13} />
                            </a>
                            <button
                              className="lc-order-link"
                              onClick={() =>
                                setReport(
                                  l.observation__diagnostic_report__external_id,
                                )
                              }
                            >
                              Result provenance
                            </button>
                          </div>
                        ))}
                      </td>
                      <td>
                        {name(a.device_id)}
                        <small>
                          {a.assays
                            .map((v) =>
                              typeof v === "string"
                                ? v
                                : (v.order_code ?? v.code),
                            )
                            .filter(Boolean)
                            .join(", ")}
                        </small>
                      </td>
                      <td>v{a.revision}</td>
                      <td>
                        <Chip value={a.status} />
                      </td>
                      <td>
                        <div className="lc-row">
                          {data.permissions.review &&
                            data.devices
                              .find((d) => d.id === a.device_id)
                              ?.capabilities.includes("push") &&
                            a.status === "available" && (
                              <button
                                className="lc-btn"
                                onClick={() =>
                                  void act(
                                    `assignments/${a.id}/send/`,
                                    {},
                                    "Order queued for delivery.",
                                  )
                                }
                              >
                                Queue order
                              </button>
                            )}
                          {data.permissions.review &&
                            ["completed", "reconciled", "rejected"].includes(
                              a.status,
                            ) && (
                              <button
                                className="lc-btn"
                                onClick={() => {
                                  setReason("");
                                  setDecision({
                                    id: a.id,
                                    type: "rerun",
                                    title: a.accession,
                                  });
                                }}
                              >
                                Request rerun
                              </button>
                            )}
                        </div>
                      </td>
                    </tr>
                  ))}
              </Table>
            </section>
          )}
          {tab === "Worklist" && report && (
            <ProvenancePanel
              facility={facility}
              report={report}
              close={() => setReport("")}
            />
          )}
          {tab === "Worklist" && (
            <TubeRoutes facility={facility} data={data} act={act} />
          )}
          {tab === "Clinical review" && (
            <ClinicalReview facility={facility} data={data} act={act} />
          )}
          {tab === "Mapping approvals" && (
            <MappingApprovals facility={facility} data={data} act={act} />
          )}
          {tab === "Facility setup" && <FacilitySetup data={data} act={act} />}
          {decision && (
            <section
              role="dialog"
              aria-modal="true"
              aria-labelledby="lc-decision"
              className="lc-modal"
            >
              <form
                className="lc-dialog"
                onSubmit={async (e) => {
                  e.preventDefault();
                  const result = await act(
                    decision.type === "resolve"
                      ? `exceptions/${decision.id}/resolve/`
                      : `assignments/${decision.id}/rerun/`,
                    {
                      reason: reason.trim(),
                      ...(decision.uncertain
                        ? {
                            disposition: new FormData(e.currentTarget).get(
                              "disposition",
                            ),
                          }
                        : {}),
                    },
                    decision.type === "resolve"
                      ? "Resolution recorded."
                      : "New run identity requested.",
                  );
                  if (result) setDecision(undefined);
                }}
              >
                <h2 id="lc-decision">
                  {decision.type === "resolve"
                    ? "Record resolution"
                    : "Authorize a new run"}
                </h2>
                <p>{decision.title}</p>
                {decision.uncertain && (
                  <label>
                    Confirmed bench outcome
                    <select name="disposition" defaultValue="" required>
                      <option value="">Choose the verified outcome</option>
                      <option value="performed">Assay was performed</option>
                      <option value="not_run">Assay was not performed</option>
                    </select>
                  </label>
                )}
                <label>
                  {decision.type === "resolve"
                    ? "What did you verify or correct?"
                    : "Reason for repeating this assay"}
                  <textarea
                    autoFocus
                    required
                    minLength={3}
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                  />
                </label>
                {error && <p role="alert">{error}</p>}
                <div className="lc-row">
                  <button
                    type="button"
                    className="lc-btn"
                    onClick={() => setDecision(undefined)}
                  >
                    Cancel
                  </button>
                  <button className="lc-primary" disabled={!reason.trim()}>
                    {decision.type === "resolve"
                      ? "Save decision"
                      : "Authorize rerun"}
                  </button>
                </div>
              </form>
            </section>
          )}
        </fieldset>
      )}
    </div>
  );
}
