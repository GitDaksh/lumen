// node --test test/
import { test } from 'node:test';
import assert from 'node:assert/strict';
import LumenCodec from './load-codec.mjs';

const C = LumenCodec();
let seed = 1;
const rand = () => ((seed = (Math.imul(seed, 1103515245) + 12345) >>> 0) / 4294967296);
const randBytes = (n) => Uint8Array.from({ length: n }, () => (rand() * 256) | 0);

/** Places a rendered frame on a dark "screen" canvas, optionally rotated 90° and/or mirrored. */
function onScreen(img, { rotate = false, mirror = false } = {}) {
  const S = img.size, W = S + 160, H = S + 120, out = new Uint8ClampedArray(W * H * 4);
  for (let i = 0; i < W * H; i++) out.set([22, 22, 24, 255], i * 4);
  for (let y = 0; y < S; y++) for (let x = 0; x < S; x++) {
    let sx = x, sy = y;
    if (rotate) [sx, sy] = [y, S - 1 - x];
    if (mirror) sx = S - 1 - sx;
    out.set(img.data.subarray((sy * S + sx) * 4, (sy * S + sx) * 4 + 4), ((y + 60) * W + x + 80) * 4);
  }
  return { data: out, w: W, h: H };
}

/** Photographs a frame through a perspective transform (bilinear), like a tilted phone would. */
function tilted(img) {
  const S = img.size, W = 1280, H = 720, out = new Uint8ClampedArray(W * H * 4);
  const src = [[0, 0], [S, 0], [S, S], [0, S]];
  const dst = [[380, 70], [940, 120], [900, 650], [330, 600]];
  const h = C.homography(dst, src); // camera pixel → code pixel
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const [u, v] = C.project(h, x + 0.5, y + 0.5), o = (y * W + x) * 4;
    out[o + 3] = 255;
    if (u < 0 || v < 0 || u >= S - 1 || v >= S - 1) { out[o] = out[o + 1] = out[o + 2] = 18; continue; }
    const x0 = u | 0, y0 = v | 0, fx = u - x0, fy = v - y0;
    for (let c = 0; c < 3; c++) {
      const p = (yy, xx) => img.data[(yy * S + xx) * 4 + c];
      out[o + c] = (p(y0, x0) * (1 - fx) + p(y0, x0 + 1) * fx) * (1 - fy) + (p(y0 + 1, x0) * (1 - fx) + p(y0 + 1, x0 + 1) * fx) * fy;
    }
  }
  return { data: out, w: W, h: H };
}

test('Reed–Solomon corrects up to t byte errors and rejects heavier damage', () => {
  for (const [k, nsym] of [[8, 6], [112, 28], [167, 54], [186, 60]]) {
    for (let trial = 0; trial < 120; trial++) {
      const msg = randBytes(k), cw = C.rsEncode(msg, nsym), t = nsym / 2;
      const fixable = cw.slice(), errs = (rand() * (t + 1)) | 0, hit = new Set();
      while (hit.size < errs) hit.add((rand() * cw.length) | 0);
      for (const i of hit) fixable[i] ^= 1 + ((rand() * 255) | 0);
      assert.equal(C.rsDecode(fixable, nsym), errs);
      assert.deepEqual(fixable, cw);

      const broken = cw.slice(), many = new Set();
      while (many.size < t + 2) many.add((rand() * cw.length) | 0);
      for (const i of many) broken[i] ^= 1 + ((rand() * 255) | 0);
      assert.equal(C.rsDecode(broken, nsym), -1);
    }
  }
});

test('fountain rebuilds a file from any ~K packets, with loss and late joiners', () => {
  for (const { bytes, loss, start } of [
    { bytes: 1, loss: 0, start: 0 },
    { bytes: 40000, loss: 0.3, start: 0 },
    { bytes: 40000, loss: 0.25, start: 120 },
    { bytes: 40000, loss: 0.1, start: 5000 },
  ]) {
    const data = randBytes(bytes), B = 160, session = 4242;
    const enc = C.fountainEncoder(data, B, session), dec = C.fountainDecoder(enc.K, B, session);
    const sym = new Uint32Array(B / 4), symBytes = new Uint8Array(sym.buffer);
    let id = start, used = 0;
    while (!dec.done && id < start + enc.K * 4) {
      if (rand() >= loss) { enc.symbol(id, sym); dec.add(id, symBytes); used++; }
      id++;
    }
    assert.ok(dec.done, 'decoder finished');
    assert.ok(used <= enc.K + 8, `needed ${used} packets for K=${enc.K}`);
    assert.deepEqual(dec.data(bytes), data);
  }
});

for (const p of C.PROFILES) {
  test(`${p.label}: encode → render → decode on a screen`, () => {
    const data = randBytes(9000);
    const enc = C.createEncoder({ data, nIdx: p.nIdx, bpc: p.bpc, par: p.par, session: 7, meta: { name: 'demo.bin', mime: 'application/octet-stream', size: data.length, crc: C.crc32(data), flags: 0 } });
    const dec = C.createDecoder();
    let done = null;
    for (let f = 0; f < 400 && !done; f++) {
      const s = onScreen(C.renderRGBA(enc.spec, enc.next().cells, 7));
      const r = dec.process(s.data, s.w, s.h);
      assert.ok(r.locked, `frame ${f} locked`);
      if (r.done) done = r;
    }
    assert.ok(done, 'file rebuilt');
    assert.deepEqual(done.data, data);
    assert.equal(done.meta.name, 'demo.bin');
    assert.equal(done.meta.crc, C.crc32(data));
  });
}

test('rotated, mirrored and tilted views all decode', () => {
  const data = randBytes(3000), p = C.PROFILES[1];
  const enc = C.createEncoder({ data, nIdx: p.nIdx, bpc: p.bpc, par: p.par, session: 9, meta: { name: 'x', mime: '', size: data.length, crc: C.crc32(data), flags: 0 } });
  const frame = C.renderRGBA(enc.spec, enc.next().cells, 8);
  for (const view of [onScreen(frame, { rotate: true }), onScreen(frame, { mirror: true }), onScreen(frame, { rotate: true, mirror: true }), tilted(frame)]) {
    const r = C.createDecoder().process(view.data, view.w, view.h);
    assert.ok(r.locked, 'header found');
    assert.equal(r.pk, r.pt, 'every packet decoded');
  }
});

test('long file names are trimmed to fit, keeping the extension', () => {
  const sp = C.spec(0, 1, 2);
  const meta = C.parseMeta(C.buildMeta(sp, { name: 'a-really-long-file-name-that-keeps-going-and-going-forever-and-ever-v2-final.pdf', mime: 'application/pdf', size: 1, crc: 0, flags: 0 }));
  assert.ok(meta.name.endsWith('.pdf'));
  assert.equal(meta.mime, 'application/pdf');
});
