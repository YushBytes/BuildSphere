import { afterEach, expect, it, vi } from "vitest";
import { mergeCopilotHistory, subscribeCopilotTurn } from "./copilot-stream";
import type { CopilotTurn } from "./types";

afterEach(() => vi.unstubAllGlobals());

it("preserves newer streamed state while accepting terminal replacements and deletion",() => {
  const turn:CopilotTurn={id:"turn",question:"Question",answer:null,status:"pending",provider:"recording",context:{project:"Project",page:"home"},created_at:"2026-12-09T00:00:00Z"};
  const partial={...turn,answer:"A checked paragraph."};
  expect(mergeCopilotHistory([turn],[partial])[0]?.answer).toBe(partial.answer);
  const completed={...turn,status:"complete" as const,answer:"Sensitive output withheld."};
  expect(mergeCopilotHistory([turn],[completed])[0]?.status).toBe("complete");
  expect(mergeCopilotHistory([completed],[partial])[0]?.answer).toBe(completed.answer);
  expect(mergeCopilotHistory([],[completed])).toEqual([]);
});

it("delivers cumulative snapshots across split frames and ends without duplicating text",async () => {
  let controller!:ReadableStreamDefaultController<Uint8Array>;
  const body=new ReadableStream<Uint8Array>({start:c => {controller=c;}});
  vi.stubGlobal("fetch",vi.fn(async () => new Response(body,{headers:{"content-type":"text/event-stream"}})));
  const update=vi.fn(),end=vi.fn(),error=vi.fn();
  const stop=subscribeCopilotTurn("project","turn",update,end,error);
  const encode=new TextEncoder();
  const first='id: 1\nevent: TURN\ndata: {"id":"turn","status":"pending","answer":"First paragraph."}\n\n';
  controller.enqueue(encode.encode(first.slice(0,30)));
  controller.enqueue(encode.encode(first.slice(30)));
  await vi.waitFor(() => expect(update).toHaveBeenCalledWith({id:"turn",status:"pending",answer:"First paragraph."}));
  controller.enqueue(encode.encode('id: 2\nevent: TURN\ndata: {"id":"turn","status":"complete","answer":"First paragraph. Final paragraph."}\n\nevent: STREAM_END\ndata: {"status":"complete"}\n\n'));
  await vi.waitFor(() => expect(end).toHaveBeenCalledOnce());
  expect(update).toHaveBeenCalledTimes(2);
  expect(error).not.toHaveBeenCalled();
  stop();
});

it("does not expose snapshots belonging to a different turn",async () => {
  vi.stubGlobal("fetch",vi.fn(async () => new Response('event: TURN\ndata: {"id":"other","status":"complete","answer":"Private"}\n\nevent: STREAM_END\ndata: {}\n\n')));
  const update=vi.fn(),end=vi.fn();
  const stop=subscribeCopilotTurn("project","turn",update,end,vi.fn());
  await vi.waitFor(() => expect(end).toHaveBeenCalledOnce());
  expect(update).not.toHaveBeenCalled();
  stop();
});

it("reports authorization failure for polling fallback without retrying the forbidden stream",async () => {
  const fetch=vi.fn(async () => new Response("Forbidden",{status:403}));
  vi.stubGlobal("fetch",fetch);
  const error=vi.fn();
  const stop=subscribeCopilotTurn("project","turn",vi.fn(),vi.fn(),error);
  await vi.waitFor(() => expect(error).toHaveBeenCalledOnce());
  expect(fetch).toHaveBeenCalledOnce();
  stop();
});
