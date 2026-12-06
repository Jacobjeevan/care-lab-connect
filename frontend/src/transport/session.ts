import { facilityPath, responseJson, type Catalog } from "../http";

export interface OperatorSession {
  authenticated: boolean;
  csrf_token: string;
  username: string | null;
  operator_id: string | null;
  tenant: string | null;
  facility_id: string | null;
  facility_name: string | null;
  care_web_url: string | null;
  permissions: {
    read: boolean;
    manage: boolean;
    approve: boolean;
    review: boolean;
  };
}
const authBase = "/api/labconnect/v1/auth/";
let csrf = "";
export const sessionChanges = new BroadcastChannel(
  "lab-connect-operator-session",
);

export async function careRequest<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const url = new URL(path, window.location.origin);
  if (
    url.origin !== window.location.origin ||
    !url.pathname.startsWith("/api/labconnect/v1/")
  ) {
    throw new Error("Invalid Lab Connect API destination.");
  }
  const method = (options.method || "GET").toUpperCase();
  const headers = new Headers({ Accept: "application/json" });
  if (options.body) headers.set("Content-Type", "application/json");
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    if (!csrf) throw new Error("Reload the page to start an operator session.");
    headers.set("X-CSRFToken", csrf);
  }
  const response = await fetch(url, {
    ...options,
    method,
    headers,
    credentials: "same-origin",
    cache: "no-store",
    redirect: "error",
  });
  if (
    !url.pathname.startsWith(authBase) &&
    [401, 403].includes(response.status)
  ) {
    // Session-authenticated Django endpoints can return 403 for a signed-out user
    // as well as for an active operator without a specific grant.
    const current = await operatorSession("session");
    if (!current.authenticated) {
      window.dispatchEvent(new Event("lab-connect:session-expired"));
      throw new Error("Your Lab Connect session has expired. Sign in again.");
    }
  }
  return responseJson<T>(response);
}

export async function operatorSession(
  action: "session" | "login" | "logout",
  credentials?: { username: string; password: string },
) {
  const options =
    action === "session"
      ? {}
      : { method: "POST", body: JSON.stringify(credentials ?? {}) };
  const session = await careRequest<OperatorSession>(
    authBase + action + "/",
    options,
  );
  csrf = session.csrf_token;
  if (action !== "session") sessionChanges.postMessage("changed");
  return session;
}

export function catalogPath(facility: string, resource: Catalog) {
  return facilityPath(
    facility,
    resource === "definitions" ? "definitions/" : "clinical/" + resource + "/",
  );
}

export function clinicalOrigin(value: string | null): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    return ["https:", "http:"].includes(url.protocol) &&
      !url.username &&
      !url.password
      ? url.origin
      : null;
  } catch {
    return null;
  }
}
