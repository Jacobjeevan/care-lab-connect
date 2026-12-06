import { useEffect, useId, useRef, useState } from "react";
import { CircleAlert, Settings2 } from "lucide-react";
import {
  careRequest,
  facilityPath,
  type Action,
  type AutomaticOperation,
  type CareActivity,
  type Dashboard,
  type Device,
} from "./api";
import {
  Alert,
  AlertDescription,
  AlertTitle,
  Badge,
  Button,
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Checkbox,
  Field,
  FieldLabel,
  Input,
  NativeSelect,
  NativeSelectOption,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "./care-ui";
import { time } from "./presentation";

interface Observation {
  id: string;
  title: string;
  code: string;
  system?: string;
  unit: string;
  method: string;
  source_code: string | null;
  choices: string[];
  reason?: string;
  status: "approved" | "matched" | "select" | "conflict";
}
interface ActivityRequirements extends CareActivity {
  specimens: { id: string; slug: string; title: string; type: string }[];
  observations: Observation[];
}
interface Preview {
  activities: ActivityRequirements[];
  blockers: string[];
  expected_revision: number;
  preview_token: string;
  assays: { code: string; unit: string; specimen: string }[];
}
const workflow = {
  query: "Barcode query",
  push: "Automatic order delivery",
  results: "Results only",
};
const stateLabel = {
  active: ["Automatic", "success"],
  needs_activity: ["Setup required", "warning"],
  commissioning: ["Commissioning required", "warning"],
  paused: ["On hold", "warning"],
  revoked: ["Gateway revoked", "destructive"],
  legacy: ["Legacy configuration", "neutral"],
} as const;
const mappingStatus = {
  approved: "Previously approved",
  matched: "Profile match",
  select: "Select an assay",
  conflict: "Conflicting mapping",
};
function OperationBadge({ automation }: { automation: AutomaticOperation }) {
  const [label, variant] = stateLabel[automation.state];
  return (
    <Badge size="sm" variant={variant}>
      {label}
    </Badge>
  );
}

export function AutomationOverview({
  data,
  onSetup,
}: {
  data: Dashboard;
  onSetup: () => void;
}) {
  const held = new Map<string, number>();
  for (const issue of data.exceptions) {
    if (issue.open)
      held.set(issue.device_id, (held.get(issue.device_id) ?? 0) + 1);
  }
  return (
    <section aria-label="Automatic operation">
      <Card>
        <CardHeader>
          <CardTitle>
            <h2>Automatic operation</h2>
          </CardTitle>
          {data.permissions.approve && (
            <CardAction>
              <Button size="sm" variant="outline" onClick={onSetup}>
                <Settings2 aria-hidden="true" />
                Configure a machine
              </Button>
            </CardAction>
          )}
          <CardDescription>
            Each machine follows its saved CARE activities. The last complete
            sync records when Lab Connect finished checking CARE orders.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <Table className="lc-mobile-table">
            <TableHeader>
              <TableRow>
                {[
                  "Machine",
                  "CARE activities",
                  "Workflow",
                  "Status",
                  "Last complete CARE sync",
                ].map((h) => (
                  <TableHead key={h} scope="col">
                    {h}
                  </TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.devices.map((d) => (
                <TableRow key={d.id}>
                  <TableCell data-label="Machine">
                    <b>{d.name}</b>
                  </TableCell>
                  <TableCell data-label="CARE activities">
                    {d.activities?.length
                      ? d.activities.map((a) => a.title || a.slug).join(", ")
                      : "None selected"}
                  </TableCell>
                  <TableCell data-label="Workflow">
                    {d.automation && workflow[d.automation.mode]}
                  </TableCell>
                  <TableCell data-label="Status">
                    {d.automation && (
                      <OperationBadge automation={d.automation} />
                    )}
                    {held.has(d.id) && (
                      <small>Open exceptions · {held.get(d.id)}</small>
                    )}
                  </TableCell>
                  <TableCell data-label="Last complete CARE sync">
                    {d.automation?.last_full_sync_at
                      ? time(d.automation.last_full_sync_at)
                      : "No completed sync"}
                  </TableCell>
                </TableRow>
              ))}
              {!data.devices.length && (
                <TableRow>
                  <TableCell colSpan={5}>
                    Bind an instrument in Facility setup to start configuring
                    automatic work.
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </section>
  );
}

function useCatalog(facility: string, query: string, enabled: boolean) {
  const [items, setItems] = useState<CareActivity[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    setLoading(true);
    setError("");
    setItems([]);
    const timer = setTimeout(async () => {
      try {
        const range = new URLSearchParams({ title: query });
        const response = await careRequest<{ results: CareActivity[] }>(
          facilityPath(facility, "activities/?" + range),
          { signal: controller.signal },
        );
        if (!controller.signal.aborted) setItems(response.results);
      } catch (error) {
        if (!controller.signal.aborted)
          setError(
            error instanceof Error
              ? error.message
              : "Could not load CARE activities.",
          );
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }, 180);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [facility, query, enabled]);
  return { items, error, loading };
}

type Overrides = Record<string, string>;
function Requirements({
  plan,
  overrides,
  onChange,
}: {
  plan: Preview;
  overrides: Overrides;
  onChange: (definition: string, source: string) => void;
}) {
  return (
    <div className="space-y-4">
      {plan.activities.map((activity) => (
        <section
          key={activity.id}
          aria-label={"Requirements for " + activity.title}
          className="lc-activity-requirements"
        >
          <h3>{activity.title}</h3>
          <div className="lc-required-specimens">
            <b>CARE specimen requirements</b>
            {activity.specimens.length ? (
              <ul>
                {activity.specimens.map((s) => (
                  <li key={s.id}>
                    {s.title || s.slug}
                    {s.type ? " · " + s.type : ""}
                  </li>
                ))}
              </ul>
            ) : (
              <span>No specimen requirement returned.</span>
            )}
          </div>
          <Table className="lc-mobile-table">
            <TableHeader>
              <TableRow>
                {["CARE observation", "Unit / method", "Instrument assay"].map(
                  (h) => (
                    <TableHead key={h} scope="col">
                      {h}
                    </TableHead>
                  ),
                )}
              </TableRow>
            </TableHeader>
            <TableBody>
              {activity.observations.map((row) => (
                <TableRow key={row.id}>
                  <TableCell data-label="CARE observation">
                    <b>{row.title}</b>
                    {row.code && (
                      <small>
                        {row.system === "http://loinc.org"
                          ? "LOINC"
                          : row.system}{" "}
                        {row.code}
                      </small>
                    )}
                  </TableCell>
                  <TableCell data-label="Unit / method">
                    {row.unit || "Unit unspecified"}
                    <small>
                      {row.method
                        ? "Method · " + row.method
                        : "No method specified"}
                    </small>
                  </TableCell>
                  <TableCell data-label="Instrument assay">
                    <NativeSelect
                      aria-label={"Instrument assay for " + row.title}
                      disabled={!row.choices.length}
                      value={overrides[row.id] ?? row.source_code ?? ""}
                      onChange={(e) => onChange(row.id, e.target.value)}
                    >
                      <NativeSelectOption disabled value="">
                        Choose assay
                      </NativeSelectOption>
                      {plan.assays
                        .filter(
                          (a) =>
                            row.choices.includes(a.code) ||
                            a.code === row.source_code,
                        )
                        .map((a) => (
                          <NativeSelectOption key={a.code} value={a.code}>
                            {a.code} · {a.unit} · {a.specimen}
                          </NativeSelectOption>
                        ))}
                    </NativeSelect>
                    <small>
                      {overrides[row.id] &&
                      overrides[row.id] !== row.source_code
                        ? "Review pending"
                        : overrides[row.id] && row.status === "matched"
                          ? "Operator selection"
                          : mappingStatus[row.status]}
                    </small>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </section>
      ))}
    </div>
  );
}

function ActivityEditor({
  device,
  facility,
  act,
  refresh,
  onReload,
}: {
  device: Device;
  facility: string;
  act: Action;
  refresh: () => Promise<void>;
  onReload: () => void;
}) {
  const uid = useId();
  const [selected, setSelected] = useState<CareActivity[]>(
    device.activities ?? [],
  );
  const [baseRevision, setBaseRevision] = useState(
    device.activity_revision ?? 0,
  );
  const [query, setQuery] = useState("");
  const [overrides, setOverrides] = useState<Overrides>({});
  const [plan, setPlan] = useState<Preview>();
  const [reviewed, setReviewed] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [confirmEmpty, setConfirmEmpty] = useState(false);
  const previewRequest = useRef<AbortController | null>(null);
  const revoked = device.automation?.state === "revoked";
  const catalog = useCatalog(facility, query, !revoked);
  const revision = device.activity_revision ?? 0;
  const stale =
    revision !== baseRevision ||
    (!!plan && plan.expected_revision !== baseRevision);
  const selectedIds = new Set(selected.map((a) => a.id));
  const empty = selected.length === 0;
  const endpoint = "devices/" + encodeURIComponent(device.id) + "/activities/";
  const payload = {
    activities: selected.map(({ id, slug }) => ({ id, slug })),
    overrides: Object.entries(overrides)
      .filter(([, value]) => value)
      .map(([definition_id, source_code]) => ({ definition_id, source_code })),
  };
  useEffect(() => () => previewRequest.current?.abort(), []);
  function toggle(item: CareActivity) {
    previewRequest.current?.abort();
    setLoading(false);
    setSelected((current) =>
      current.some((a) => a.id === item.id)
        ? current.filter((a) => a.id !== item.id)
        : [...current, item],
    );
    setPlan(undefined);
    setReviewed(false);
    setConfirmEmpty(false);
    setError("");
    setOverrides({});
  }
  function changeOverride(definition: string, source: string) {
    previewRequest.current?.abort();
    setLoading(false);
    setOverrides((current) => ({ ...current, [definition]: source }));
    setReviewed(false);
    setError("");
  }
  async function review() {
    previewRequest.current?.abort();
    const controller = new AbortController();
    previewRequest.current = controller;
    setError("");
    setLoading(true);
    setReviewed(false);
    setConfirmEmpty(false);
    try {
      const next = await careRequest<Preview>(
        facilityPath(facility, endpoint + "preview/"),
        {
          method: "POST",
          body: JSON.stringify(payload),
          signal: controller.signal,
        },
      );
      if (!controller.signal.aborted) {
        setPlan(next);
        setReviewed(true);
      }
    } catch (e) {
      if (!controller.signal.aborted)
        setError(
          e instanceof Error
            ? e.message
            : "Could not review these CARE requirements.",
        );
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }
  const emptyAllowed =
    !!device.activities?.length || device.automation?.state === "legacy";
  const allowedSelection = revoked
    ? empty && emptyAllowed
    : !empty || emptyAllowed;
  const canReview = !loading && !stale && allowedSelection;
  const mapped = plan?.activities.every((a) =>
    a.observations.every(
      (row) =>
        !!row.source_code &&
        row.status !== "select" &&
        row.status !== "conflict",
    ),
  );
  const canSave =
    !!plan &&
    !!plan.preview_token &&
    allowedSelection &&
    mapped &&
    reviewed &&
    !loading &&
    !stale &&
    !plan.blockers.length &&
    (!empty || confirmEmpty);
  async function save() {
    if (!canSave || !plan) return;
    const result = await act(
      endpoint,
      {
        ...payload,
        preview_token: plan.preview_token,
        expected_revision: plan.expected_revision,
      },
      empty
        ? "Machine setup saved. Automatic routing is on hold."
        : "Machine setup saved.",
    );
    if (result) {
      setBaseRevision(Number(result.activity_revision));
      setPlan(undefined);
      setConfirmEmpty(false);
      setOverrides({});
      setReviewed(false);
    } else {
      setReviewed(false);
      await refresh();
    }
  }

  return (
    <div className="lc-machine-editor">
      <div>
        <h3>CARE activities</h3>
        {!revoked && (
          <>
            <p>Choose the facility activities this machine will process.</p>
            <Field>
              <FieldLabel htmlFor={uid + "-search"}>
                Find CARE activities
              </FieldLabel>
              <Input
                id={uid + "-search"}
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search by activity title"
              />
            </Field>
            {catalog.error && (
              <Alert variant="destructive">
                <AlertDescription>{catalog.error}</AlertDescription>
              </Alert>
            )}
            <fieldset
              className="lc-activity-list"
              aria-label="Facility CARE activities"
            >
              {catalog.loading && <p role="status">Loading CARE activities…</p>}
              {!catalog.loading && !catalog.error && !catalog.items.length && (
                <p>No matching CARE activities.</p>
              )}
              {catalog.items.map((a) => (
                <div key={a.id} className="lc-activity-option">
                  <Checkbox
                    id={uid + a.id}
                    checked={selectedIds.has(a.id)}
                    onCheckedChange={() => toggle(a)}
                  />
                  <FieldLabel htmlFor={uid + a.id}>
                    {a.title}
                    <small>
                      {a.slug}
                      {a.version ? " · v" + a.version : ""}
                    </small>
                  </FieldLabel>
                </div>
              ))}
            </fieldset>
          </>
        )}
        {selected.length > 0 && (
          <div
            className="lc-activity-selection"
            aria-label="Selected CARE activities"
          >
            <b>Selected</b>
            {selected.map((a) => (
              <Button
                size="sm"
                variant="outline"
                key={a.id}
                aria-label={"Remove " + a.title}
                onClick={() => toggle(a)}
              >
                {a.title} ×
              </Button>
            ))}
          </div>
        )}
      </div>
      {stale && (
        <Alert variant="warning">
          <AlertTitle>Machine configuration changed</AlertTitle>
          <AlertDescription>
            Load the latest saved activities before reviewing changes.{" "}
            <Button size="sm" variant="outline" onClick={onReload}>
              Load latest setup
            </Button>
          </AlertDescription>
        </Alert>
      )}
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      <Button
        type="button"
        variant="outline"
        disabled={!canReview}
        onClick={() => void review()}
      >
        {loading
          ? "Reviewing requirements…"
          : plan
            ? "Review changes"
            : "Review requirements"}
      </Button>
      {plan && (
        <section
          className="lc-machine-review"
          aria-label="Machine setup review"
        >
          <h3>Review requirements and mappings</h3>
          <Requirements
            plan={plan}
            overrides={overrides}
            onChange={changeOverride}
          />
          {!!plan.blockers.length && (
            <Alert variant="warning">
              <CircleAlert />
              <AlertTitle>Setup needs attention</AlertTitle>
              <AlertDescription>
                <ul>
                  {plan.blockers.map((b, i) => (
                    <li key={i}>{b}</li>
                  ))}
                </ul>
              </AlertDescription>
            </Alert>
          )}
          {!reviewed && (
            <p role="status">Review the changed mappings before saving.</p>
          )}
          {empty && (
            <div className="lc-activity-option">
              <Checkbox
                id={uid + "-stop"}
                checked={confirmEmpty}
                onCheckedChange={(c) => setConfirmEmpty(c === true)}
              />
              <FieldLabel htmlFor={uid + "-stop"}>
                Remove all activities and stop automatic routing for this
                machine
              </FieldLabel>
            </div>
          )}
          <Button disabled={!canSave} onClick={() => void save()}>
            Save machine setup
          </Button>
        </section>
      )}
    </div>
  );
}

export function MachineSetup({
  data,
  facility,
  act,
  refresh,
  onFacilitySetup,
}: {
  data: Dashboard;
  facility: string;
  act: Action;
  refresh: () => Promise<void>;
  onFacilitySetup: (machine?: string) => void;
}) {
  const id = useId();
  const [machine, setMachine] = useState(
    data.devices.length === 1 ? data.devices[0].id : "",
  );
  const device = data.devices.find((d) => d.id === machine);
  const [reset, setReset] = useState(0);
  const loadLatest = async () => {
    await refresh();
    setReset((n) => n + 1);
  };
  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <h2>Machine setup</h2>
        </CardTitle>
        <CardDescription>
          Assign CARE activities to a bound machine and approve its specimen and
          observation mappings.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {!data.devices.length ? (
          <div className="space-y-3">
            <p>
              Bind an instrument and its connection before assigning activities.
            </p>
            <Button variant="outline" onClick={() => onFacilitySetup()}>
              Open Facility setup
            </Button>
          </div>
        ) : (
          <Field>
            <FieldLabel htmlFor={id}>Machine</FieldLabel>
            <NativeSelect
              id={id}
              value={machine}
              onChange={(e) => setMachine(e.target.value)}
            >
              <NativeSelectOption value="">Choose a machine</NativeSelectOption>
              {data.devices.map((d) => (
                <NativeSelectOption key={d.id} value={d.id}>
                  {d.name} · {d.profile}
                  {d.automation?.state === "revoked"
                    ? " · Gateway revoked"
                    : ""}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </Field>
        )}
        {device && (
          <>
            <div className="lc-machine-context">
              {device.automation && (
                <OperationBadge automation={device.automation} />
              )}
              <span>
                {device.profile} ·{" "}
                {device.automation
                  ? workflow[device.automation.mode]
                  : device.mode}
              </span>
            </div>
            {device.automation?.state === "commissioning" && (
              <Alert>
                <AlertTitle>Commission this machine</AlertTitle>
                <AlertDescription>
                  Inspect a test receipt and activate the instrument before
                  routine operation.{" "}
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => onFacilitySetup(device.id)}
                  >
                    Open commissioning
                  </Button>
                </AlertDescription>
              </Alert>
            )}
            {!!device.activities?.length && (
              <p>
                <b>Saved activities</b> ·{" "}
                {device.activities.map((a) => a.title || a.slug).join(", ")}
              </p>
            )}
            {device.automation?.state === "revoked" && (
              <Alert variant="warning">
                <AlertTitle>Gateway revoked</AlertTitle>
                <AlertDescription>
                  This machine’s gateway is no longer authorized.
                  {device.activities?.length
                    ? " Remove all selected activities and save to release them for another machine."
                    : " Bind a replacement gateway in Facility setup."}
                </AlertDescription>
              </Alert>
            )}
            {data.permissions.approve &&
              (device.automation?.state !== "revoked" ||
                !!device.activities?.length) && (
                <ActivityEditor
                  key={
                    device.id +
                    reset +
                    (device.automation?.state === "revoked" ? "-release" : "")
                  }
                  device={device}
                  facility={facility}
                  act={act}
                  refresh={refresh}
                  onReload={() => void loadLatest()}
                />
              )}
            {!data.permissions.approve && (
              <p>
                Activity changes require an operator with approval permission.
              </p>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}
