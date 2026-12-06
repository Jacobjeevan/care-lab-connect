import {
  useEffect,
  useId,
  useState,
  type ComponentProps,
  type FormEvent,
  type ReactNode,
} from "react";
import { Check, KeyRound, Plus } from "lucide-react";
import {
  type Action,
  careRequest,
  catalogPath,
  type Dashboard,
  type Definition,
  type Device,
  type Gateway,
} from "./api";
import {
  Alert,
  AlertDescription,
  AlertTitle,
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  Checkbox,
  Field,
  FieldLabel,
  Input,
  NativeSelect,
  NativeSelectOption,
  TableCell,
  TableRow,
} from "./care-ui";
import { Chip, Table } from "./LabConsole";
import { label, time } from "./presentation";
import cbc from "../../profiles/cbc-hl7-v1.json";
import chem from "../../profiles/chem-astm-v1.json";

const profiles = [cbc, chem];
const directions = ["results", "query", "push"] as const;
type Direction = (typeof directions)[number];
type SetupProps = { data: Dashboard; act: Action; operatorId?: string };

function formValues(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  return Object.fromEntries(
    Array.from(new FormData(event.currentTarget), ([key, value]) => [
      key,
      String(value).trim(),
    ]),
  );
}

function SetupSection({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  const titleId = useId();
  return (
    <section aria-labelledby={titleId} className="min-w-0">
      <Card>
        <CardHeader>
          <CardTitle>
            <h2 id={titleId}>{title}</h2>
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-5">{children}</CardContent>
      </Card>
    </section>
  );
}

function TextField({
  title,
  ...props
}: { title: string } & ComponentProps<typeof Input>) {
  const id = useId();
  return (
    <Field className="min-w-0">
      <FieldLabel htmlFor={id}>{title}</FieldLabel>
      <Input {...props} id={id} />
    </Field>
  );
}

function SelectField({
  title,
  children,
  ...props
}: { title: string } & ComponentProps<typeof NativeSelect>) {
  const id = useId();
  return (
    <Field className="min-w-0">
      <FieldLabel htmlFor={id}>{title}</FieldLabel>
      <NativeSelect {...props} className="w-full min-w-0" id={id}>
        {children}
      </NativeSelect>
    </Field>
  );
}

function ConfigValue({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted-foreground">{title}</dt>
      <dd className="mt-1 break-words font-medium">{children}</dd>
    </div>
  );
}

export function MappingApprovals({
  facility,
  data,
  act,
  onMachineSetup,
}: SetupProps & { facility: string; onMachineSetup: () => void }) {
  const manualDevices = data.activity_setup
    ? data.devices.filter(
        (d) => d.activity_revision == null && d.automation?.state !== "revoked",
      )
    : data.devices;
  const manualAllowed =
    data.permissions.approve &&
    (!data.activity_setup || manualDevices.length > 0);
  const [deviceId, setDeviceId] = useState(manualDevices[0]?.id ?? "");
  const device = manualDevices.find((d) => d.id === deviceId);
  const profile = profiles.find((p) => p.id === device?.profile);
  const [search, setSearch] = useState("");
  const [definitions, setDefinitions] = useState<Definition[]>([]);
  const [definitionId, setDefinitionId] = useState("");
  const [source, setSource] = useState("");
  const [lookupError, setLookupError] = useState("");
  const definition = definitions.find((d) => d.id === definitionId);
  const assay = profile?.assays.find((a) => a.code === source);
  useEffect(() => {
    if (!data.permissions.approve) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const params = new URLSearchParams({
          facility,
          status: "active",
          title: search,
          limit: "50",
        });
        const result = await careRequest<{ results: Definition[] }>(
          catalogPath(facility, "definitions") + "?" + params,
          { signal: controller.signal },
        );
        setDefinitions(result.results);
        setLookupError("");
      } catch (e) {
        if (!controller.signal.aborted) {
          setDefinitions([]);
          setLookupError(
            e instanceof Error ? e.message : "Could not load definitions.",
          );
        }
      }
    }, 200);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [data.permissions.approve, facility, search]);

  return (
    <div className="min-w-0 space-y-5">
      {data.activity_setup && data.permissions.approve && (
        <Alert>
          <AlertTitle>Activity-based mappings</AlertTitle>
          <AlertDescription>
            Review specimen and observation requirements together in Machine
            setup.{" "}
            <Button size="sm" variant="outline" onClick={onMachineSetup}>
              Open machine setup
            </Button>
          </AlertDescription>
        </Alert>
      )}
      {manualAllowed && (
        <SetupSection title="Approve an assay mapping">
          <form
            className="space-y-5"
            onSubmit={async (event) => {
              const input = formValues(event);
              if (!device || !definition || !assay) return;
              await act(
                "mappings/",
                {
                  ...input,
                  device_id: device.id,
                  source_code: source,
                  definition_id: definition.id,
                  unit: assay.unit,
                  method: definition.method?.code ?? "",
                  coding_system: `urn:ohc:lab-connect:${device.profile}`,
                },
                "Mapping revision approved.",
              );
            }}
          >
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
              <SelectField
                title="Instrument"
                required
                value={deviceId}
                onChange={(e) => {
                  setDeviceId(e.target.value);
                  setSource("");
                }}
              >
                <NativeSelectOption value="">
                  Choose instrument
                </NativeSelectOption>
                {manualDevices.map((d) => (
                  <NativeSelectOption key={d.id} value={d.id}>
                    {d.name}
                  </NativeSelectOption>
                ))}
              </SelectField>
              <SelectField
                title="Direction"
                name="direction"
                key={deviceId}
                required
              >
                <NativeSelectOption value="result">
                  Incoming result
                </NativeSelectOption>
                {device?.capabilities.some(
                  (c) => c === "push" || c === "query",
                ) && (
                  <NativeSelectOption value="order">
                    Outgoing order
                  </NativeSelectOption>
                )}
              </SelectField>
              <SelectField
                title="Instrument assay"
                required
                value={source}
                onChange={(e) => setSource(e.target.value)}
              >
                <NativeSelectOption value="">
                  Choose source code
                </NativeSelectOption>
                {profile?.assays.map((a) => (
                  <NativeSelectOption key={a.code} value={a.code}>
                    {a.code}
                  </NativeSelectOption>
                ))}
              </SelectField>
              <TextField
                title="Find CARE definition"
                type="search"
                placeholder="Search by title"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setDefinitionId("");
                }}
              />
              <SelectField
                title="CARE observation definition"
                required
                value={definitionId}
                onChange={(e) => setDefinitionId(e.target.value)}
              >
                <NativeSelectOption value="">
                  Choose definition
                </NativeSelectOption>
                {definitions.map((d) => (
                  <NativeSelectOption value={d.id} key={d.id}>
                    {d.title} · {d.slug}
                  </NativeSelectOption>
                ))}
              </SelectField>
              <TextField
                title="Specimen type code"
                name="specimen_type"
                key={source}
                required
                defaultValue={assay?.specimen ?? ""}
              />
            </div>
            {lookupError && (
              <Alert variant="destructive">
                <AlertDescription>{lookupError}</AlertDescription>
              </Alert>
            )}
            {definition && assay && (
              <dl
                aria-label="Mapping preview"
                className="grid grid-cols-1 gap-4 rounded-md border bg-muted/30 p-4 sm:grid-cols-2 xl:grid-cols-3"
              >
                <ConfigValue title="Instrument unit">{assay.unit}</ConfigValue>
                <ConfigValue title="CARE unit">
                  {definition.permitted_unit?.code ?? "Unspecified"}
                </ConfigValue>
                <ConfigValue title="Method">
                  {definition.method?.code ?? "Unspecified"}
                </ConfigValue>
                <ConfigValue title="Source coding system">
                  urn:ohc:lab-connect:{device?.profile}
                </ConfigValue>
                <ConfigValue title="CARE coding system">
                  {definition.code?.system ?? "Unspecified"}
                </ConfigValue>
              </dl>
            )}
            <Button type="submit" disabled={!definition || !assay}>
              <Check aria-hidden="true" />
              Approve mapping
            </Button>
          </form>
        </SetupSection>
      )}
      <SetupSection title="Approved mappings">
        <Table
          heads={[
            "Instrument",
            "Direction",
            "Assay",
            "CARE definition",
            "Specimen · unit",
            "Revision",
          ]}
          empty="No assay mappings approved."
        >
          {data.mappings.map((m) => (
            <TableRow key={m.id}>
              <TableCell>
                {data.devices.find((d) => d.id === m.device_id)?.name}
              </TableCell>
              <TableCell>{label(m.direction)}</TableCell>
              <TableCell className="font-medium">{m.source_code}</TableCell>
              <TableCell>
                {definitions.find((d) => d.id === m.definition_id)?.title ??
                  m.definition_id}
              </TableCell>
              <TableCell>
                {m.specimen_type} · {m.unit}
              </TableCell>
              <TableCell>v{m.version}</TableCell>
            </TableRow>
          ))}
        </Table>
      </SetupSection>
    </div>
  );
}

type GatewayCredential = { key: string; until: string };
function GatewayAction({
  gateway,
  operation,
  act,
  reveal,
}: {
  gateway: Gateway;
  operation: "rotate" | "revoke";
  act: Action;
  reveal: (response: Record<string, unknown>) => void;
}) {
  const [open, setOpen] = useState(false);
  const [pending, setPending] = useState(false);
  const [failed, setFailed] = useState(false);
  const destructive = operation === "revoke";
  return (
    <AlertDialog
      open={open}
      onOpenChange={(value) => {
        if (!pending) {
          setOpen(value);
          setFailed(false);
        }
      }}
    >
      <AlertDialogTrigger
        render={
          <Button
            type="button"
            variant={destructive ? "destructive" : "outline"}
            size="sm"
          />
        }
      >
        {label(operation)}
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>
            {label(operation)} credentials for {gateway.name}?
          </AlertDialogTitle>
          <AlertDialogDescription>
            The gateway will lose access with its current credential.
          </AlertDialogDescription>
          {failed && (
            <p role="alert" className="text-sm text-destructive">
              The gateway credential could not be changed.
            </p>
          )}
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel disabled={pending}>Cancel</AlertDialogCancel>
          <Button
            type="button"
            variant={destructive ? "destructive" : "default"}
            disabled={pending}
            onClick={async () => {
              setPending(true);
              try {
                const response = await act(
                  `gateways/${gateway.id}/${operation}/`,
                  {},
                  destructive
                    ? "Gateway access revoked."
                    : "Gateway credential rotated.",
                );
                if (response) {
                  reveal(response);
                  setOpen(false);
                } else setFailed(true);
              } finally {
                setPending(false);
              }
            }}
          >
            Confirm {operation}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

function Gateways({ data, act }: SetupProps) {
  const [credential, setCredential] = useState<GatewayCredential>();
  function reveal(response: Record<string, unknown>) {
    setCredential(
      typeof response.credential === "string"
        ? { key: response.credential, until: String(response.expires_at ?? "") }
        : undefined,
    );
  }
  useEffect(() => {
    if (!credential) return;
    const delay = Date.parse(credential.until) - Date.now();
    const timer = setTimeout(
      () => setCredential(undefined),
      Number.isFinite(delay) ? Math.max(0, delay) : 60000,
    );
    return () => clearTimeout(timer);
  }, [credential]);
  return (
    <SetupSection title="Facility gateways">
      <Table
        heads={[
          "Gateway",
          "Last contact",
          "Access",
          ...(data.permissions.manage ? ["Actions"] : []),
        ]}
        empty="No gateways enrolled."
      >
        {data.gateways.map((g) => (
          <TableRow key={g.id}>
            <TableCell className="font-medium">{g.name}</TableCell>
            <TableCell>{time(g.last_seen)}</TableCell>
            <TableCell>
              <Chip
                value={
                  g.revoked
                    ? "revoked"
                    : g.last_seen
                      ? "enrolled"
                      : "awaiting_enrolment"
                }
              />
            </TableCell>
            {data.permissions.manage && (
              <TableCell>
                {!g.revoked && (
                  <div className="flex flex-wrap gap-2">
                    {(["rotate", "revoke"] as const).map((op) => (
                      <GatewayAction
                        key={op}
                        gateway={g}
                        operation={op}
                        act={act}
                        reveal={reveal}
                      />
                    ))}
                  </div>
                )}
              </TableCell>
            )}
          </TableRow>
        ))}
      </Table>
      {data.permissions.manage && (
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={async (event) => {
            const input = formValues(event);
            setCredential(undefined);
            const response = await act(
              "enroll/",
              input,
              "Single-use enrolment credential issued.",
            );
            if (response) reveal(response);
          }}
        >
          <div className="w-full max-w-sm">
            <TextField
              title="New gateway name"
              maxLength={120}
              name="name"
              placeholder="e.g. Main laboratory"
              required
            />
          </div>
          <Button type="submit">
            <KeyRound aria-hidden="true" />
            Issue credential
          </Button>
        </form>
      )}
      {credential && (
        <Alert role="status">
          <KeyRound aria-hidden="true" />
          <AlertTitle>Single-use gateway credential</AlertTitle>
          <AlertDescription>
            <p>Expires {time(credential.until)}. Enter it at the gateway.</p>
            <code className="block select-all break-all rounded-md border bg-background px-3 py-2 text-foreground">
              {credential.key}
            </code>
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="mt-3"
              onClick={() => setCredential(undefined)}
            >
              Hide credential
            </Button>
          </AlertDescription>
        </Alert>
      )}
    </SetupSection>
  );
}

function BindInstrument({ data, act }: SetupProps) {
  const [profileId, setProfile] = useState(profiles[0].id);
  const [mode, setMode] = useState<Direction>("query");
  const profile = profiles.find((p) => p.id === profileId)!;
  return (
    <SetupSection title="Bind an instrument">
      <form
        className="space-y-5"
        onSubmit={async (event) => {
          const f = formValues(event);
          const connection =
            profile.transport === "serial-astm"
              ? { transport: "astm-serial", port: f.port, baud: 9600 }
              : {
                  transport: "mllp",
                  listen: f.listen,
                  peer_ip: f.peer_ip,
                  ...(mode === "push" ? { push_address: f.push_address } : {}),
                };
          await act(
            "devices/",
            {
              name: f.name,
              gateway_id: f.gateway_id,
              profile: profile.id,
              capabilities:
                mode === "results" ? ["results"] : ["results", mode],
              mode,
              connection,
            },
            "Instrument bound in draft.",
          );
        }}
      >
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <TextField
            title="Instrument name"
            required
            maxLength={120}
            name="name"
          />
          <SelectField title="Gateway" name="gateway_id" required>
            <NativeSelectOption value="">Choose gateway</NativeSelectOption>
            {data.gateways
              .filter((g) => !g.revoked)
              .map((g) => (
                <NativeSelectOption key={g.id} value={g.id}>
                  {g.name}
                </NativeSelectOption>
              ))}
          </SelectField>
          <SelectField
            title="Profile revision"
            value={profileId}
            onChange={(e) => {
              setProfile(e.target.value);
              setMode("results");
            }}
          >
            {profiles.map((p) => (
              <NativeSelectOption key={p.id} value={p.id}>
                {p.model} · v{p.revision}
              </NativeSelectOption>
            ))}
          </SelectField>
          <SelectField
            title="Workflow"
            value={mode}
            onChange={(e) => setMode(e.target.value as Direction)}
          >
            {directions
              .filter((k) => profile.capabilities[k].supported)
              .map((k) => (
                <NativeSelectOption key={k} value={k}>
                  {label(k)}
                </NativeSelectOption>
              ))}
          </SelectField>
        </div>
        <div className="grid grid-cols-1 gap-4 border-t pt-4 sm:grid-cols-2 xl:grid-cols-3">
          {profile.transport === "serial-astm" ? (
            <TextField
              title="Serial port"
              required
              name="port"
              placeholder="/dev/ttyUSB0 or COM3"
            />
          ) : (
            <>
              <TextField
                title="Gateway listen address"
                required
                name="listen"
                placeholder="192.0.2.10:2575"
              />
              <TextField
                title="Instrument IP address"
                required
                name="peer_ip"
                placeholder="192.0.2.11"
              />
              {mode === "push" && (
                <TextField
                  title="Instrument order address"
                  required
                  name="push_address"
                  placeholder="192.0.2.11:2576"
                />
              )}
            </>
          )}
        </div>
        <Button type="submit">
          <Plus aria-hidden="true" />
          Bind instrument
        </Button>
      </form>
    </SetupSection>
  );
}

function Activation({
  device,
  demo,
  act,
  operatorId,
}: {
  operatorId?: string;
  device: Device;
  demo: boolean;
  act: Action;
}) {
  const profile = profiles.find((p) => p.id === device.profile);
  const [level, setLevel] = useState(demo ? "simulated" : "bench_verified");
  const qualified = Boolean(
    profile &&
    device.capabilities.length &&
    device.capabilities.every(
      (c) =>
        directions.includes(c as Direction) &&
        profile.capabilities[c as Direction].evidence === "bench-verified",
    ),
  );
  const canActivate = level === "simulated" ? demo : qualified;
  return (
    <form
      className="space-y-4 border-t pt-4"
      onSubmit={(event) => {
        const f = formValues(event);
        if (!canActivate) return;
        const evidence =
          level === "bench_verified"
            ? {
                model: profile?.model,
                firmware: profile?.firmware,
                host_mode: f.host_mode,
                approver: f.approver,
                date: f.date,
                record: f.record,
                sha256: f.sha256,
                directions: Object.fromEntries(
                  device.capabilities.map((c) => [
                    c,
                    {
                      role: f[`role_${c}`],
                      max_ms: Number(f[`max_ms_${c}`]),
                      trace_sha256: f[`trace_${c}`],
                    },
                  ]),
                ),
              }
            : undefined;
        void act(
          `devices/${device.id}/activate/`,
          { level, ...(evidence ? { evidence } : {}) },
          "Qualification recorded.",
        );
      }}
    >
      <div className="max-w-md">
        <SelectField
          title="Qualification level"
          value={level}
          onChange={(e) => setLevel(e.target.value)}
        >
          <NativeSelectOption value="simulated" disabled={!demo}>
            Simulated
          </NativeSelectOption>
          <NativeSelectOption value="bench_verified" disabled={!qualified}>
            Bench verified (signed qualification required)
          </NativeSelectOption>
        </SelectField>
      </div>
      {level === "bench_verified" && qualified && profile && (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
            <TextField title="Model" readOnly value={profile.model} />
            <TextField title="Firmware" readOnly value={profile.firmware} />
            <TextField title="Host mode" name="host_mode" required />
            <TextField
              title="Approver user ID"
              name="approver"
              defaultValue={operatorId}
              readOnly={!!operatorId}
              required
            />
            <TextField title="Sign-off date" type="date" name="date" required />
            <TextField
              title="Signed record (HTTPS or URN)"
              name="record"
              pattern="(https://|urn:).+"
              required
            />
            <TextField
              title="Signed record SHA-256"
              name="sha256"
              pattern="[0-9a-f]{64}"
              required
            />
          </div>
          {device.capabilities.map((c) => (
            <fieldset
              key={c}
              className="grid grid-cols-1 gap-4 rounded-md border p-4 sm:grid-cols-3"
            >
              <legend className="px-2 font-medium">
                {label(c)} bench evidence
              </legend>
              <TextField
                title="Device role"
                name={`role_${c}`}
                required
                defaultValue={
                  profile.transport === "serial-astm"
                    ? "serial-sender"
                    : c === "push"
                      ? "tcp-server"
                      : "tcp-client"
                }
              />
              <TextField
                title="Maximum response (ms)"
                type="number"
                name={`max_ms_${c}`}
                min={1}
                step={1}
                required
              />
              <TextField
                title="Signed trace SHA-256"
                name={`trace_${c}`}
                pattern="[0-9a-f]{64}"
                required
              />
            </fieldset>
          ))}
        </>
      )}
      <Button type="submit" disabled={!canActivate}>
        Activate instrument
      </Button>
    </form>
  );
}

function Commissioning({
  data,
  act,
  operatorId,
  initialDevice,
}: SetupProps & { initialDevice?: string }) {
  const [deviceId, setDeviceId] = useState(
    initialDevice ?? data.devices[0]?.id ?? "",
  );
  const device = data.devices.find((d) => d.id === deviceId);
  const verifiedId = useId();
  return (
    <SetupSection title="Commissioning">
      <div className="flex flex-wrap items-end gap-3">
        <div className="w-full max-w-md">
          <SelectField
            title="Test instrument"
            autoFocus={!!initialDevice}
            value={deviceId}
            onChange={(e) => setDeviceId(e.target.value)}
          >
            <NativeSelectOption value="">Choose instrument</NativeSelectOption>
            {data.devices.map((d) => (
              <NativeSelectOption key={d.id} value={d.id}>
                {d.name}
              </NativeSelectOption>
            ))}
          </SelectField>
        </div>
        {device && (
          <div className="pb-2">
            <Chip value={device.paused ? "paused" : device.status} />
          </div>
        )}
      </div>
      {device && (
        <div className="space-y-5" key={device.id}>
          {data.permissions.review && (
            <form
              className="space-y-4"
              onSubmit={(event) => {
                const f = formValues(event);
                void act(
                  `devices/${device.id}/commission/`,
                  {
                    receipt_id: f.receipt_id,
                    barcode: f.barcode,
                    connection_ok: true,
                  },
                  "Commissioning receipt inspected.",
                );
              }}
            >
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <TextField
                  title="Commissioning barcode"
                  name="barcode"
                  autoComplete="off"
                  required
                />
                <SelectField title="Test receipt" required name="receipt_id">
                  <NativeSelectOption value="">
                    Choose test receipt
                  </NativeSelectOption>
                  {data.receipts
                    .filter(
                      (r) =>
                        r.device_id === device.id &&
                        r.status === "commissioning",
                    )
                    .map((r) => (
                      <NativeSelectOption key={r.id} value={r.id}>
                        {time(r.received_at)} · {r.id}
                      </NativeSelectOption>
                    ))}
                </SelectField>
              </div>
              <Field orientation="horizontal">
                <Checkbox id={verifiedId} required />
                <FieldLabel htmlFor={verifiedId}>
                  I verified the physical or simulated connection.
                </FieldLabel>
              </Field>
              <Button type="submit" variant="outline">
                Inspect test run
              </Button>
            </form>
          )}
          {Boolean(device.commissioning?.analytes?.length) && (
            <Table
              heads={["Source assay", "Value", "Source unit", "Result mapping"]}
              empty="No commissioning analytes."
            >
              {device.commissioning?.analytes?.map((a, i) => (
                <TableRow key={`${a.code}-${i}`}>
                  <TableCell className="font-medium">{a.code}</TableCell>
                  <TableCell>{a.value}</TableCell>
                  <TableCell>{a.unit}</TableCell>
                  <TableCell>
                    {a.mapped ? "Approved" : "Needs approval"}
                  </TableCell>
                </TableRow>
              ))}
            </Table>
          )}
          {data.permissions.approve && device.commissioning?.connection_ok && (
            <Activation
              device={device}
              act={act}
              demo={data.demo}
              operatorId={operatorId}
            />
          )}
          {data.permissions.manage && (
            <div className="border-t pt-4">
              <Button
                type="button"
                variant="outline"
                onClick={() =>
                  void act(
                    `devices/${device.id}/pause/`,
                    { paused: !device.source_paused },
                    device.source_paused
                      ? "Instrument hold lifted."
                      : "Instrument paused.",
                  )
                }
              >
                {device.source_paused
                  ? "Lift instrument hold"
                  : "Pause instrument"}
              </Button>
            </div>
          )}
        </div>
      )}
    </SetupSection>
  );
}

function ProfileHolds({ data, act }: SetupProps) {
  return (
    <SetupSection title="Profile holds">
      <Table
        heads={[
          "Profile revision",
          "Affected instruments",
          "Facility hold",
          "Action",
        ]}
        empty="No profiles assigned at this facility."
      >
        {Array.from(new Set(data.devices.map((d) => d.profile))).map((id) => {
          const devices = data.devices.filter((d) => d.profile === id);
          const paused = devices.some((d) => d.profile_paused);
          return (
            <TableRow key={id}>
              <TableCell className="font-medium">{id}</TableCell>
              <TableCell>{devices.map((d) => d.name).join(", ")}</TableCell>
              <TableCell>
                <Chip value={paused ? "paused" : "available"} />
              </TableCell>
              <TableCell>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() =>
                    void act(
                      `profiles/${encodeURIComponent(id)}/pause/`,
                      { paused: !paused },
                      paused
                        ? "Profile hold lifted. Individual instrument holds still apply."
                        : "Profile paused at this facility.",
                    )
                  }
                >
                  {paused ? "Lift profile hold" : "Pause profile"}
                </Button>
              </TableCell>
            </TableRow>
          );
        })}
      </Table>
    </SetupSection>
  );
}

export function FacilitySetup({
  data,
  act,
  operatorId,
  onChooseActivities,
  initialDevice,
}: SetupProps & { onChooseActivities?: () => void; initialDevice?: string }) {
  return (
    <div className="min-w-0 space-y-5">
      <Gateways data={data} act={act} />
      {data.permissions.manage && <BindInstrument data={data} act={act} />}
      {onChooseActivities &&
        data.permissions.approve &&
        data.devices.length > 0 && (
          <section aria-label="Assign CARE activities">
            <Card>
              <CardHeader>
                <CardTitle>
                  <h2>Assign CARE activities</h2>
                </CardTitle>
              </CardHeader>
              <CardContent>
                <Button variant="outline" onClick={onChooseActivities}>
                  Configure a machine
                </Button>
              </CardContent>
            </Card>
          </section>
        )}
      <Commissioning
        key={initialDevice}
        data={data}
        act={act}
        operatorId={operatorId}
        initialDevice={initialDevice}
      />
      {data.permissions.manage && <ProfileHolds data={data} act={act} />}
    </div>
  );
}
