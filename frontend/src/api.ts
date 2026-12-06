export interface Gateway {
  id: string;
  name: string;
  last_seen: string | null;
  revoked: boolean;
}

export interface AnalytePreview {
  code: string;
  value: string;
  unit: string;
  mapped: boolean;
}

export interface CareActivity {
  id: string;
  slug: string;
  title: string;
  version?: string | number | null;
}

export interface AutomaticOperation {
  state:
    | "needs_activity"
    | "commissioning"
    | "paused"
    | "revoked"
    | "active"
    | "legacy";
  mode: "query" | "push" | "results";
  last_full_sync_at: string | null;
}

export interface Device {
  activities?: CareActivity[];
  activity_revision?: number | null;
  automation?: AutomaticOperation;
  id: string;
  name: string;
  profile: string;
  mode: string;
  status: string;
  paused: boolean;
  source_paused: boolean;
  profile_paused: boolean;
  last_receipt: string | null;
  telemetry?: {
    connected?: boolean;
    last_message_at?: string;
    last_error?: string;
  };
  gateway_id: string;
  queue_depth: number;
  oldest_pending: string | null;
  capabilities: string[];
  commissioning: {
    analytes?: AnalytePreview[];
    connection_ok?: boolean;
    barcode?: string;
  } | null;
}

export interface Mapping {
  id: string;
  device_id: string;
  direction: string;
  source_code: string;
  definition_id: string;
  unit: string;
  specimen_type: string;
  method: string;
  coding_system: string;
  version: number;
}

export interface Assay {
  order_code?: string;
  code?: string;
  service_request_id?: string;
}
export interface Assignment {
  id: string;
  device_id: string;
  accession: string;
  status: string;
  revision: number;
  assays: (Assay | string)[];
  mode: string;
  service_request_id?: string;
}
export interface Receipt {
  id: string;
  device_id: string;
  status: string;
  received_at: string;
}
export interface ExceptionRow {
  id: string;
  device_id: string;
  code: string;
  detail: unknown;
  open: boolean;
  assignment_id?: string;
}
export interface Dashboard {
  activity_setup?: boolean;
  permissions: {
    read: boolean;
    manage: boolean;
    approve: boolean;
    review: boolean;
  };
  demo: boolean;
  gateways: Gateway[];
  devices: Device[];
  mappings: Mapping[];
  assignments: Assignment[];
  receipts: Receipt[];
  exceptions: ExceptionRow[];
  clinical_links: {
    assignment_id: string;
    observation__diagnostic_report__external_id: string;
    observation__patient__external_id: string;
  }[];
}

export interface Definition {
  id: string;
  title: string;
  slug: string;
  permitted_unit?: { code: string } | null;
  method?: { code: string } | null;
  code?: { system: string; code: string };
}
export { careRequest, catalogPath } from "#transport";
export { facilityPath } from "./http";
export type Action = (
  path: string,
  payload: Record<string, unknown>,
  message: string,
) => Promise<Record<string, unknown> | undefined>;
