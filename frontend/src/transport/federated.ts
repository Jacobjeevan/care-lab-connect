import { responseJson, type Catalog } from "../http";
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
  return responseJson<T>(response, true);
}
export function catalogPath(facility: string, resource: Catalog) {
  if (resource === "definitions") return "/api/v1/observation_definition/";
  const base = "/api/v1/facility/" + encodeURIComponent(facility) + "/";
  return (
    base + (resource === "orders" ? "service_request/" : "activity_definition/")
  );
}
