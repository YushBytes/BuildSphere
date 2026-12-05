"use client";

import { useQuery } from "@tanstack/react-query";

import { Badge, Notice } from "@/components/ui/primitives";
import { delivery } from "@/lib/api/endpoints";
import type { DeliveryCapabilities } from "@/lib/api/types";

export function useDeliveryCapabilities(projectId: string) {
  return useQuery({ queryKey: ["delivery-capabilities", projectId], queryFn: ({ signal }) => delivery.capabilities(projectId, signal), staleTime: 300_000 });
}

/** What the backend says is actually available. Fake providers are labelled; nothing is presented as a live integration. */
export function CapabilityNotice({ caps }: { caps: DeliveryCapabilities | undefined }) {
  if (!caps) return null;
  const fakeDeploy = caps.deployment_providers.fake?.available;
  return (
    <Notice tone={caps.live_deployment_providers.length ? "info" : "warning"} title={caps.live_deployment_providers.length ? "Live deployment providers available" : "No live deployment provider is integrated"}>
      <div className="space-y-1">
        <p>
          {caps.live_deployment_providers.length
            ? `Live providers: ${caps.live_deployment_providers.join(", ")}.`
            : fakeDeploy
              ? "Deployments use the deterministic FAKE provider for development and testing. They are not real deployments and never reach a real environment."
              : "Deployments are unavailable in this environment."}
        </p>
        <p className="text-xs">
          Secret provider: <span className="font-mono">{caps.secret_provider}</span>
          {caps.secret_provider === "disabled" ? " (fails closed: anything needing a secret is refused)" : caps.secret_provider === "dev_env" ? " (development only)" : ""} · Builds: {caps.build.ecosystems.join(", ")} {caps.build.artifact}
          {caps.build.wheels ? "" : " (no wheels)"} · Force push: {caps.force_push ? "allowed" : "never"}
        </p>
        <p className="text-xs">
          GitHub: {String(caps.repository_providers.github?.writes ?? "unavailable")}; private repositories {String(caps.repository_providers.github?.private_repositories ?? "unavailable")}.
        </p>
      </div>
    </Notice>
  );
}

export function ProviderBadge({ provider }: { provider: string | undefined | null }) {
  if (!provider) return <span className="text-subtle">—</span>;
  return provider === "fake" ? <Badge tone="incomplete" title="Deterministic test provider">fake · not live</Badge> : <Badge>{provider}</Badge>;
}
