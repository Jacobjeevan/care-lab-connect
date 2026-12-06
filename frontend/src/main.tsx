import { useCallback, useEffect, useState, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import { Building2, FlaskConical, LogOut } from "lucide-react";
import {
  Alert,
  AlertDescription,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Field,
  FieldLabel,
  Input,
} from "./care-ui";
import { LabConsole } from "./LabConsole";
import {
  clinicalOrigin,
  sessionChanges,
  operatorSession,
  type OperatorSession,
} from "./transport/session";
import "./style.css";
import "./standalone.css";

const loginPath = "/login";
const facilityPath = (id: string) => "/facilities/" + encodeURIComponent(id);
const errorText = (error: unknown) =>
  error instanceof Error ? error.message : "Unable to reach Lab Connect.";

function Brand() {
  return (
    <span className="app-brand">
      <span className="app-mark">
        <FlaskConical aria-hidden="true" size={21} />
      </span>{" "}
      Lab Connect
    </span>
  );
}

function SignIn({
  onSignIn,
}: {
  onSignIn: (session: OperatorSession) => void;
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      onSignIn(
        await operatorSession("login", {
          username: String(form.get("username") ?? ""),
          password: String(form.get("password") ?? ""),
        }),
      );
    } catch (error) {
      setError(errorText(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="app-signin">
      <div className="app-login-stack">
        <Brand />
        <Card className="app-login-card">
          <CardHeader>
            <CardTitle>
              <h1>Operator sign in</h1>
            </CardTitle>
            <CardDescription>
              Use the Lab Connect account issued by your laboratory.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form className="app-login-form" onSubmit={submit}>
              <Field>
                <FieldLabel htmlFor="operator-username">Username</FieldLabel>
                <Input
                  id="operator-username"
                  name="username"
                  autoComplete="username"
                  required
                  autoFocus
                />
              </Field>
              <Field>
                <FieldLabel htmlFor="operator-password">Password</FieldLabel>
                <Input
                  id="operator-password"
                  name="password"
                  type="password"
                  autoComplete="current-password"
                  required
                />
              </Field>
              {error && (
                <Alert variant="destructive">
                  <AlertDescription>{error}</AlertDescription>
                </Alert>
              )}
              <Button type="submit" disabled={busy}>
                {busy ? "Signing in…" : "Sign in"}
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>
    </main>
  );
}

function App() {
  const [session, setSession] = useState<OperatorSession>();
  const [error, setError] = useState("");
  const [loggingOut, setLoggingOut] = useState(false);
  const [, recheckPath] = useState(0);

  const showSession = useCallback((next: OperatorSession) => {
    const entry = ["/", loginPath, loginPath + "/"].includes(
      window.location.pathname,
    );
    if (next.authenticated && next.facility_id && entry)
      window.history.replaceState(
        null,
        "",
        facilityPath(next.facility_id) + window.location.search,
      );
    else if (!next.authenticated && window.location.pathname === "/")
      window.history.replaceState(null, "", loginPath);
    setError("");
    setSession(next);
  }, []);

  const refreshSession = useCallback(async () => {
    setSession(undefined);
    setError("");
    try {
      showSession(await operatorSession("session"));
    } catch (error) {
      setError(errorText(error));
    }
  }, [showSession]);

  useEffect(() => {
    void refreshSession();
    const onBack = () => recheckPath((n) => n + 1);
    const onPageShow = (event: PageTransitionEvent) => {
      if (event.persisted) void refreshSession();
    };
    sessionChanges.addEventListener("message", refreshSession);
    window.addEventListener("popstate", onBack);
    window.addEventListener("pageshow", onPageShow);
    window.addEventListener("lab-connect:session-expired", refreshSession);
    return () => {
      sessionChanges.removeEventListener("message", refreshSession);
      window.removeEventListener("popstate", onBack);
      window.removeEventListener("pageshow", onPageShow);
      window.removeEventListener("lab-connect:session-expired", refreshSession);
    };
  }, [refreshSession]);

  async function logout() {
    setLoggingOut(true);
    try {
      const next = await operatorSession("logout");
      window.history.replaceState(null, "", loginPath);
      showSession(next);
    } catch (error) {
      setError(errorText(error));
    } finally {
      setLoggingOut(false);
    }
  }

  if (!session)
    return (
      <main className="app-signin">
        {error ? (
          <Card className="app-login-card">
            <CardContent className="space-y-3">
              <Alert variant="destructive">
                <AlertDescription>{error}</AlertDescription>
              </Alert>
              <Button onClick={() => void refreshSession()}>
                Retry connection
              </Button>
            </CardContent>
          </Card>
        ) : (
          <p role="status">Opening Lab Connect…</p>
        )}
      </main>
    );
  if (!session.authenticated) return <SignIn onSignIn={showSession} />;
  const facility = session.facility_id;
  const current = window.location.pathname.replace(/\/$/, "");
  const known =
    facility && [facilityPath(facility), "", loginPath].includes(current);
  return (
    <>
      <header className="app-topbar">
        <div className="app-topbar-inner">
          <Brand />
          <div className="app-site" aria-label="Organization and facility">
            <Building2 aria-hidden="true" size={17} />
            <span>{session.tenant}</span>
            <span aria-hidden="true">/</span>
            <strong>{session.facility_name}</strong>
          </div>
          <div className="app-user">
            <span>{session.username}</span>
            <Button
              variant="outline"
              size="sm"
              onClick={() => void logout()}
              disabled={loggingOut}
            >
              <LogOut aria-hidden="true" size={15} /> Sign out
            </Button>
          </div>
        </div>
      </header>
      <main className="app-workspace">
        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}
        {known && session.permissions.read ? (
          <LabConsole
            key={facility}
            facility={facility}
            operatorId={session.operator_id ?? undefined}
            careWebOrigin={clinicalOrigin(session.care_web_url)}
            title={(session.facility_name || "Laboratory") + " | Lab Connect"}
          />
        ) : (
          <Card className="app-access">
            <CardHeader>
              <CardTitle>
                <h1>Facility unavailable</h1>
              </CardTitle>
              <CardDescription>
                Your operator account does not have access to this facility.
              </CardDescription>
            </CardHeader>
            {facility && session.permissions.read && (
              <CardContent>
                <a className="app-return" href={facilityPath(facility)}>
                  Open your facility
                </a>
              </CardContent>
            )}
          </Card>
        )}
      </main>
    </>
  );
}

createRoot(document.getElementById("lab-application")!).render(<App />);
