import { useEffect, useId, useRef, useState } from "react";
import { careRequest, facilityPath } from "./api";
import { CircleAlert } from "lucide-react";
import {
  Alert,
  AlertDescription,
  Button,
  Card,
  CardAction,
  CardContent,
  CardHeader,
  CardTitle,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "./care-ui";
import { time } from "./presentation";

const sourceStatuses: Record<string, string> = {
  P: "Preliminary (P)",
  F: "Final at instrument (F)",
  C: "Correction (C)",
};

export function sourceStatus(code: string) {
  return sourceStatuses[code] ?? code;
}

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
interface ProvenanceProps {
  facility: string;
  report: string;
  close: () => void;
}
export function ProvenancePanel(props: ProvenanceProps) {
  return (
    <ReportProvenance key={props.facility + "/" + props.report} {...props} />
  );
}
function ReportProvenance({ facility, report, close }: ProvenanceProps) {
  const id = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    const trigger = document.activeElement;
    heading.current?.focus();
    return () => {
      if (trigger instanceof HTMLElement && trigger.isConnected)
        trigger.focus();
    };
  }, []);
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
    <section aria-labelledby={id}>
      <Card size="sm">
        <CardHeader>
          <CardTitle>
            <h2 id={id} ref={heading} tabIndex={-1}>
              Instrument result provenance
            </h2>
          </CardTitle>
          <CardAction>
            <Button variant="outline" size="sm" onClick={close}>
              Close
            </Button>
          </CardAction>
        </CardHeader>
        <CardContent>
          {error && (
            <Alert variant="destructive">
              <CircleAlert aria-hidden="true" />
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}
          {rows && rows.length > 0 ? (
            <Table aria-labelledby={id}>
              <TableHeader>
                <TableRow>
                  {[
                    "Assay / run",
                    "Source value",
                    "Interval / flag",
                    "Source status",
                    "Instrument time / receipt",
                    "Profile / mapping revision",
                  ].map((label) => (
                    <TableHead key={label} scope="col">
                      {label}
                    </TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((r) => (
                  <TableRow key={r.analyte_id}>
                    <TableCell>
                      <span className="font-medium">{r.source.code}</span>
                      <small className="block text-muted-foreground">
                        {r.run_id}
                      </small>
                    </TableCell>
                    <TableCell className="font-medium tabular-nums">
                      {r.source.comparator}
                      {r.source.value || "Missing"} {r.source.unit}
                    </TableCell>
                    <TableCell>
                      {r.source.reference_range || "—"} ·{" "}
                      {r.source.flags || "—"}
                    </TableCell>
                    <TableCell>{sourceStatus(r.source.status)}</TableCell>
                    <TableCell>
                      {time(r.source.instrument_time)}
                      <small className="block text-muted-foreground">
                        {time(r.received_at)}
                      </small>
                    </TableCell>
                    <TableCell>
                      {r.profile}
                      <small className="block max-w-64 break-all whitespace-normal text-muted-foreground">
                        Work v{r.version} · Mapping {r.mapping_id}
                      </small>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : (
            !error && (
              <p role="status" className="text-sm text-muted-foreground">
                {rows
                  ? "No instrument provenance for this report."
                  : "Loading provenance…"}
              </p>
            )
          )}
        </CardContent>
      </Card>
    </section>
  );
}
