'use strict';

// Sends the microphone as 40 ms blocks of 16-bit PCM.
registerProcessor('lya-mic', class extends AudioWorkletProcessor {
  constructor() {
    super();
    this.block = new Int16Array(640);
    this.used = 0;
  }

  process([input]) {
    for (const sample of input[0] ?? []) {
      this.block[this.used++] = Math.max(-1, Math.min(1, sample)) * 32767;
      if (this.used === this.block.length) {
        this.port.postMessage(this.block.buffer, [this.block.buffer]);
        this.block = new Int16Array(640);
        this.used = 0;
      }
    }
    return true;
  }
});
