import { useEffect, useState, type FormEvent } from "react";
import { careRequest, facilityPath, type Action, type Dashboard } from "./api";

interface Tube {
  accession: string;
  specimen_id: string;
  service_request_id: string;
  encounter_id: string;
}
interface Order {
  id: string;
  title: string;
  activity_definition?: { slug: string } | null;
}

export function TubeRoutes({
  facility,
  data,
  act,
}: {
  facility: string;
  data: Dashboard;
  act: Action;
}) {
  const [accession, setAccession] = useState("");
  const [tube, setTube] = useState<Tube>();
  const [orders, setOrders] = useState<Order[]>([]);
  const [orderId, setOrderId] = useState("");
  const [assays, setAssays] = useState<{ id: string; title: string }[]>([]);
  const [lookupError, setLookupError] = useState("");
  const [loading, setLoading] = useState(false);
  const [operation, setOperation] = useState("routes");
  const api = `/api/v1/facility/${encodeURIComponent(facility)}/service_request/`;
  const lookup = async (e: FormEvent) => {
    e.preventDefault();
    setLookupError("");
    setTube(undefined);
    setOrders([]);
    setOrderId("");
    setLoading(true);
    try {
      const found = await careRequest<Tube>(
        facilityPath(facility, "clinical/tube/"),
        { method: "POST", body: JSON.stringify({ accession }) },
      );
      const params = new URLSearchParams({
        encounter: found.encounter_id,
        status: "active",
        limit: "100",
      });
      const result = await careRequest<{ results: Order[] }>(
        api + "?" + params,
      );
      setTube(found);
      setOrders(result.results);
      setOrderId(
        result.results.some((o) => o.id === found.service_request_id)
          ? found.service_request_id
          : "",
      );
    } catch (e) {
      setLookupError(
        e instanceof Error ? e.message : "Unable to look up this specimen.",
      );
    } finally {
      setLoading(false);
    }
  };
  useEffect(() => {
    setAssays([]);
    if (!orderId) return;
    const controller = new AbortController();
    const { signal } = controller;
    async function loadAssays() {
      const order = await careRequest<Order>(api + orderId + "/", { signal });
      const slug = order.activity_definition?.slug;
      if (!slug) return;
      const panel = await careRequest<{
        observation_result_requirements: { id: string; title: string }[];
      }>(
        `/api/v1/facility/${encodeURIComponent(facility)}/activity_definition/${encodeURIComponent(slug)}/`,
        { signal },
      );
      if (!signal.aborted) {
        setAssays(panel.observation_result_requirements);
        setLookupError("");
      }
    }
    loadAssays().catch((e) => {
      if (!signal.aborted) setLookupError(e.message);
    });
    return () => controller.abort();
  }, [api, facility, orderId]);
  if (!data.permissions.approve) return null;
  return (
    <section className="lc-panel">
      <div className="lc-panel-head">
        <h2>Tube routing</h2>
      </div>
      <form className="lc-inline" onSubmit={lookup}>
        <label>
          Scan CARE tube
          <input
            required
            autoComplete="off"
            value={accession}
            onChange={(e) => {
              setTube(undefined);
              setAccession(e.target.value);
            }}
            disabled={loading}
          />
        </label>
        <button className="lc-btn" disabled={loading}>
          Look up tube
        </button>
      </form>
      {lookupError && (
        <p role="alert" className="lc-alert">
          {lookupError}
        </p>
      )}
      {tube && (
        <form
          className="lc-form"
          onSubmit={async (e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            const body =
              operation === "aliases"
                ? { alias: f.get("alias") }
                : operation === "routes"
                  ? {
                      service_request_id: orderId,
                      definition_id: f.get("definition_id"),
                      device_id: f.get("device_id"),
                    }
                  : { service_request_id: orderId };
            await act(
              `clinical/${operation}/`,
              { specimen_id: tube.specimen_id, ...body },
              "Tube assignment saved.",
            );
          }}
        >
          <p className="lc-full">
            Scanned accession <b>{tube.accession}</b>
          </p>
          <label>
            Action
            <select
              aria-label="Tube action"
              value={operation}
              onChange={(e) => setOperation(e.target.value)}
            >
              <option value="routes">Route an ordered assay</option>
              <option value="tube-links">Associate another order</option>
              <option value="aliases">Approve short barcode</option>
            </select>
          </label>
          {operation === "aliases" ? (
            <label>
              Short barcode
              <input
                name="alias"
                required
                pattern="[A-Za-z0-9._\u002d]{1,64}"
                maxLength={64}
              />
            </label>
          ) : (
            <label>
              Order in this encounter
              <select
                value={orderId}
                onChange={(e) => setOrderId(e.target.value)}
                required
              >
                <option value="">Choose order</option>
                {orders.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.title} · {o.id.slice(-8)}
                  </option>
                ))}
              </select>
            </label>
          )}
          {operation === "routes" && (
            <>
              <label>
                Ordered assay
                <select required name="definition_id" key={orderId}>
                  <option value="">Choose assay</option>
                  {assays.map((d) => (
                    <option value={d.id} key={d.id}>
                      {d.title}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Destination instrument
                <select required name="device_id">
                  <option value="">Choose instrument</option>
                  {data.devices
                    .filter((d) => !d.paused && d.status !== "draft")
                    .map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.name}
                      </option>
                    ))}
                </select>
              </label>
            </>
          )}
          <div className="lc-full">
            <button className="lc-primary">
              Approve{" "}
              {operation === "aliases"
                ? "short barcode"
                : operation === "routes"
                  ? "route"
                  : "tube association"}
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
