import { afterEach, expect, it, vi } from "vitest";
import { ApiError, request } from "./client";
import { guideApi, type GuidePlan, type GuideSegment } from "./guide";

vi.mock("./client", async original => ({ ...await original<typeof import("./client")>(), request:vi.fn() }));
const call = vi.mocked(request);
const plan = {run_id:"run",version_id:"version",analysis_id:"analysis"} as GuidePlan;
const segment = {id:"1"} as GuideSegment;
const busy = () => new ApiError(429,"local_speech_busy","Speech is finishing another turn.");
afterEach(() => { vi.useRealTimers(); call.mockReset(); });

it("recovers native contention with a finite retry budget", async () => {
  vi.useFakeTimers(); call.mockRejectedValue(busy());
  const result = guideApi.audio("p",plan,segment,new AbortController().signal);
  const rejected = expect(result).rejects.toMatchObject({code:"local_speech_busy"});
  await vi.runAllTimersAsync(); await rejected;
  expect(call.mock.calls.length).toBeLessThanOrEqual(7);
  expect(vi.getTimerCount()).toBe(0);
});
it("cancels contention recovery without sending a superseded request", async () => {
  vi.useFakeTimers(); call.mockRejectedValue(busy()); const controller=new AbortController();
  const result = guideApi.audio("p",plan,segment,controller.signal);
  const rejected = expect(result).rejects.toMatchObject({name:"AbortError"});
  await Promise.resolve(); controller.abort(); await vi.runAllTimersAsync(); await rejected;
  expect(call).toHaveBeenCalledTimes(1); expect(vi.getTimerCount()).toBe(0);
});
it.each([new ApiError(403,"forbidden","Denied"),new ApiError(429,"rate_limited","Rate limited"),new ApiError(409,"conflict","Source changed")])("does not retry policy failures: %s", async error => {
  call.mockRejectedValue(error);
  await expect(guideApi.audio("p",plan,segment,new AbortController().signal)).rejects.toBe(error);
  expect(call).toHaveBeenCalledTimes(1);
});
it("returns real audio once the native admission slot is available", async () => {
  vi.useFakeTimers();call.mockRejectedValueOnce(busy()).mockResolvedValueOnce(new Response("wave",{headers:{"content-type":"audio/wav"}}));
  const result=guideApi.audio("p",plan,segment,new AbortController().signal);await vi.runAllTimersAsync();
  expect((await result).blob.size).toBe(4);expect(call).toHaveBeenCalledTimes(2);
});
