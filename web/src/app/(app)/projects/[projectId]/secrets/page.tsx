"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";

import { useRole } from "@/components/providers";
import { ConfirmDialog } from "@/components/ui/dialog";
import { DataTable } from "@/components/ui/data";
import { Checkbox, Field, Input, Select } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { Badge, Button, Hash, Notice, Panel, StatusBadge } from "@/components/ui/primitives";
import { EmptyState, QueryState } from "@/components/ui/states";
import { delivery, platform } from "@/lib/api/endpoints";
import type { ProjectSecret } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";

type SecretAction = { kind: "rotate" | "revoke" | "delete"; secret: ProjectSecret };

export default function ProjectSecretsPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const { isAdmin } = useRole();
  const client = useQueryClient();
  const [name, setName] = useState("");
  const [purpose, setPurpose] = useState<ProjectSecret["purpose"]>("provider");
  const [environmentId, setEnvironmentId] = useState("");
  const [value, setValue] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [action, setAction] = useState<SecretAction | null>(null);
  const [nextValue, setNextValue] = useState("");
  const [revokeReason, setRevokeReason] = useState("");
  const [resultMessage, setResultMessage] = useState("");

  const provider = useQuery({ queryKey: ["secret-provider"], queryFn: ({ signal }) => platform.secretProvider(signal) });
  const secrets = useQuery({ queryKey: ["project-secrets", projectId], queryFn: ({ signal }) => platform.projectSecrets(projectId, signal) });
  const environments = useQuery({ queryKey: ["delivery-environments", projectId], queryFn: ({ signal }) => delivery.environments(projectId, signal) });
  const invalidate = async () => {
    await client.invalidateQueries({ queryKey: ["project-secrets", projectId] });
    await client.invalidateQueries({ queryKey: ["delivery-secret-refs", projectId] });
  };

  const create = useMutation({
    mutationFn: () => platform.createSecret(projectId, { name: name.trim().toUpperCase(), purpose, value, environment_id: environmentId || null }),
    onSuccess: async () => {
      setName(""); setValue(""); setEnvironmentId(""); setConfirmed(false);
      setResultMessage("Secret metadata was created. Its value is write-only and will not be shown again.");
      await invalidate();
    },
  });
  const rotate = useMutation({ mutationFn: ({ secret, value: secretValue }: { secret: ProjectSecret; value: string }) => platform.rotateSecret(projectId, secret.id, secretValue), onSuccess: invalidate });
  const revoke = useMutation({ mutationFn: ({ secret, reason }: { secret: ProjectSecret; reason: string }) => platform.revokeSecret(projectId, secret.id, reason), onSuccess: invalidate });
  const remove = useMutation({ mutationFn: (secret: ProjectSecret) => platform.deleteSecret(projectId, secret.id), onSuccess: invalidate });

  const closeAction = () => { setAction(null); setNextValue(""); setRevokeReason(""); };
  const confirmAction = async () => {
    if (!action) return;
    if (action.kind === "rotate") await rotate.mutateAsync({ secret: action.secret, value: nextValue });
    if (action.kind === "revoke") await revoke.mutateAsync({ secret: action.secret, reason: revokeReason.trim() });
    if (action.kind === "delete") await remove.mutateAsync(action.secret);
    setResultMessage(action.kind === "rotate" ? "Secret version rotated." : action.kind === "revoke" ? "Secret revoked. It can no longer be resolved." : "Secret metadata deleted.");
    closeAction();
  };

  return (
    <div className="space-y-6">
      <PageHeader title="Project secrets" description="Manage write-only credentials for this project. Values are sent to the configured secret provider; BuildSphere never returns them to the browser." />
      <QueryState query={provider} compact>{(p) => <Notice tone={p.configured && p.production_grade ? "success" : "warning"} title={`Secret provider: ${p.provider}`}>
        {p.configured ? (p.production_grade ? "A production grade provider is configured. Values are never read back in this interface." : "This provider is not production grade. Do not use real credentials with a development memory store.") : "No provider is configured. Secret create and rotation remain unavailable until the backend secret store is configured."}
      </Notice>}</QueryState>
      {resultMessage && <Notice tone="success" title="Server confirmed the change">{resultMessage}</Notice>}
      <Panel title="Add a secret" description="Names use upper snake case. The value is write-only and is cleared from this form after the server confirms storage.">
        <form className="grid gap-4 md:grid-cols-2" onSubmit={(event) => { event.preventDefault(); create.mutate(); }}>
          <Field label="Secret name" required hint="Example: GITHUB_APP_PRIVATE_KEY">{(p) => <Input {...p} value={name} onChange={(event) => setName(event.target.value.toUpperCase())} maxLength={80} autoComplete="off" required />}</Field>
          <Field label="Purpose" required>{(p) => <Select {...p} value={purpose} onChange={(event) => setPurpose(event.target.value as ProjectSecret["purpose"])}><option value="repository">Repository</option><option value="deployment">Deployment</option><option value="provider">Provider</option><option value="other">Other</option></Select>}</Field>
          <Field label="Environment" hint="Leave blank to scope this secret to all project environments">{(p) => <Select {...p} value={environmentId} onChange={(event) => setEnvironmentId(event.target.value)}><option value="">All environments</option>{(environments.data?.items ?? []).map((environment) => <option key={String(environment.id)} value={String(environment.id)}>{String(environment.name ?? environment.id)}</option>)}</Select>}</Field>
          <Field label="Secret value" required hint="This value is submitted once and never displayed again.">{(p) => <Input {...p} type="password" value={value} onChange={(event) => setValue(event.target.value)} minLength={1} maxLength={65536} autoComplete="new-password" spellCheck={false} required />}</Field>
          <div className="space-y-3 md:col-span-2">
            {!isAdmin && <p className="text-xs text-muted">Creating and rotating secrets requires a workspace owner or admin. The backend remains authoritative.</p>}
            <Checkbox checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} label="I understand the value cannot be retrieved from BuildSphere after this form is submitted." />
            <Button type="submit" variant="primary" disabled={!isAdmin || !provider.data?.configured || !name.trim() || !value || !confirmed || create.isPending}>{create.isPending ? "Saving…" : "Store secret"}</Button>
            {create.error && <p role="alert" className="text-xs text-danger">{create.error.message}</p>}
          </div>
        </form>
      </Panel>
      <Panel title="Stored secret metadata" description="Values never appear in this list or in its query cache.">
        <QueryState query={secrets} isEmpty={(data) => data.items.length === 0} empty={<EmptyState title="No project secrets" description="Create a write-only secret once a provider is configured." />}>
          {(data) => <DataTable caption="Project secret metadata" rows={data.items} rowKey={(secret) => secret.id} columns={[
            { key: "name", header: "Name", cell: (secret) => <span className="font-mono text-xs">{secret.name}</span> },
            { key: "purpose", header: "Purpose", cell: (secret) => <span className="capitalize">{secret.purpose}</span> },
            { key: "state", header: "State", cell: (secret) => <StatusBadge status={secret.state} /> },
            { key: "provider", header: "Provider", cell: (secret) => <Badge tone={secret.provider === "vault" ? "success" : "warning"}>{secret.provider}</Badge>, hideBelow: "sm" },
            { key: "version", header: "Version", cell: (secret) => <span className="tabular">{secret.version}</span>, hideBelow: "sm" },
            { key: "reference", header: "Reference", cell: (secret) => <Hash value={secret.reference} label="secret reference" /> },
            { key: "access", header: "Last used", cell: (secret) => formatDateTime(secret.last_accessed_at), hideBelow: "md" },
            { key: "actions", header: "Actions", cell: (secret) => <div className="flex flex-wrap gap-1">{secret.state === "active" && <><Button size="sm" disabled={!isAdmin} onClick={() => setAction({ kind: "rotate", secret })}>Rotate</Button><Button size="sm" variant="danger" disabled={!isAdmin} onClick={() => setAction({ kind: "revoke", secret })}>Revoke</Button></>}{secret.state === "revoked" && <Button size="sm" variant="danger" disabled={!isAdmin} onClick={() => setAction({ kind: "delete", secret })}>Delete metadata</Button>}</div> },
          ]} />}
        </QueryState>
      </Panel>
      <ConfirmDialog open={Boolean(action)} onClose={closeAction} title={action ? `${action.kind === "delete" ? "Delete" : action.kind === "revoke" ? "Revoke" : "Rotate"} ${action.secret.name}` : "Confirm secret action"} confirmLabel={action?.kind === "delete" ? "Delete metadata" : action?.kind === "revoke" ? "Revoke secret" : "Rotate secret"} tone={action?.kind === "rotate" ? "primary" : "danger"} canConfirm={Boolean(action && (action.kind === "rotate" ? nextValue.length > 0 : action.kind === "revoke" ? revokeReason.trim().length >= 3 : true))} onConfirm={confirmAction}>
        {action?.kind === "rotate" && <><p>The new value is submitted once. The previous version will be disabled by the backend.</p><Field label="Replacement secret value" required>{(p) => <Input {...p} type="password" value={nextValue} onChange={(event) => setNextValue(event.target.value)} autoComplete="new-password" spellCheck={false} />}</Field></>}
        {action?.kind === "revoke" && <><p>Revocation prevents future resolution and cannot be undone. Rotate is disabled after revocation.</p><Field label="Reason" required>{(p) => <Input {...p} value={revokeReason} onChange={(event) => setRevokeReason(event.target.value)} minLength={3} maxLength={200} />}</Field></>}
        {action?.kind === "delete" && <p>Delete this revoked secret&apos;s metadata from the list. The action is recorded by the backend and cannot be undone.</p>}
      </ConfirmDialog>
      {!isAdmin && <p className="text-xs text-muted">You have read-only access to secret metadata. Write actions require an owner or admin role.</p>}
    </div>
  );
}
