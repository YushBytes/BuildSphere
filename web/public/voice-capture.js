/* global AudioWorkletProcessor, registerProcessor */
// First-party PCM capture only. No network, storage, recognition or synthetic input.
class BuildSphereCapture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.block = new Float32Array(2048);
    this.count = 0;
    this.done = false;
    this.port.onmessage = event => {
      if (event.data === "flush") {
        if (this.count) {
          const tail = this.block.slice(0, this.count);
          this.port.postMessage({ samples: tail }, [tail.buffer]);
        }
        this.count = 0;
        this.done = true;
        this.port.postMessage({ flushed: true });
      }
    };
  }
  process(inputs) {
    if (this.done) return false;
    const input = inputs[0]?.[0];
    if (input) for (const sample of input) {
      this.block[this.count++] = sample;
      if (this.count === this.block.length) {
        const ready = this.block;
        this.port.postMessage({ samples: ready }, [ready.buffer]);
        this.block = new Float32Array(2048);
        this.count = 0;
      }
    }
    return true;
  }
}
registerProcessor("buildsphere-capture", BuildSphereCapture);
