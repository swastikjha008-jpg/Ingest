"use client";

import { IngestClient } from "@ingest/api-client";
import { createClient, type Session, type SupabaseClient } from "@supabase/supabase-js";
import { createContext, useContext, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { PageHeading } from "@/components/workspace/shared";
import type { WorkspaceConfig } from "@/lib/workspace-config";

type ConnectedSession = { client: IngestClient; session: Session; signOut: () => Promise<void> };
const SessionContext = createContext<ConnectedSession | null>(null);

export function useConnectedSession() {
  const session = useContext(SessionContext);
  if (!session) throw new Error("The connected workspace requires a session.");
  return session;
}

type Mode = "signin" | "signup" | "reset" | "recovery";

function AuthForm({ auth, recovery, finishRecovery }: { auth: SupabaseClient; recovery: boolean; finishRecovery: () => void }) {
  const [mode, setMode] = useState<Mode>("signin");
  const selected = recovery ? "recovery" : mode;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setMessage("");
    setError("");
    const fields = new FormData(event.currentTarget);
    const email = String(fields.get("email") ?? "").trim();
    const password = String(fields.get("password") ?? "");
    const redirectTo = new URL("/workspace", window.location.origin).href;
    try {
      if (selected === "reset") {
        const outcome = await auth.auth.resetPasswordForEmail(email, { redirectTo });
        if (outcome.error) throw outcome.error;
        setMessage("If an account uses that address, a reset link is on its way.");
      } else if (selected === "recovery") {
        const outcome = await auth.auth.updateUser({ password });
        if (outcome.error) throw outcome.error;
        finishRecovery();
      } else if (selected === "signup") {
        const outcome = await auth.auth.signUp({ email, password, options: { emailRedirectTo: redirectTo } });
        if (outcome.error) throw outcome.error;
        if (!outcome.data.session) setMessage("Check your inbox for a confirmation link.");
      } else {
        const outcome = await auth.auth.signInWithPassword({ email, password });
        if (outcome.error) throw outcome.error;
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The sign-in service could not be reached.");
    } finally {
      setBusy(false);
    }
  }

  const titles = { signin: "Sign in to Ingest", signup: "Create an account", reset: "Reset your password", recovery: "Choose a new password" };
  return <><PageHeading title={titles[selected]} description="Access your private documents, conversion runs, and collections." />
    <section className="panel max-w-lg">
      <form className="settings-form" key={selected} onSubmit={submit}>
        {selected !== "recovery" && <label className="field">Email<input type="email" name="email" autoComplete="email" required /></label>}
        {selected !== "reset" && <label className="field">{selected === "recovery" ? "New password" : "Password"}
          <input type="password" name="password" autoComplete={selected === "signin" ? "current-password" : "new-password"} minLength={selected === "signin" ? undefined : 8} required /></label>}
        <Button type="submit" variant="primary" disabled={busy}>{busy ? "Please wait…" : { signin: "Sign in", signup: "Create account", reset: "Send reset link", recovery: "Save password" }[selected]}</Button>
      </form>
      {selected !== "recovery" && <div className="actions mt-4">
        {(["signin", "signup", "reset"] as const).filter((item) => item !== selected).map((item) => <Button variant="ghost" key={item}
          onClick={() => { setMode(item); setError(""); setMessage(""); }}>{{ signin: "Sign in", signup: "Create account", reset: "Forgot password?" }[item]}</Button>)}
      </div>}
      {error && <p className="validation" role="alert">{error}</p>}
      {message && <p className="mt-3" role="status">{message}</p>}
    </section>
  </>;
}

function ConnectedSessionProvider({ config, children }: { config: { authUrl: string; authKey: string }; children: ReactNode }) {
  const [auth] = useState(() => createClient(config.authUrl, config.authKey));
  const [session, setSession] = useState<Session | null>();
  const [recovery, setRecovery] = useState(false);
  const [client] = useState(() => new IngestClient({
    baseUrl: "",
    getAccessToken: async () => (await auth.auth.getSession()).data.session?.access_token ?? null,
    onUnauthorized: () => { void auth.auth.signOut({ scope: "local" }); },
  }));

  useEffect(() => {
    const { data } = auth.auth.onAuthStateChange((event, updated) => {
      if (event === "PASSWORD_RECOVERY") setRecovery(true);
      setSession(updated);
    });
    return () => data.subscription.unsubscribe();
  }, [auth]);

  if (session === undefined) return <p role="status" className="panel">Opening your workspace…</p>;
  if (!session || recovery) return <AuthForm auth={auth} recovery={recovery} finishRecovery={() => setRecovery(false)} />;
  return <SessionContext.Provider value={{ client, session, signOut: async () => {
    const result = await auth.auth.signOut({ scope: "local" });
    if (result.error) throw result.error;
  } }}>{children}</SessionContext.Provider>;
}

export function ConnectedGate({ config, children }: { config: Exclude<WorkspaceConfig, null>; children: ReactNode }) {
  if ("error" in config) return <><PageHeading title="Workspace configuration" description={config.error} /><p className="validation" role="alert">The workspace needs configuration before users can sign in.</p></>;
  return <ConnectedSessionProvider config={config}>{children}</ConnectedSessionProvider>;
}
