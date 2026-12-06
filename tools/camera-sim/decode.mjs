// Reads raw RGBA camera frames from stdin and runs the real decoder on them.
// usage: python3 camsim.py --prefix out/demo | node decode.mjs out/demo [width] [height]
import { readFileSync } from 'node:fs';
import LumenCodec from '../../test/load-codec.mjs';

const [prefix, W = 1280, H = 720] = [process.argv[2], Number(process.argv[3] || 1280), Number(process.argv[4] || 720)];
const meta = JSON.parse(readFileSync(`${prefix}.json`, 'utf8'));
const truth = readFileSync(`${prefix}.data`);
const dec = LumenCodec().createDecoder();
const FRAME = W * H * 4;
let pending = Buffer.alloc(0), k = 0, locked = 0, pk = 0, pt = 0, doneAt = -1, ok = null;

process.stdin.on('data', (chunk) => {
  pending = Buffer.concat([pending, chunk]);
  while (pending.length >= FRAME) {
    const r = dec.process(new Uint8ClampedArray(pending.buffer, pending.byteOffset, FRAME), W, H);
    pending = Buffer.from(pending.subarray(FRAME));
    k++;
    if (r.locked) locked++;
    if (r.pt) { pk += r.pk; pt += r.pt; }
    if (r.done && doneAt < 0) { doneAt = k; ok = Buffer.from(r.data).equals(truth); }
  }
});
process.stdin.on('end', () => {
  const secs = doneAt / 30;
  console.log([
    `${meta.profile}: ${k} camera frames`,
    `locked ${Math.round((locked / k) * 100)}%`,
    `packets ${pt ? Math.round((pk / pt) * 100) : 0}%`,
    doneAt > 0 ? `rebuilt in ${secs.toFixed(1)} s (${(meta.bytes / 1024 / secs).toFixed(1)} KB/s), identical: ${ok}` : 'not rebuilt yet: run more frames',
  ].join(' · '));
});
