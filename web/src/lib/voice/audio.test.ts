import { describe, expect, it } from "vitest";
import { AudioSignalStore, pcmWav } from "./audio";

describe("bounded microphone encoding", () => {
  it("rejects unsupported rates and out-of-budget capture instead of silently trimming", () => {
    expect(() => pcmWav(new Float32Array(3999))).toThrow();
    expect(() => pcmWav(new Float32Array(320001))).toThrow();
    expect(() => pcmWav(new Float32Array(16000), 48000)).toThrow();
    expect(pcmWav(new Float32Array(16000)).size).toBe(32044);
    expect(pcmWav(new Float32Array(16000)).type).toBe("audio/wav");
  });
  it("unsubscribes audio observers and preserves real signal values", () => {
    const store = new AudioSignalStore(); let updates = 0;
    const unsubscribe = store.subscribe(() => { updates++; });
    store.emit({rms:.25,time:3.5});
    expect(store.getSnapshot()).toEqual({rms:.25,time:3.5});
    unsubscribe(); store.emit({rms:0,time:0});
    expect(updates).toBe(1);
  });
});
