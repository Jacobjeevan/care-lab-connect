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

export interface Device {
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
declare global {
  interface Window {
    CARE_API_URL?: string;
  }
}

export async function careRequest<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const token = window.localStorage.getItem("care_access_token");
  if (!token) throw new Error("Your CARE session has ended. Sign in again.");
  const response = await fetch(
    new URL(path, window.CARE_API_URL || window.location.origin),
    {
      ...options,
      cache: "no-store",
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: "application/json",
        ...(options.body ? { "Content-Type": "application/json" } : {}),
      },
    },
  );
  if (!response.ok) {
    if (response.status === 403)
      throw new Error(
        "Your CARE role cannot perform this action at this facility.",
      );
    if (response.status === 401)
      throw new Error("Your CARE session has expired. Sign in again.");
    const data = await response.json().catch(() => ({}));
    const detail =
      data.detail ??
      data.error ??
      data.code ??
      (Array.isArray(data)
        ? data[0]
        : Object.values(data).find(
            (v): v is string[] => Array.isArray(v) && typeof v[0] === "string",
          )?.[0]);
    throw new Error(
      typeof detail === "string"
        ? detail.replaceAll("_", " ")
        : `CARE could not complete the request (HTTP ${response.status}). Refresh and try again.`,
    );
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
export function facilityPath(facility: string, resource: string) {
  return `/api/labconnect/v1/facilities/${encodeURIComponent(facility)}/${resource}`;
}
export type Action = (
  path: string,
  payload: Record<string, unknown>,
  message: string,
) => Promise<Record<string, unknown> | undefined>;
