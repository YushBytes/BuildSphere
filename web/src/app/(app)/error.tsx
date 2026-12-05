"use client";

import { useEffect } from "react";

import { Button, Panel } from "@/components/ui/primitives";

/** Route error boundary: an unexpected rendering error never blanks the whole application. */
export default function AppError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);
  return (
    <Panel title="This page failed to render">
      <p className="text-[13px] text-muted">Something unexpected happened while showing this page. Your data on the server is unaffected.</p>
      {error.digest && <p className="mt-1 font-mono text-xs text-subtle">Reference: {error.digest}</p>}
      <Button className="mt-3" onClick={reset}>Try again</Button>
    </Panel>
  );
}
