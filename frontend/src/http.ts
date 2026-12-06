export async function responseJson<T>(
  response: Response,
  legacy = false,
): Promise<T> {
  if (!response.ok) {
    if (response.status === 403 && legacy)
      throw new Error(
        "Your CARE role cannot perform this action at this facility.",
      );
    if (response.status === 401 && legacy)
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
        : `Lab Connect could not complete the request (HTTP ${response.status}). Refresh and try again.`,
    );
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
export function facilityPath(facility: string, resource: string) {
  return `/api/labconnect/v1/facilities/${encodeURIComponent(facility)}/${resource}`;
}

export type Catalog = "definitions" | "orders" | "panels";
