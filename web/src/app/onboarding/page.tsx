"use client";

import { Hexagon } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, Suspense, useState } from "react";

import { useSession } from "@/components/providers";
import { DevIdentityBanner } from "@/components/shell/app-shell";
import { Field, Input } from "@/components/ui/form";
import { Button, Notice, Panel } from "@/components/ui/primitives";
import { LoadingBlock } from "@/components/ui/states";
import { ApiError } from "@/lib/api/client";
import { platform } from "@/lib/api/endpoints";

/**
 * First-run and identity selection. There is no login: no authentication provider has been selected (ADR-012).
 * In development mode a person creates or chooses a BuildSphere user; the id is kept in an httpOnly cookie by the
 * server. In `none` mode (the default for production builds) the app explains that it cannot be used yet.
 */
export default function OnboardingPage() {
  return (
    <Suspense fallback={<LoadingBlock rows={3} label="Loading" />}>
      <Onboarding />
    </Suspense>
  );
}

function Onboarding() {
  const reason = useSearchParams().get("reason");
  const identityRejected = reason === "identity";
  const loginProblem = reason === "login_failed" ? "Sign-in did not complete. Try again." :
    reason === "not_permitted" ? "Your account is not permitted to use BuildSphere yet. Ask an administrator to link it." :
    reason === "login_unavailable" ? "Sign-in is temporarily unavailable." : null;
  const { session, loading, selectUser, clearUser } = useSession();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [existing, setExisting] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      router.replace("/");
    } catch (e) {
      setError(e instanceof ApiError ? `${e.detail} (${e.code})` : "The request failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-h-screen">
      <DevIdentityBanner />
      <div className="bs-entry">
      <aside className="bs-entry-story">
        <div className="flex items-center gap-3 text-lg font-semibold tracking-tight"><Hexagon className="size-7 text-accent" aria-hidden/>BuildSphere</div>
        <div data-enter><h2>Know your code.<br/>Decide what comes next.</h2><p>Bring your repository, explore its architecture and move from an idea to reviewed engineering work.</p></div>
        <p>Source, decisions and verification in one workspace.</p>
      </aside>
      <main id="main" className="bs-entry-main">
        <div className="mb-6 flex items-center gap-2">
          <Hexagon className="size-6 text-accent" aria-hidden />
          <h1 className="text-2xl font-medium tracking-tight">Open your workspace</h1>
        </div>
        <p className="mb-6 text-[13px] text-muted">
          An engineering platform that turns ideas and repositories into verified, approved and delivered software, with every
          decision recorded.
        </p>
        {identityRejected && (
          <Notice tone="warning" title="Your identity was not accepted" className="mb-4">
            The BuildSphere API rejected the current identity (for example, the user does not exist on this server). Choose or create an
            identity again. Nothing was changed.
          </Notice>
        )}
        {loginProblem && (
          <Notice tone="warning" title="Not signed in" className="mb-4">{loginProblem}</Notice>
        )}
        {loading || !session ? (
          <LoadingBlock rows={3} label="Checking configuration" />
        ) : !session.apiConfigured ? (
          <Notice tone="danger" title="The web server is not connected to a BuildSphere API">
            Set BUILDSPHERE_API_URL and BUILDSPHERE_API_KEY on the web server (see web/.env.example). The key stays on the server.
          </Notice>
        ) : session.mode === "oidc" ? (
          <Panel title="Sign in">
            <p className="mb-3 text-[13px] text-muted">
              Sign in with your organization&apos;s identity provider. BuildSphere never sees your password; your session is kept in a
              secure, httpOnly cookie on this server.
            </p>
            {session.reason && session.reason !== "Not signed in." && <p className="mb-3 text-xs text-muted">{session.reason}</p>}
            <a href="/api/auth/login?return_to=/" className="inline-flex min-h-[44px] items-center rounded-lg border border-transparent bg-accent px-4 py-2 text-[13px] font-medium text-accent-contrast hover:bg-accent-strong">
              Sign in
            </a>
          </Panel>
        ) : session.mode === "none" ? (
          <Notice tone="warning" title="Sign-in is not available">
            {session.reason} BuildSphere has no production authentication provider yet; a production build cannot be used until one is
            configured.
          </Notice>
        ) : (
          <div className="space-y-4">
            <Notice tone="warning" title="Development identity">
              This choice only tells the API which user you are acting as. It is not authentication: it is unverified and intended for
              local development.
            </Notice>
            {identityRejected && <div className="rounded-xl border border-border bg-surface p-4"><p className="mb-3 text-sm text-muted">An identity from an earlier local session may belong to a different database. Reset it to use this server&apos;s configured local identity, if available.</p><Button disabled={busy} onClick={()=>void run(async()=>{await clearUser();await platform.me();})}>Reset local identity and continue</Button></div>}
            <Panel title="Create a user">
              <form
                className="space-y-3"
                onSubmit={(e: FormEvent) => {
                  e.preventDefault();
                  void run(async () => {
                    const user = await platform.createUser({ email: email.trim(), name: name.trim() });
                    await selectUser(user.id);
                  });
                }}
              >
                <Field label="Name" required>
                  {(p) => <Input {...p} value={name} onChange={(e) => setName(e.target.value)} required maxLength={200} autoComplete="name" />}
                </Field>
                <Field label="Email" required>
                  {(p) => <Input {...p} type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" />}
                </Field>
                <Button type="submit" variant="primary" disabled={busy || !email || !name}>Create and continue</Button>
              </form>
            </Panel>
            <Panel title="Use an existing user id">
              <form
                className="space-y-3"
                onSubmit={(e: FormEvent) => {
                  e.preventDefault();
                  void run(async () => {
                    await selectUser(existing.trim());
                    await platform.me();
                  });
                }}
              >
                <Field label="User id" hint="A BuildSphere user UUID.">
                  {(p) => <Input {...p} value={existing} onChange={(e) => setExisting(e.target.value)} className="font-mono" />}
                </Field>
                <Button type="submit" disabled={busy || !existing}>Continue</Button>
              </form>
            </Panel>
            {error && <Notice tone="danger" title="That did not work">{error}</Notice>}
          </div>
        )}
      </main>
      </div>
    </div>
  );
}
