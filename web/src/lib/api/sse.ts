import { API_BASE } from "./client";

/** A Boom run event as streamed by GET /v1/projects/{id}/runs/{run}/events (ordered, resumable SSE). */
export interface RunEvent {
  seq: number;
  type: string;
  data: Record<string, unknown>;
}

/** Parses a text/event-stream body (used for tests and for one-shot reads). */
export function parseEventStream(text: string): RunEvent[] {
  const events: RunEvent[] = [];
  for (const block of text.split(/\n\n+/)) {
    let id = "";
    let type = "message";
    const data: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith("id:")) id = line.slice(3).trim();
      else if (line.startsWith("event:")) type = line.slice(6).trim();
      else if (line.startsWith("data:")) data.push(line.slice(5).trim());
    }
    if (!id && !data.length) continue;
    let payload: Record<string, unknown> = {};
    try {
      payload = data.length ? (JSON.parse(data.join("\n")) as Record<string, unknown>) : {};
    } catch {
      payload = { raw: data.join("\n") };
    }
    events.push({ seq: Number(id) || 0, type, data: payload });
  }
  return events;
}

/**
 * Follows a run's event stream through the proxy (the backend's real SSE endpoint). The stream is read with fetch so
 * every Boom event name is handled; when a connection ends before STREAM_END it resumes with `?after=<last seq>`.
 * Returns an unsubscribe function. Events are delivered in order and never duplicated.
 */
export function subscribeRunEvents(
  projectId: string,
  runId: string,
  onEvent: (e: RunEvent) => void,
  onEnd?: (status: string | null) => void,
  onError?: (message: string) => void,
): () => void {
  const controller = new AbortController();
  let last = 0;
  let stopped = false;
  const run = async () => {
    for (let reconnects = 0; !stopped && reconnects < 20; reconnects++) {
      try {
        const response = await fetch(`${API_BASE}/v1/projects/${projectId}/runs/${runId}/events?after=${last}`, {
          headers: { Accept: "text/event-stream" },
          signal: controller.signal,
          cache: "no-store",
        });
        if (!response.ok || !response.body) {
          onError?.(`The event stream is unavailable (${response.status}).`);
          return;
        }
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        for (;;) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const cut = buffer.lastIndexOf("\n\n");
          if (cut < 0) continue;
          const complete = buffer.slice(0, cut);
          buffer = buffer.slice(cut + 2);
          for (const event of parseEventStream(complete)) {
            if (event.type === "STREAM_END") {
              stopped = true;
              onEnd?.(typeof event.data.status === "string" ? event.data.status : null);
              return;
            }
            if (event.seq > last) {
              last = event.seq;
              onEvent(event);
            }
          }
        }
      } catch {
        if (controller.signal.aborted) return;
        await new Promise((resolve) => setTimeout(resolve, 1500));
      }
    }
  };
  void run();
  return () => {
    stopped = true;
    controller.abort();
  };
}
