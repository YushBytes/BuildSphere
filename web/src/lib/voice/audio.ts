/** Browser audio resources have one owner and are released on every exit path. */
export interface AudioSignal { rms: number; time: number }
const silent: AudioSignal = { rms: 0, time: 0 };

export class AudioSignalStore {
  private value = silent;
  private listeners = new Set<() => void>();
  getSnapshot = () => this.value;
  subscribe = (listener: () => void) => { this.listeners.add(listener); return () => { this.listeners.delete(listener); }; };
  emit = (value: AudioSignal) => { this.value = value; this.listeners.forEach(listener => listener()); };
}

export function pcmWav(samples: Float32Array, rate = 16000): Blob {
  if (rate !== 16000 || samples.length < 4000 || samples.length > 320000) {
    throw new Error("Record between a quarter of a second and twenty seconds.");
  }
  const buffer = new ArrayBuffer(44 + samples.length * 2), view = new DataView(buffer);
  const text = (offset: number, value: string) => [...value].forEach((c, i) => view.setUint8(offset+i, c.charCodeAt(0)));
  text(0, "RIFF"); view.setUint32(4, buffer.byteLength-8, true); text(8, "WAVE"); text(12, "fmt ");
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, rate, true); view.setUint32(28, rate*2, true); view.setUint16(32, 2, true);
  view.setUint16(34, 16, true); text(36, "data"); view.setUint32(40, samples.length*2, true);
  samples.forEach((sample, i) => {
    const value = Number.isFinite(sample) ? Math.max(-1, Math.min(1, sample)) : 0;
    view.setInt16(44+i*2, Math.round(value*(value < 0 ? 32768 : 32767)), true);
  });
  return new Blob([buffer], { type: "audio/wav" });
}

function sampleSignal(analyser: AnalyserNode, context: AudioContext, emit: (signal: AudioSignal) => void) {
  const data = new Float32Array(analyser.fftSize);
  let frame = 0, previous = 0;
  const tick = (now: number) => {
    if (now - previous >= 66) {
      previous = now;
      analyser.getFloatTimeDomainData(data);
      let sum = 0;
      for (const value of data) sum += value * value;
      emit({ rms: Math.min(1, Math.sqrt(sum/data.length)), time: context.currentTime });
    }
    frame = requestAnimationFrame(tick);
  };
  frame = requestAnimationFrame(tick);
  return () => { cancelAnimationFrame(frame); emit(silent); };
}

export class MicrophoneTurn {
  private stream?: MediaStream;
  private context?: AudioContext;
  private node?: AudioWorkletNode;
  private source?: MediaStreamAudioSourceNode;
  private gain?: GainNode;
  private analyser?: AnalyserNode;
  private chunks: Float32Array[] = [];
  private count = 0;
  private timer?: ReturnType<typeof setTimeout>;
  private stopSignal?: () => void;
  private flushed?: () => void;
  private disposed = false;
  private finishing = false;

  async start(emit: (signal: AudioSignal) => void, onLimit: () => void) {
    if (!navigator.mediaDevices?.getUserMedia || !globalThis.AudioContext || !globalThis.AudioWorkletNode) {
      throw new Error("Microphone capture is unsupported here. Type your question instead.");
    }
    const stream = await navigator.mediaDevices.getUserMedia({ audio: {
      channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true,
    }, video: false });
    if (this.disposed) { stream.getTracks().forEach(track => track.stop()); throw new DOMException("Capture closed", "AbortError"); }
    this.stream = stream;
    try {
      const context = new AudioContext(); this.context = context;
      await context.resume();
      await context.audioWorklet.addModule("/voice-capture.js");
      if (this.disposed) throw new DOMException("Capture closed", "AbortError");
      const node = new AudioWorkletNode(context, "buildsphere-capture"); this.node = node;
      const source = context.createMediaStreamSource(stream); this.source = source;
      const analyser = context.createAnalyser(); analyser.fftSize = 512; this.analyser = analyser;
      const gain = context.createGain(); gain.gain.value = 0; this.gain = gain;
      source.connect(analyser).connect(node).connect(gain).connect(context.destination);
      let limited = false;
      const limit = () => { if (!limited && !this.finishing && !this.disposed) { limited = true; onLimit(); } };
      node.port.onmessage = event => {
        if (this.disposed) return;
        if (event.data.flushed) { this.flushed?.(); return; }
        if (!(event.data.samples instanceof Float32Array)) return;
        const remaining = Math.max(0, Math.floor(context.sampleRate*20)-this.count);
        const chunk = event.data.samples.slice(0, remaining);
        if (chunk.length) { this.chunks.push(chunk); this.count += chunk.length; }
        if (remaining <= chunk.length) queueMicrotask(limit);
      };
      this.timer = setTimeout(limit, 20000);
      this.stopSignal = sampleSignal(analyser, context, emit);
    } catch (error) { this.dispose(); throw error; }
  }

  async finish(): Promise<Blob> {
    if (this.disposed || this.finishing || !this.context || !this.node) throw new Error("There is no active recording.");
    this.finishing = true;
    this.stream?.getTracks().forEach(track => track.stop());
    clearTimeout(this.timer); this.stopSignal?.();
    try {
      await new Promise<void>(resolve => {
        const timer = setTimeout(resolve, 300);
        this.flushed = () => { clearTimeout(timer); resolve(); };
        this.node!.port.postMessage("flush");
      });
      if (this.count < this.context.sampleRate*0.25) throw new Error("Record a little longer, or type your question.");
      const frames = Math.min(320000, Math.round(this.count * 16000 / this.context.sampleRate));
      const offline = new OfflineAudioContext(1, frames, 16000);
      const input = offline.createBuffer(1, this.count, this.context.sampleRate);
      const data = input.getChannelData(0); let offset = 0;
      for (const chunk of this.chunks) { data.set(chunk, offset); offset += chunk.length; }
      const source = offline.createBufferSource(); source.buffer = input; source.connect(offline.destination); source.start();
      const rendered = await offline.startRendering();
      if (this.disposed) throw new DOMException("Capture closed", "AbortError");
      return pcmWav(rendered.getChannelData(0));
    } finally { this.dispose(); }
  }

  dispose() {
    this.disposed = true; clearTimeout(this.timer); this.stopSignal?.();
    this.stream?.getTracks().forEach(track => track.stop());
    this.source?.disconnect(); this.node?.disconnect(); this.gain?.disconnect(); this.analyser?.disconnect();
    if (this.node) this.node.port.onmessage = null;
    void this.context?.close().catch(() => undefined);
    this.chunks = []; this.count = 0;
  }
}

export class GuidePlayback {
  private audio = new Audio();
  private context?: AudioContext;
  private source?: MediaElementAudioSourceNode;
  private analyser?: AnalyserNode;
  private gain?: GainNode;
  private url?: string;
  private stopSignal?: () => void;
  private settled?: (reason: "ended" | "stopped") => void;
  private muted = false;
  private epoch = 0;
  private disposed = false;

  constructor(private emit: (signal: AudioSignal) => void, private state: (state: "speaking" | "paused") => void) {
    this.audio.preload = "auto";
  }
  async prepare() {
    if (this.disposed) throw new DOMException("Playback closed", "AbortError");
    if (!this.context) {
      this.context = new AudioContext();
      this.source = this.context.createMediaElementSource(this.audio);
      this.gain = this.context.createGain(); this.gain.gain.value = this.muted ? 0 : 1;
      this.analyser = this.context.createAnalyser(); this.analyser.fftSize = 512;
      this.source.connect(this.gain).connect(this.analyser).connect(this.context.destination);
    }
    await this.context.resume();
  }
  setMuted(value: boolean) { this.muted = value; if (this.gain) this.gain.gain.value = value ? 0 : 1; }
  async play(blob: Blob, onPlaying: () => void): Promise<"ended" | "stopped"> {
    this.stop(); const epoch = this.epoch; await this.prepare();
    if (this.disposed || epoch !== this.epoch) return "stopped";
    this.url = URL.createObjectURL(blob); this.audio.src = this.url;
    let began = false;
    return new Promise((resolve, reject) => {
      this.settled = resolve;
      this.audio.onplaying = () => {
        if (epoch !== this.epoch || this.disposed) return;
        this.stopSignal?.(); this.stopSignal = sampleSignal(this.analyser!, this.context!, this.emit);
        this.state("speaking"); if (!began) { began = true; onPlaying(); }
      };
      this.audio.onended = () => { this.stopSignal?.(); void this.context?.suspend().catch(() => undefined); this.settled = undefined; resolve("ended"); };
      this.audio.onerror = () => { this.stopSignal?.(); this.settled = undefined; reject(new Error("The audio could not be played. You can still read the answer.")); };
      this.audio.play().catch(error => { this.settled = undefined; reject(error); });
    });
  }
  pause() { this.audio.pause(); this.stopSignal?.(); this.state("paused"); void this.context?.suspend().catch(() => undefined); }
  async resume() { await this.context?.resume(); await this.audio.play(); }
  stop(): number {
    const start = performance.now(); this.epoch++; this.audio.pause(); this.stopSignal?.();
    this.audio.onplaying = null; this.audio.onended = null; this.audio.onerror = null;
    this.audio.removeAttribute("src"); this.audio.load();
    void this.context?.suspend().catch(() => undefined);
    if (this.url) { URL.revokeObjectURL(this.url); this.url = undefined; }
    this.settled?.("stopped"); this.settled = undefined;
    return performance.now() - start;
  }
  get position() { return this.audio.currentTime; }
  get outputLatency() { return this.context?.baseLatency ?? null; }
  dispose() { this.disposed = true; this.stop(); this.source?.disconnect(); this.gain?.disconnect(); this.analyser?.disconnect(); void this.context?.close().catch(() => undefined); }
}
