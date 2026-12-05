import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { CircleAlert, ScanBarcode } from "lucide-react";
import {
  Alert,
  AlertDescription,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  Field,
  FieldLabel,
  Input,
  NativeSelect,
  NativeSelectOption,
} from "./care-ui";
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

interface RouteProps {
  facility: string;
  data: Dashboard;
  act: Action;
}

export function TubeRoutes(props: RouteProps) {
  if (!props.data.permissions.approve) return null;
  return <FacilityTubeRoutes key={props.facility} {...props} />;
}

function FacilityTubeRoutes({ facility, data, act }: RouteProps) {
  const id = useId();
  const request = useRef<AbortController | null>(null);
  const [submitting, setSubmitting] = useState(false);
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
    request.current?.abort();
    request.current = new AbortController();
    const { signal } = request.current;
    try {
      const found = await careRequest<Tube>(
        facilityPath(facility, "clinical/tube/"),
        { method: "POST", body: JSON.stringify({ accession }), signal },
      );
      const params = new URLSearchParams({
        encounter: found.encounter_id,
        status: "active",
        limit: "100",
      });
      const result = await careRequest<{ results: Order[] }>(
        api + "?" + params,
        { signal },
      );
      if (signal.aborted) return;
      setTube(found);
      setOrders(result.results);
      setOrderId(
        result.results.some((o) => o.id === found.service_request_id)
          ? found.service_request_id
          : "",
      );
    } catch (e) {
      if (signal.aborted) return;
      setLookupError(
        e instanceof Error ? e.message : "Unable to look up this specimen.",
      );
    } finally {
      if (!signal.aborted) setLoading(false);
    }
  };
  useEffect(() => () => request.current?.abort(), []);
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
  return (
    <section aria-labelledby={id + "-title"}>
      <Card size="sm">
        <CardHeader>
          <CardTitle>
            <h2 id={id + "-title"}>Tube routing</h2>
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <form
            className="flex flex-wrap items-end gap-3"
            onSubmit={lookup}
            aria-busy={loading}
          >
            <Field className="min-w-0 flex-1">
              <FieldLabel htmlFor={id + "-accession"}>
                Scan CARE tube
              </FieldLabel>
              <Input
                id={id + "-accession"}
                required
                autoComplete="off"
                value={accession}
                maxLength={255}
                onChange={(e) => {
                  setTube(undefined);
                  setOrderId("");
                  setLookupError("");
                  setAccession(e.target.value);
                }}
                disabled={loading}
              />
            </Field>
            <Button variant="outline" type="submit" disabled={loading}>
              <ScanBarcode aria-hidden="true" /> Look up tube
            </Button>
          </form>
          {lookupError && (
            <Alert variant="destructive">
              <CircleAlert aria-hidden="true" />
              <AlertDescription>{lookupError}</AlertDescription>
            </Alert>
          )}
          {tube && (
            <form
              className="space-y-4 border-t pt-4"
              aria-busy={submitting}
              onSubmit={async (e) => {
                e.preventDefault();
                if (submitting) return;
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
                setSubmitting(true);
                try {
                  await act(
                    `clinical/${operation}/`,
                    { specimen_id: tube.specimen_id, ...body },
                    "Tube assignment saved.",
                  );
                } finally {
                  setSubmitting(false);
                }
              }}
            >
              <p role="status" className="text-sm text-muted-foreground">
                Scanned accession{" "}
                <strong className="break-all text-foreground">
                  {tube.accession}
                </strong>
              </p>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field>
                  <FieldLabel htmlFor={id + "-operation"}>
                    Tube action
                  </FieldLabel>
                  <NativeSelect
                    className="w-full"
                    id={id + "-operation"}
                    value={operation}
                    onChange={(e) => setOperation(e.target.value)}
                  >
                    <NativeSelectOption value="routes">
                      Route an ordered assay
                    </NativeSelectOption>
                    <NativeSelectOption value="tube-links">
                      Associate another order
                    </NativeSelectOption>
                    <NativeSelectOption value="aliases">
                      Approve short barcode
                    </NativeSelectOption>
                  </NativeSelect>
                </Field>
                {operation === "aliases" ? (
                  <Field>
                    <FieldLabel htmlFor={id + "-alias"}>
                      Short barcode
                    </FieldLabel>
                    <Input
                      id={id + "-alias"}
                      name="alias"
                      required
                      pattern={"[A-Za-z0-9._\\-]{1,64}"}
                      maxLength={64}
                    />
                  </Field>
                ) : (
                  <Field>
                    <FieldLabel htmlFor={id + "-order"}>
                      Order in this encounter
                    </FieldLabel>
                    <NativeSelect
                      className="w-full"
                      id={id + "-order"}
                      value={orderId}
                      onChange={(e) => setOrderId(e.target.value)}
                      required
                    >
                      <NativeSelectOption value="">
                        Choose order
                      </NativeSelectOption>
                      {orders.map((o) => (
                        <NativeSelectOption key={o.id} value={o.id}>
                          {o.title} · {o.id.slice(-8)}
                        </NativeSelectOption>
                      ))}
                    </NativeSelect>
                  </Field>
                )}
                {operation === "routes" && (
                  <>
                    <Field>
                      <FieldLabel htmlFor={id + "-definition"}>
                        Ordered assay
                      </FieldLabel>
                      <NativeSelect
                        className="w-full"
                        id={id + "-definition"}
                        required
                        name="definition_id"
                        key={orderId}
                      >
                        <NativeSelectOption value="">
                          Choose assay
                        </NativeSelectOption>
                        {assays.map((d) => (
                          <NativeSelectOption value={d.id} key={d.id}>
                            {d.title}
                          </NativeSelectOption>
                        ))}
                      </NativeSelect>
                    </Field>
                    <Field>
                      <FieldLabel htmlFor={id + "-instrument"}>
                        Destination instrument
                      </FieldLabel>
                      <NativeSelect
                        className="w-full"
                        id={id + "-instrument"}
                        required
                        name="device_id"
                      >
                        <NativeSelectOption value="">
                          Choose instrument
                        </NativeSelectOption>
                        {data.devices
                          .filter((d) => !d.paused && d.status !== "draft")
                          .map((d) => (
                            <NativeSelectOption key={d.id} value={d.id}>
                              {d.name}
                            </NativeSelectOption>
                          ))}
                      </NativeSelect>
                    </Field>
                  </>
                )}
              </div>
              <Button type="submit" disabled={submitting}>
                Approve{" "}
                {operation === "aliases"
                  ? "short barcode"
                  : operation === "routes"
                    ? "route"
                    : "tube association"}
              </Button>
            </form>
          )}
        </CardContent>
      </Card>
    </section>
  );
}
