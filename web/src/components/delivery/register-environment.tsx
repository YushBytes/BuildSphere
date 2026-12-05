"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { useRole } from "@/components/providers";
import { Checkbox, Field, Input, Select } from "@/components/ui/form";
import { Button, Notice, Panel } from "@/components/ui/primitives";
import { ApiError, request } from "@/lib/api/client";
import type { DeliveryCapabilities, DeliveryTarget } from "@/lib/api/types";

/**
 * Registers a deployment target and an environment (owners/admins) through POST /delivery/targets and
 * /delivery/environments. The backend only accepts the deterministic fake target provider today; the form says so and
 * offers nothing else. Production environments always require an admin approval (enforced by the backend).
 */
export function RegisterEnvironment({ projectId, caps }: { projectId: string; caps: DeliveryCapabilities | undefined }) {
  const { isAdmin } = useRole();
  const client = useQueryClient();
  const [target, setTarget] = useState("");
  const [healthUrl, setHealthUrl] = useState("");
  const [hosts, setHosts] = useState("");
  const [env, setEnv] = useState("");
  const [kind, setKind] = useState<"development" | "staging" | "production">("development");
  const [requiresApproval, setRequiresApproval] = useState(true);
  const [deployers, setDeployers] = useState<"admins" | "members">("admins");
  const [rollback, setRollback] = useState<"manual" | "automatic_on_failed_health">("manual");
  const save = useMutation({
    mutationFn: async () => {
      const t = await request<DeliveryTarget>(`v1/projects/${projectId}/delivery/targets`, {
        method: "POST",
        body: {
          name: target.trim(),
          provider: "fake",
          allowed_hosts: hosts.split(/[\s,]+/).map((h) => h.trim()).filter(Boolean),
          ...(healthUrl.trim() ? { health_url: healthUrl.trim() } : {}),
        },
      });
      return request(`v1/projects/${projectId}/delivery/environments`, {
        method: "POST",
        body: { name: env.trim(), kind, target_id: t.id, requires_approval: kind === "production" ? true : requiresApproval, deployers: kind === "production" ? "admins" : deployers, rollback },
      });
    },
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["environments", projectId] });
      await client.invalidateQueries({ queryKey: ["targets", projectId] });
      setTarget("");
      setEnv("");
    },
  });
  if (!isAdmin) return null;
  const fakeAvailable = Boolean(caps?.deployment_providers.fake?.available);
  return (
    <Panel title="Register an environment" description="Owners and admins only. Creates a deployment target and an environment that uses it.">
      {!fakeAvailable ? (
        <Notice tone="warning">No deployment provider is available in this environment (no live provider is integrated and the fake provider is disabled), so targets cannot be registered.</Notice>
      ) : (
        <form className="grid gap-3 md:grid-cols-3" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
          <div className="md:col-span-3"><Notice tone="warning">The only target provider available is the deterministic FAKE provider: deployments to it are tests, not real deployments.</Notice></div>
          <Field label="Target name" required hint="Lowercase letters, digits and dashes.">{(p) => <Input {...p} value={target} onChange={(e) => setTarget(e.target.value)} pattern="[a-z0-9][a-z0-9-]*" required />}</Field>
          <Field label="Health URL (optional)" hint="https only; the host must be listed below.">{(p) => <Input {...p} type="url" value={healthUrl} onChange={(e) => setHealthUrl(e.target.value)} />}</Field>
          <Field label="Allowed health hosts" hint="Comma-separated. Health checks never reach other hosts.">{(p) => <Input {...p} value={hosts} onChange={(e) => setHosts(e.target.value)} />}</Field>
          <Field label="Environment name" required>{(p) => <Input {...p} value={env} onChange={(e) => setEnv(e.target.value)} pattern="[a-z0-9][a-z0-9-]*" required />}</Field>
          <Field label="Kind">{(p) => (
            <Select {...p} value={kind} onChange={(e) => setKind(e.target.value as typeof kind)}>
              <option value="development">Development</option>
              <option value="staging">Staging</option>
              <option value="production">Production</option>
            </Select>
          )}</Field>
          <Field label="Rollback">{(p) => (
            <Select {...p} value={rollback} onChange={(e) => setRollback(e.target.value as typeof rollback)}>
              <option value="manual">Manual</option>
              <option value="automatic_on_failed_health">Automatic on failed health</option>
            </Select>
          )}</Field>
          {kind !== "production" ? (
            <>
              <Checkbox label="Deployments require an approval" checked={requiresApproval} onChange={(e) => setRequiresApproval(e.target.checked)} />
              <Field label="Who may deploy">{(p) => (
                <Select {...p} value={deployers} onChange={(e) => setDeployers(e.target.value as typeof deployers)}>
                  <option value="admins">Owners and admins</option>
                  <option value="members">Any project member</option>
                </Select>
              )}</Field>
            </>
          ) : <p className="text-xs text-muted md:col-span-2">Production always requires an explicit admin approval and only admins deploy.</p>}
          {save.error && <div className="md:col-span-3"><Notice tone="danger" title="Not registered">{(save.error as ApiError).detail}</Notice></div>}
          {save.isSuccess && <p role="status" className="text-xs text-success md:col-span-3">Environment registered.</p>}
          <div className="md:col-span-3"><Button type="submit" variant="primary" disabled={!target.trim() || !env.trim() || save.isPending}>Register</Button></div>
        </form>
      )}
    </Panel>
  );
}
