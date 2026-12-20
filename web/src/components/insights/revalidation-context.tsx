"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect } from "react";
import { request } from "@/lib/api/client";

export type NativeContext = {
  finding_id: string;
  review_id: string;
  version_id: string;
  tool: string;
  goal: string;
  replay_plan?: unknown;
  target: {
    kind: string;
    allowed_paths?: string[];
    allowed_methods?: string[];
    credentials?: Record<string, string>;
    viewport?: string;
  };
  qualification: string;
};

function Context({
  projectId,
  tool,
  activeVersion,
  onUse,
  onSession,
}: {
  projectId: string;
  tool: string;
  activeVersion?: string;
  onUse: (context: NativeContext) => void;
  onSession: (id: string) => void;
}) {
  const params = useSearchParams();
  const finding = params.get("insight");
  const review = params.get("review");
  const version = params.get("version");
  const session = params.get("session");
  useEffect(() => {
    if (session) onSession(session);
  }, [session, onSession]);
  const context = useQuery({
    queryKey: ["insight-native-context", projectId, review, finding, version],
    enabled: !!finding && !!review,
    retry: false,
    queryFn: ({ signal }) =>
      request<NativeContext>(
        `/v1/projects/${projectId}/insights/reviews/${review}/findings/${finding}/native-context${version ? `?${new URLSearchParams({ version })}` : ""}`,
        { signal, retries: 0 },
      ),
  });
  if (!finding || !review) return null;
  if (context.error)
    return (
      <p role="alert">
        The Insights context is unavailable. No test was started.
      </p>
    );
  if (!context.data)
    return <p role="status">Loading the pinned Insights context…</p>;
  const data = context.data;
  const compatible =
    activeVersion === data.version_id && [tool, "choose"].includes(data.tool);
  return (
    <aside
      aria-label="Insights revalidation context"
      style={{
        borderLeft: "2px solid var(--accent)",
        padding: 16,
        marginBlock: 20,
      }}
    >
      <strong>Revalidate a finding from Insights</strong>
      <p>{data.goal}</p>
      <p>
        Version {data.version_id.slice(0, 8)}. {data.qualification}
      </p>
      <button disabled={!compatible} onClick={() => onUse(data)}>
        Use Insights revalidation context
      </button>
      {!compatible && (
        <p>
          Start a private preview of this exact source version before using the
          context.
        </p>
      )}
      <p>
        <Link
          href={`/projects/${projectId}/insights?review=${review}&finding=${finding}`}
        >
          Return to the supporting evidence
        </Link>
      </p>
    </aside>
  );
}

export function RevalidationContext(props: Parameters<typeof Context>[0]) {
  return (
    <Suspense fallback={null}>
      <Context {...props} />
    </Suspense>
  );
}
