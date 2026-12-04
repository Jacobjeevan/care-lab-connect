import { useEffect, useState, type FormEvent } from "react";
import { Check, KeyRound, Plus, Search } from "lucide-react";
import {
  type Action,
  careRequest,
  type Dashboard,
  type Definition,
} from "./api";
import { Chip, Table } from "./LabConsole";
import { label, time } from "./presentation";
import cbc from "../../profiles/cbc-hl7-v1.json";
import chem from "../../profiles/chem-astm-v1.json";

const profiles = [cbc, chem];
function values(e: FormEvent<HTMLFormElement>) {
  e.preventDefault();
  return Object.fromEntries(
    Array.from(new FormData(e.currentTarget), ([k, v]) => [
      k,
      String(v).trim(),
    ]),
  );
}
export function MappingApprovals({
  facility,
  data,
  act,
}: {
  facility: string;
  data: Dashboard;
  act: Action;
}) {
  const [deviceId, setDeviceId] = useState(data.devices[0]?.id ?? "");
  const device = data.devices.find((d) => d.id === deviceId);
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
          `/api/v1/observation_definition/?${params}`,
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
    <>
      {data.permissions.approve && (
        <section className="lc-panel">
          <div className="lc-panel-head">
            <h2>Approve an assay mapping</h2>
          </div>
          <form
            className="lc-form"
            onSubmit={async (e) => {
              const input = values(e);
              if (!definition || !assay) return;
              await act(
                "mappings/",
                {
                  ...input,
                  device_id: deviceId,
                  source_code: source,
                  definition_id: definition.id,
                  unit: assay.unit,
                  method: definition.method?.code ?? "",
                  coding_system: `urn:ohc:lab-connect:${device?.profile}`,
                },
                "Mapping revision approved.",
              );
            }}
          >
            <label>
              Instrument
              <select
                required
                value={deviceId}
                onChange={(e) => {
                  setDeviceId(e.target.value);
                  setSource("");
                }}
              >
                <option value="">Choose instrument</option>
                {data.devices.map((d) => (
                  <option value={d.id} key={d.id}>
                    {d.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Direction
              <select name="direction" key={deviceId} required>
                <option value="result">Incoming result</option>
                {device?.mode !== "results" && (
                  <option value="order">Outgoing order</option>
                )}
              </select>
            </label>
            <label>
              Instrument assay
              <select
                required
                value={source}
                onChange={(e) => setSource(e.target.value)}
              >
                <option value="">Choose source code</option>
                {profile?.assays.map((a) => (
                  <option key={a.code}>{a.code}</option>
                ))}
              </select>
            </label>
            <label>
              Find CARE definition
              <div className="lc-search">
                <Search size={15} />
                <input
                  placeholder="Search by title"
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value);
                    setDefinitionId("");
                  }}
                />
              </div>
            </label>
            <label>
              CARE observation definition
              <select
                required
                value={definitionId}
                onChange={(e) => setDefinitionId(e.target.value)}
              >
                <option value="">Choose definition</option>
                {definitions.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.title} · {d.slug}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Specimen type code
              <input
                required
                name="specimen_type"
                key={source}
                defaultValue={assay?.specimen ?? ""}
              />
            </label>
            {lookupError && (
              <p role="alert" className="lc-full">
                {lookupError}
              </p>
            )}
            {definition && assay && (
              <dl className="lc-preview lc-full">
                <div>
                  <dt>Instrument unit</dt>
                  <dd>{assay.unit}</dd>
                </div>
                <div>
                  <dt>CARE unit</dt>
                  <dd>{definition.permitted_unit?.code ?? "Unspecified"}</dd>
                </div>
                <div>
                  <dt>Method</dt>
                  <dd>{definition.method?.code ?? "Unspecified"}</dd>
                </div>
                <div>
                  <dt>Source coding system</dt>
                  <dd>urn:ohc:lab-connect:{device?.profile}</dd>
                </div>
                <div>
                  <dt>CARE coding system</dt>
                  <dd>{definition.code?.system ?? "Unspecified"}</dd>
                </div>
              </dl>
            )}
            <div className="lc-full">
              <button disabled={!definition || !assay} className="lc-primary">
                <Check size={16} />
                Approve mapping
              </button>
            </div>
          </form>
        </section>
      )}
      <section className="lc-panel">
        <div className="lc-panel-head">
          <h2>Approved mappings</h2>
        </div>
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
            <tr key={m.id}>
              <td>{data.devices.find((d) => d.id === m.device_id)?.name}</td>
              <td>{label(m.direction)}</td>
              <td>
                <b>{m.source_code}</b>
              </td>
              <td>
                {definitions.find((d) => d.id === m.definition_id)?.title ??
                  m.definition_id}
              </td>
              <td>
                {m.specimen_type} · {m.unit}
              </td>
              <td>v{m.version}</td>
            </tr>
          ))}
        </Table>
      </section>
    </>
  );
}

export function FacilitySetup({ data, act }: { data: Dashboard; act: Action }) {
  const [profileId, setProfile] = useState(profiles[0].id);
  const [mode, setMode] = useState("query");
  const profile = profiles.find((p) => p.id === profileId)!;
  const [deviceId, setDevice] = useState(data.devices[0]?.id ?? "");
  const device = data.devices.find((d) => d.id === deviceId);
  const [credential, setCredential] = useState<{
    key: string;
    until: string;
  }>();
  const [confirm, setConfirm] = useState<{
    id: string;
    name: string;
    operation: "rotate" | "revoke";
  }>();
  const [qualify, setQualify] = useState("simulated");
  const reveal = (r: Record<string, unknown> | undefined) => {
    if (r && typeof r.credential === "string")
      setCredential({ key: r.credential, until: String(r.expires_at ?? "") });
  };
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
    <>
      <section className="lc-panel">
        <div className="lc-panel-head">
          <h2>Facility gateways</h2>
        </div>
        <Table
          heads={["Gateway", "Last contact", "Access", "Actions"]}
          empty="No gateways enrolled."
        >
          {data.gateways.map((g) => (
            <tr key={g.id}>
              <td>
                <b>{g.name}</b>
              </td>
              <td>{time(g.last_seen)}</td>
              <td>
                <Chip
                  value={
                    g.revoked
                      ? "revoked"
                      : g.last_seen
                        ? "enrolled"
                        : "awaiting_enrolment"
                  }
                />
              </td>
              <td>
                {data.permissions.manage && !g.revoked && (
                  <div className="lc-row">
                    {(["rotate", "revoke"] as const).map((op) => (
                      <button
                        key={op}
                        className="lc-btn"
                        onClick={() =>
                          setConfirm({ id: g.id, name: g.name, operation: op })
                        }
                      >
                        {label(op)}
                      </button>
                    ))}
                  </div>
                )}
              </td>
            </tr>
          ))}
        </Table>
        {confirm && (
          <div className="lc-confirm">
            <b>
              {label(confirm.operation)} credentials for {confirm.name}?
            </b>
            <p>The gateway will lose access with its current credential.</p>
            <div className="lc-row">
              <button className="lc-btn" onClick={() => setConfirm(undefined)}>
                Cancel
              </button>
              <button
                className="lc-primary"
                onClick={async () => {
                  const r = await act(
                    `gateways/${confirm.id}/${confirm.operation}/`,
                    {},
                    confirm.operation === "revoke"
                      ? "Gateway access revoked."
                      : "Gateway credential rotated.",
                  );
                  if (r) {
                    setCredential(undefined);
                    reveal(r);
                    setConfirm(undefined);
                  }
                }}
              >
                Confirm {confirm.operation}
              </button>
            </div>
          </div>
        )}
        {data.permissions.manage && (
          <form
            className="lc-inline"
            onSubmit={async (e) => {
              const input = values(e);
              setCredential(undefined);
              reveal(
                await act(
                  "enroll/",
                  input,
                  "Single-use enrolment credential issued.",
                ),
              );
            }}
          >
            <label>
              New gateway name
              <input
                required
                maxLength={120}
                name="name"
                placeholder="e.g. Main laboratory"
              />
            </label>
            <button className="lc-primary">
              <KeyRound size={15} />
              Issue credential
            </button>
          </form>
        )}
        {credential && (
          <div role="status" className="lc-secret">
            <b>Single-use gateway credential</b>
            <p>Expires {time(credential.until)}. Enter it at the gateway.</p>
            <code>{credential.key}</code>
            <button className="lc-btn" onClick={() => setCredential(undefined)}>
              Hide credential
            </button>
          </div>
        )}
      </section>
      {data.permissions.manage && (
        <section className="lc-panel">
          <div className="lc-panel-head">
            <h2>Bind an instrument</h2>
          </div>
          <form
            className="lc-form"
            onSubmit={async (e) => {
              const f = values(e);
              const connection =
                profile.transport === "serial-astm"
                  ? { transport: "astm-serial", port: f.port, baud: 9600 }
                  : {
                      transport: "mllp",
                      listen: f.listen,
                      peer_ip: f.peer_ip,
                      ...(mode === "push"
                        ? { push_address: f.push_address }
                        : {}),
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
            <label>
              Instrument name
              <input required name="name" maxLength={120} />
            </label>
            <label>
              Gateway
              <select required name="gateway_id">
                <option value="">Choose gateway</option>
                {data.gateways
                  .filter((g) => !g.revoked)
                  .map((g) => (
                    <option key={g.id} value={g.id}>
                      {g.name}
                    </option>
                  ))}
              </select>
            </label>
            <label>
              Profile revision
              <select
                value={profileId}
                onChange={(e) => {
                  setProfile(e.target.value);
                  setMode("results");
                }}
              >
                {profiles.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.model} · v{p.revision}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Workflow
              <select value={mode} onChange={(e) => setMode(e.target.value)}>
                {(["results", "query", "push"] as const)
                  .filter((k) => profile.capabilities[k].supported)
                  .map((k) => (
                    <option key={k} value={k}>
                      {label(k)}
                    </option>
                  ))}
              </select>
            </label>
            {profile.transport === "serial-astm" ? (
              <label>
                Serial port
                <input
                  required
                  name="port"
                  placeholder="/dev/ttyUSB0 or COM3"
                />
              </label>
            ) : (
              <>
                <label>
                  Gateway listen address
                  <input required name="listen" placeholder="192.0.2.10:2575" />
                </label>
                <label>
                  Instrument IP address
                  <input required name="peer_ip" placeholder="192.0.2.11" />
                </label>
                {mode === "push" && (
                  <label>
                    Instrument order address
                    <input
                      required
                      name="push_address"
                      placeholder="192.0.2.11:2576"
                    />
                  </label>
                )}
              </>
            )}
            <div className="lc-full">
              <button className="lc-primary">
                <Plus size={16} />
                Bind instrument
              </button>
            </div>
          </form>
        </section>
      )}
      <section className="lc-panel">
        <div className="lc-panel-head">
          <h2>Commissioning</h2>
        </div>
        <div className="lc-form">
          <label>
            Test instrument
            <select
              value={deviceId}
              onChange={(e) => setDevice(e.target.value)}
            >
              <option value="">Choose instrument</option>
              {data.devices.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
          </label>
          {device && (
            <div className="lc-align">
              <Chip value={device.paused ? "paused" : device.status} />
            </div>
          )}
        </div>
        {device && (
          <div key={device.id}>
            {data.permissions.review && (
              <form
                className="lc-form"
                onSubmit={(e) => {
                  const f = values(e);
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
                <label>
                  Commissioning barcode
                  <input name="barcode" autoComplete="off" required />
                </label>
                <label>
                  Test receipt
                  <select name="receipt_id" required>
                    <option value="">Choose test receipt</option>
                    {data.receipts
                      .filter(
                        (r) =>
                          r.device_id === device.id &&
                          r.status === "commissioning",
                      )
                      .map((r) => (
                        <option value={r.id} key={r.id}>
                          {time(r.received_at)} · {r.id}
                        </option>
                      ))}
                  </select>
                </label>
                <div className="lc-full lc-row">
                  <label className="lc-check">
                    <input required type="checkbox" />I verified the physical or
                    simulated connection.
                  </label>
                  <button className="lc-btn">Inspect test run</button>
                </div>
              </form>
            )}
            {!!device.commissioning?.analytes?.length && (
              <Table
                heads={[
                  "Source assay",
                  "Value",
                  "Source unit",
                  "Result mapping",
                ]}
                empty="No commissioning analytes."
              >
                {device.commissioning.analytes.map((a, i) => (
                  <tr key={i}>
                    <td>{a.code}</td>
                    <td>{a.value}</td>
                    <td>{a.unit}</td>
                    <td>{a.mapped ? "Approved" : "Needs approval"}</td>
                  </tr>
                ))}
              </Table>
            )}
            {data.permissions.approve &&
              device.commissioning?.connection_ok && (
                <form
                  className="lc-form"
                  onSubmit={(e) => {
                    const f = values(e);
                    void act(
                      `devices/${device.id}/activate/`,
                      {
                        level: qualify,
                        ...(qualify === "bench_verified"
                          ? {
                              evidence: Object.fromEntries(
                                [
                                  "model",
                                  "firmware",
                                  "host_mode",
                                  "approver",
                                  "date",
                                  "record",
                                ].map((k) => [k, f[k]]),
                              ),
                            }
                          : {}),
                      },
                      "Qualification recorded.",
                    );
                  }}
                >
                  <label>
                    Qualification level
                    <select
                      value={qualify}
                      onChange={(e) => setQualify(e.target.value)}
                    >
                      <option value="simulated">Simulated</option>
                      <option
                        value="bench_verified"
                        disabled={
                          !device.capabilities.every(
                            (c) =>
                              profiles.find((p) => p.id === device.profile)
                                ?.capabilities[c as "results"]?.evidence ===
                              "bench_verified",
                          )
                        }
                      >
                        Bench verified (signed qualification required)
                      </option>
                    </select>
                  </label>
                  {qualify === "bench_verified" &&
                    [
                      "model",
                      "firmware",
                      "host_mode",
                      "approver",
                      "date",
                      "record",
                    ].map((k) => (
                      <label key={k}>
                        {label(k)}
                        <input
                          required
                          name={k}
                          type={k === "date" ? "date" : "text"}
                        />
                      </label>
                    ))}
                  <div className="lc-align">
                    <button className="lc-primary">Activate instrument</button>
                  </div>
                </form>
              )}
            {data.permissions.manage && (
              <div className="lc-inline">
                <button
                  className="lc-btn"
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
                </button>
              </div>
            )}
          </div>
        )}
      </section>
      {data.permissions.manage && (
        <section className="lc-panel">
          <div className="lc-panel-head">
            <h2>Profile holds</h2>
          </div>
          <Table
            heads={[
              "Profile revision",
              "Affected instruments",
              "Facility hold",
              "Action",
            ]}
            empty="No profiles assigned at this facility."
          >
            {Array.from(new Set(data.devices.map((d) => d.profile))).map(
              (id) => {
                const devices = data.devices.filter((d) => d.profile === id);
                const paused = devices.some((d) => d.profile_paused);
                return (
                  <tr key={id}>
                    <td>{id}</td>
                    <td>{devices.map((d) => d.name).join(", ")}</td>
                    <td>{paused ? "Paused" : "Available"}</td>
                    <td>
                      <button
                        className="lc-btn"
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
                      </button>
                    </td>
                  </tr>
                );
              },
            )}
          </Table>
        </section>
      )}
    </>
  );
}
