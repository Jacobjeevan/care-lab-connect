import { useEffect, useId, useRef, useState } from "react";
import { CircleAlert } from "lucide-react";
import { careRequest, facilityPath, type Action, type Dashboard } from "./api";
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
  NativeSelect,
  NativeSelectOption,
  Textarea,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "./care-ui";
import { time } from "./presentation";
import { sourceStatus } from "./Provenance";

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
interface ReviewProps {
  facility: string;
  data: Dashboard;
  act: Action;
}

export function ClinicalReview(props: ReviewProps) {
  if (!props.data.permissions.review) return null;
  return <FacilityClinicalReview key={props.facility} {...props} />;
}

function FacilityClinicalReview({ facility, data, act }: ReviewProps) {
  const id = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  const trigger = useRef<HTMLElement | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [rows, setRows] = useState<OpenCase[]>();
  const [selected, setSelected] = useState("");
  const [preview, setPreview] = useState<Preview>();
  const [action, setAction] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    careRequest<OpenCase[]>(facilityPath(facility, "clinical/cases/"), {
      signal: controller.signal,
    })
      .then((r) => {
        if (!controller.signal.aborted) {
          setRows(r);
          setSelected((id) => (r.some((item) => item.id === id) ? id : ""));
          setError("");
        }
      })
      .catch((e) => {
        if (!controller.signal.aborted) {
          setRows(undefined);
          setSelected("");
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
        if (!controller.signal.aborted) {
          setPreview(r);
          setError("");
        }
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      });
    return () => controller.abort();
  }, [facility, selected]);
  useEffect(() => {
    if (preview) heading.current?.focus();
  }, [preview]);

  const closePreview = () => {
    setSelected("");
    trigger.current?.focus();
  };
  return (
    <div className="space-y-4">
      <section aria-labelledby={id + "-cases"}>
        <Card size="sm">
          <CardHeader>
            <CardTitle>
              <h2 id={id + "-cases"}>Held clinical results</h2>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {error && (
              <Alert variant="destructive">
                <CircleAlert aria-hidden="true" />
                <AlertDescription>{error}</AlertDescription>
              </Alert>
            )}
            {rows && rows.length > 0 ? (
              <Table aria-labelledby={id + "-cases"}>
                <TableHeader>
                  <TableRow>
                    {["Instrument", "Assay", "Reason for review", "Action"].map(
                      (label) => (
                        <TableHead scope="col" key={label}>
                          {label}
                        </TableHead>
                      ),
                    )}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.map((r) => (
                    <TableRow
                      key={r.id}
                      data-state={selected === r.id ? "selected" : undefined}
                    >
                      <TableCell>
                        {data.devices.find((d) => d.id === r.device_id)?.name ??
                          "Instrument unavailable"}
                      </TableCell>
                      <TableCell className="font-medium">{r.code}</TableCell>
                      <TableCell className="whitespace-normal">
                        {r.reason}
                      </TableCell>
                      <TableCell>
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          aria-expanded={selected === r.id}
                          onClick={(e) => {
                            trigger.current = e.currentTarget;
                            setSelected(r.id);
                          }}
                        >
                          Preview result
                        </Button>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            ) : (
              !error && (
                <p className="text-sm text-muted-foreground" role="status">
                  {rows
                    ? "No clinical results await a decision."
                    : "Loading clinical cases…"}
                </p>
              )
            )}
          </CardContent>
        </Card>
      </section>
      {selected && !preview && !error && (
        <p role="status" className="text-sm text-muted-foreground">
          Loading result preview…
        </p>
      )}
      {preview && preview.id === selected && (
        <section aria-labelledby={id + "-decision-heading"}>
          <Card size="sm">
            <CardHeader>
              <CardTitle>
                <h2 id={id + "-decision-heading"} ref={heading} tabIndex={-1}>
                  Decision for {preview.code}
                </h2>
              </CardTitle>
            </CardHeader>
            <CardContent>
              <form
                className="space-y-4"
                aria-busy={submitting}
                onSubmit={async (e) => {
                  e.preventDefault();
                  if (submitting) return;
                  const note = String(
                    new FormData(e.currentTarget).get("note") ?? "",
                  ).trim();
                  setSubmitting(true);
                  try {
                    const result = await act(
                      `clinical/cases/${preview.id}/`,
                      { action, note, preview: preview.preview },
                      "Clinical review decision recorded.",
                    );
                    if (result) closePreview();
                  } finally {
                    setSubmitting(false);
                  }
                }}
              >
                <Alert variant="warning" role="note">
                  <CircleAlert aria-hidden="true" />
                  <AlertDescription>{preview.reason}</AlertDescription>
                </Alert>
                <dl className="grid gap-4 rounded-md border bg-muted/30 p-4 sm:grid-cols-2 lg:grid-cols-3">
                  {[
                    [
                      "Original CARE result",
                      [
                        preview.original_value?.value ?? "None",
                        preview.original_value?.unit?.code,
                      ]
                        .filter((v) => v !== undefined)
                        .join(" "),
                    ],
                    [
                      "Incoming result",
                      `${preview.source.comparator}${preview.source.value || "Missing"} ${preview.source.unit}`.trim(),
                    ],
                    ["Instrument flag", preview.source.flags || "—"],
                    [
                      "Reference interval",
                      preview.source.reference_range || "—",
                    ],
                    ["Source status", sourceStatus(preview.source.status)],
                    ["Instrument time", time(preview.source.instrument_time)],
                  ].map(([title, value]) => (
                    <div key={title} className="min-w-0">
                      <dt className="text-xs text-muted-foreground">{title}</dt>
                      <dd className="mt-1 break-words text-sm font-medium">
                        {value}
                      </dd>
                    </div>
                  ))}
                </dl>
                <Field>
                  <FieldLabel htmlFor={id + "-decision"}>
                    Clinical decision
                  </FieldLabel>
                  <NativeSelect
                    className="w-full"
                    id={id + "-decision"}
                    required
                    value={action}
                    onChange={(e) => setAction(e.target.value)}
                  >
                    <NativeSelectOption value="">
                      Choose a decision
                    </NativeSelectOption>
                    {preview.can_reprocess && (
                      <NativeSelectOption value="reprocess">
                        Post using the previewed mapping
                      </NativeSelectOption>
                    )}
                    <NativeSelectOption value="document_amendment">
                      Document laboratory amendment
                    </NativeSelectOption>
                    <NativeSelectOption value="dismiss">
                      Dismiss proposed result
                    </NativeSelectOption>
                  </NativeSelect>
                </Field>
                <Field>
                  <FieldLabel htmlFor={id + "-note"}>
                    Review note or amendment reference
                  </FieldLabel>
                  <Textarea
                    id={id + "-note"}
                    required
                    name="note"
                    minLength={5}
                    maxLength={1000}
                    rows={3}
                  />
                </Field>
                <div className="flex flex-wrap justify-end gap-2">
                  <Button
                    variant="outline"
                    type="button"
                    disabled={submitting}
                    onClick={closePreview}
                  >
                    Cancel
                  </Button>
                  <Button type="submit" disabled={!action || submitting}>
                    Record decision
                  </Button>
                </div>
              </form>
            </CardContent>
          </Card>
        </section>
      )}
    </div>
  );
}
