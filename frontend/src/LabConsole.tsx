import { AutomationOverview, MachineSetup } from "./MachineSetup";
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
  CheckCircle2,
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

import {
  Alert,
  AlertDescription,
  Badge,
  Button,
  Card,
  CardHeader,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  Field,
  FieldLabel,
  Input,
  NativeSelect,
  NativeSelectOption,
  PageTitle,
  Table as CareTable,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  Textarea,
} from "./care-ui";

function statusVariant(status: string) {
  switch (status) {
    case "posted":
    case "completed":
    case "bench_verified":
    case "acknowledged":
    case "reconciled":
      return "success";
    case "unknown":
    case "sent_unknown":
    case "reconciliation":
    case "paused":
      return "warning";
    case "rejected":
    case "revoked":
      return "destructive";
    case "simulated":
    case "available":
    case "pending":
    case "delivery_pending":
      return "info";
    default:
      return "neutral";
  }
}

export function Chip({ value }: { value: string }) {
  return (
    <Badge size="sm" variant={statusVariant(value)}>
      {label(value)}
    </Badge>
  );
}

export function Table({
  heads,
  children,
  empty,
  stackOnSmall,
}: {
  heads: string[];
  children: ReactNode;
  empty: string;
  stackOnSmall?: boolean;
}) {
  return (
    <CareTable className={stackOnSmall ? "lc-mobile-table" : undefined}>
      <TableHeader>
        <TableRow>
          {heads.map((h) => (
            <TableHead key={h} scope="col">
              {h}
            </TableHead>
          ))}
        </TableRow>
      </TableHeader>
      <TableBody>
        {!children || (Array.isArray(children) && !children.length) ? (
          <TableRow>
            <TableCell colSpan={heads.length} className="lc-empty">
              {empty}
            </TableCell>
          </TableRow>
        ) : (
          children
        )}
      </TableBody>
    </CareTable>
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
    <Card size="sm" className="lc-metric">
      <div className="lc-metric-label">
        {title}
        {icon}
      </div>
      <strong>{value}</strong>
    </Card>
  );
}
function orderLink(
  origin: string | null,
  facility: string,
  assignment: Assignment,
) {
  if (!origin) return null;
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
      referrerPolicy="no-referrer"
      href={`${origin}/facility/${encodeURIComponent(facility)}/service_requests/${encodeURIComponent(id)}`}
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
  "Machine setup",
  "Mapping approvals",
  "Facility setup",
] as const;
type Section = (typeof tabs)[number];
const sectionKey = (section: Section) =>
  section.toLowerCase().replaceAll(" ", "-");

function currentSection(): Section {
  const key = new URL(window.location.href).searchParams.get("tab");
  return tabs.find((section) => sectionKey(section) === key) ?? tabs[0];
}

export function LabConsole({
  facility,
  careWebOrigin,
  operatorId,
  title = "Lab Connect",
}: {
  facility: string;
  careWebOrigin: string | null;
  operatorId?: string;
  title?: string;
}) {
  const [requestedTab, setRequestedTab] = useState<Section>(currentSection);
  const decisionTrigger = useRef<HTMLElement | null>(null);
  const [data, setData] = useState<Dashboard>();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [stamp, setStamp] = useState<string>();
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("");
  const [report, setReport] = useState("");
  const [commissionDevice, setCommissionDevice] = useState<string>();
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
        setError(
          e instanceof Error ? e.message : "Lab Connect is unreachable.",
        );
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
      setError(e instanceof Error ? e.message : "Lab Connect is unreachable.");
      return undefined;
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => {
    const previousTitle = document.title;
    document.title = title;
    const onBack = () => {
      setRequestedTab(currentSection());
      setDecision(undefined);
      setNotice("");
    };
    window.addEventListener("popstate", onBack);
    return () => {
      document.title = previousTitle;
      window.removeEventListener("popstate", onBack);
    };
  }, [title]);

  const tab =
    (requestedTab === "Clinical review" && data && !data.permissions.review) ||
    (requestedTab === "Machine setup" && data && !data.activity_setup)
      ? tabs[0]
      : requestedTab;
  const setTab = (section: Section) => {
    if (section !== requestedTab) {
      const url = new URL(window.location.href);
      if (section === tabs[0]) url.searchParams.delete("tab");
      else url.searchParams.set("tab", sectionKey(section));
      window.history.pushState(window.history.state, "", url);
      setRequestedTab(section);
    }
    setDecision(undefined);
    setNotice("");
  };
  const name = (id: string) =>
    data?.devices.find((d) => d.id === id)?.name ?? "Unassigned";
  const open = data?.exceptions.filter((e) => e.open) ?? [];
  return (
    <div className="lc">
      <header className="lc-header">
        <div className="lc-heading-group">
          <PageTitle>Lab Connect</PageTitle>
          {data?.demo && (
            <Badge variant="warning" size="sm">
              Synthetic demo
            </Badge>
          )}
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
          <Button
            variant="outline"
            size="sm"
            disabled={refreshing || busy}
            onClick={() => void load()}
          >
            <RefreshCw size={15} /> Refresh
          </Button>
        </div>
      </header>
      <Tabs
        className="lc-sections"
        value={tab}
        onValueChange={(value) => {
          const section = tabs.find((t) => t === value);
          if (section) setTab(section);
        }}
      >
        <div className="lc-tab-strip">
          <TabsList variant="line" aria-label="Lab Connect sections">
            {tabs
              .filter(
                (t) =>
                  (t !== "Clinical review" || data?.permissions.review) &&
                  (t !== "Machine setup" || data?.activity_setup),
              )
              .map((t) => (
                <TabsTrigger key={t} value={t}>
                  {t}
                </TabsTrigger>
              ))}
          </TabsList>
        </div>
        {error && (
          <Alert variant="destructive">
            <CircleAlert size={17} />
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}
        {notice && (
          <Alert variant="success" role="status">
            <CheckCircle2 aria-hidden="true" />
            <AlertDescription>{notice}</AlertDescription>
          </Alert>
        )}
        {!data && !error && <p role="status">Loading facility instruments…</p>}
        {data && (
          <fieldset disabled={busy} className="lc-body">
            <TabsContent value="Bench overview" className="lc-stack">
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
              {data.activity_setup && (
                <AutomationOverview
                  data={data}
                  onSetup={() => setTab("Machine setup")}
                />
              )}
              <section className="lc-section">
                <Card className="lc-panel">
                  <CardHeader className="lc-panel-head">
                    <h2>Instruments</h2>
                    <Badge variant="neutral" counter size="sm">
                      {data.devices.length}
                    </Badge>
                  </CardHeader>
                  <Table
                    heads={[
                      "Instrument",
                      "Workflow",
                      "Qualification",
                      "Connection",
                      "Last receipt",
                      "Queue",
                    ]}
                    stackOnSmall
                    empty="No instruments have been assigned to this facility."
                  >
                    {data.devices.map((d) => (
                      <TableRow key={d.id}>
                        <TableCell data-label="Instrument">
                          <div className="lc-device">
                            <Activity size={17} />
                            <div>
                              <b>{d.name}</b>
                              <small>{d.profile}</small>
                            </div>
                          </div>
                        </TableCell>
                        <TableCell data-label="Workflow">
                          {label(d.mode)}
                        </TableCell>
                        <TableCell data-label="Qualification">
                          <Chip value={d.paused ? "paused" : d.status} />
                        </TableCell>
                        <TableCell data-label="Connection">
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
                        </TableCell>
                        <TableCell data-label="Last receipt">
                          {time(d.last_receipt)}
                        </TableCell>
                        <TableCell data-label="Queue">
                          {d.queue_depth}
                        </TableCell>
                      </TableRow>
                    ))}
                  </Table>
                </Card>
              </section>
              <section className="lc-section">
                <Card className="lc-panel">
                  <CardHeader className="lc-panel-head">
                    <h2>Exceptions needing review</h2>
                    <Badge variant="neutral" counter size="sm">
                      {open.length}
                    </Badge>
                  </CardHeader>
                  <Table
                    heads={["Instrument", "Issue", "Next step"]}
                    empty="No open exceptions."
                  >
                    {open.map((e) => (
                      <TableRow key={e.id}>
                        <TableCell>{name(e.device_id)}</TableCell>
                        <TableCell>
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
                        </TableCell>
                        <TableCell>
                          {data.permissions.review && (
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={(event) => {
                                decisionTrigger.current = event.currentTarget;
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
                            </Button>
                          )}
                        </TableCell>
                      </TableRow>
                    ))}
                  </Table>
                </Card>
              </section>
              <section className="lc-section">
                <Card className="lc-panel">
                  <CardHeader className="lc-panel-head">
                    <h2>Recent receipts</h2>
                  </CardHeader>
                  <Table
                    heads={["Instrument", "Receipt", "Received", "Processing"]}
                    empty="No result messages received."
                  >
                    {data.receipts.map((r) => (
                      <TableRow key={r.id}>
                        <TableCell>{name(r.device_id)}</TableCell>
                        <TableCell className="lc-mono">{r.id}</TableCell>
                        <TableCell>{time(r.received_at)}</TableCell>
                        <TableCell>
                          <Chip value={r.status} />
                        </TableCell>
                      </TableRow>
                    ))}
                  </Table>
                </Card>
              </section>
            </TabsContent>
            <TabsContent value="Worklist" className="lc-stack">
              <section className="lc-section">
                <Card className="lc-panel">
                  <CardHeader className="lc-panel-head">
                    <h2>Assigned work</h2>
                    <Badge variant="neutral" counter size="sm">
                      {data.assignments.length}
                    </Badge>
                  </CardHeader>
                  <div className="lc-filters">
                    <label className="lc-search">
                      <Search size={16} />
                      <Input
                        aria-label="Find accession"
                        placeholder="Find accession"
                        value={search}
                        onChange={(e) => setSearch(e.target.value)}
                      />
                    </label>
                    <NativeSelect
                      aria-label="Filter instrument"
                      value={filter}
                      onChange={(e) => setFilter(e.target.value)}
                    >
                      <NativeSelectOption value="">
                        All instruments
                      </NativeSelectOption>
                      {data.devices.map((d) => (
                        <NativeSelectOption key={d.id} value={d.id}>
                          {d.name}
                        </NativeSelectOption>
                      ))}
                    </NativeSelect>
                  </div>
                  <Table
                    heads={[
                      "Accession",
                      "Instrument / assays",
                      "Revision",
                      "Delivery evidence",
                      "Actions",
                    ]}
                    stackOnSmall
                    empty="No matching assignments."
                  >
                    {data.assignments
                      .filter(
                        (a) =>
                          (!filter || a.device_id === filter) &&
                          a.accession
                            .toLowerCase()
                            .includes(search.toLowerCase()),
                      )
                      .map((a) => (
                        <TableRow key={a.id}>
                          <TableCell data-label="Accession">
                            <b className="lc-mono">{a.accession}</b>
                            {orderLink(careWebOrigin, facility, a)}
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
                                key={
                                  l.observation__diagnostic_report__external_id
                                }
                              >
                                {careWebOrigin && (
                                  <a
                                    key={
                                      l.observation__diagnostic_report__external_id
                                    }
                                    className="lc-order-link"
                                    referrerPolicy="no-referrer"
                                    href={`${careWebOrigin}/facility/${encodeURIComponent(facility)}/patient/${encodeURIComponent(l.observation__patient__external_id)}/diagnostic_reports/${encodeURIComponent(l.observation__diagnostic_report__external_id)}`}
                                  >
                                    View CARE report
                                    <ArrowRight size={13} />
                                  </a>
                                )}
                                <Button
                                  variant="link"
                                  size="sm"
                                  className="lc-order-link"
                                  onClick={() =>
                                    setReport(
                                      l.observation__diagnostic_report__external_id,
                                    )
                                  }
                                >
                                  Result provenance
                                </Button>
                              </div>
                            ))}
                          </TableCell>
                          <TableCell data-label="Instrument / assays">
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
                          </TableCell>
                          <TableCell data-label="Revision">
                            v{a.revision}
                          </TableCell>
                          <TableCell data-label="Delivery evidence">
                            <Chip value={a.status} />
                          </TableCell>
                          <TableCell data-label="Actions">
                            <div className="lc-row">
                              {data.permissions.review &&
                                data.devices.some(
                                  (d) =>
                                    d.id === a.device_id &&
                                    d.capabilities.includes("push") &&
                                    (!d.automation ||
                                      d.automation.state === "legacy"),
                                ) &&
                                a.status === "available" && (
                                  <Button
                                    variant="outline"
                                    size="sm"
                                    onClick={() =>
                                      void act(
                                        `assignments/${a.id}/send/`,
                                        {},
                                        "Order queued for delivery.",
                                      )
                                    }
                                  >
                                    Queue order
                                  </Button>
                                )}
                              {data.permissions.review &&
                                [
                                  "completed",
                                  "reconciled",
                                  "rejected",
                                ].includes(a.status) && (
                                  <Button
                                    variant="outline"
                                    size="sm"
                                    onClick={(event) => {
                                      decisionTrigger.current =
                                        event.currentTarget;
                                      setReason("");
                                      setDecision({
                                        id: a.id,
                                        type: "rerun",
                                        title: a.accession,
                                      });
                                    }}
                                  >
                                    Request rerun
                                  </Button>
                                )}
                            </div>
                          </TableCell>
                        </TableRow>
                      ))}
                  </Table>
                </Card>
              </section>
              {report && (
                <ProvenancePanel
                  facility={facility}
                  report={report}
                  close={() => setReport("")}
                />
              )}
              <TubeRoutes facility={facility} data={data} act={act} />
            </TabsContent>
            {data.permissions.review && (
              <TabsContent value="Clinical review" className="lc-stack">
                <ClinicalReview facility={facility} data={data} act={act} />
              </TabsContent>
            )}
            {data.activity_setup && (
              <TabsContent value="Machine setup" className="lc-stack">
                <MachineSetup
                  data={data}
                  facility={facility}
                  act={act}
                  refresh={load}
                  onFacilitySetup={(machine) => {
                    setCommissionDevice(machine);
                    setTab("Facility setup");
                  }}
                />
              </TabsContent>
            )}
            <TabsContent value="Mapping approvals" className="lc-stack">
              <MappingApprovals
                facility={facility}
                data={data}
                act={act}
                onMachineSetup={() => setTab("Machine setup")}
              />
            </TabsContent>
            <TabsContent value="Facility setup" className="lc-stack">
              <FacilitySetup
                data={data}
                act={act}
                operatorId={operatorId}
                initialDevice={commissionDevice}
                onChooseActivities={
                  data.activity_setup
                    ? () => setTab("Machine setup")
                    : undefined
                }
              />
            </TabsContent>
          </fieldset>
        )}
      </Tabs>
      <Dialog
        open={!!decision}
        onOpenChange={(open) => {
          if (!open && !busy) setDecision(undefined);
        }}
      >
        {decision && (
          <DialogContent finalFocus={decisionTrigger}>
            <form
              className="lc-decision-form"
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
              <DialogHeader>
                <DialogTitle>
                  {decision.type === "resolve"
                    ? "Record resolution"
                    : "Authorize a new run"}
                </DialogTitle>
                <DialogDescription>{decision.title}</DialogDescription>
              </DialogHeader>
              {decision.uncertain && (
                <Field>
                  <FieldLabel htmlFor="lc-outcome">
                    Confirmed bench outcome
                  </FieldLabel>
                  <NativeSelect
                    id="lc-outcome"
                    name="disposition"
                    defaultValue=""
                    required
                  >
                    <NativeSelectOption value="">
                      Choose the verified outcome
                    </NativeSelectOption>
                    <NativeSelectOption value="performed">
                      Assay was performed
                    </NativeSelectOption>
                    <NativeSelectOption value="not_run">
                      Assay was not performed
                    </NativeSelectOption>
                  </NativeSelect>
                </Field>
              )}
              <Field>
                <FieldLabel htmlFor="lc-reason">
                  {decision.type === "resolve"
                    ? "What did you verify or correct?"
                    : "Reason for repeating this assay"}
                </FieldLabel>
                <Textarea
                  id="lc-reason"
                  autoFocus
                  required
                  minLength={3}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                />
              </Field>
              {error && <p role="alert">{error}</p>}
              <DialogFooter>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setDecision(undefined)}
                >
                  Cancel
                </Button>
                <Button
                  type="submit"
                  disabled={busy || reason.trim().length < 3}
                >
                  {decision.type === "resolve"
                    ? "Save decision"
                    : "Authorize rerun"}
                </Button>
              </DialogFooter>
            </form>
          </DialogContent>
        )}
      </Dialog>
    </div>
  );
}
