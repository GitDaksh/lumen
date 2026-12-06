// Encode a file into a stream of transmitter frames, exactly like the app does.
// usage: node tools/camera-sim/encode.mjs <file> <mime> <profile> <outPrefix> [frames]
//   profile: steady | balanced | hyper | overdrive
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { basename, dirname } from 'node:path';
import { gzipSync } from 'node:zlib';
import { createHash } from 'node:crypto';
import LumenCodec from '../../test/load-codec.mjs';

const [file, mime, profileId = 'balanced', out, frames = '600'] = process.argv.slice(2);
if (!file || !out) { console.error('usage: node encode.mjs <file> <mime> <profile> <outPrefix> [frames]'); process.exit(1); }
const C = LumenCodec();
const p = C.PROFILES.find((x) => x.id === profileId);
if (!p) throw new Error(`unknown profile ${profileId}`);

const raw = new Uint8Array(readFileSync(file));
let data = raw, flags = 4;
const zipped = new Uint8Array(gzipSync(raw));
if (zipped.length < raw.length * 0.92) { data = zipped; flags |= 1; }
const sha = new Uint8Array(createHash('sha256').update(raw).digest());
const enc = C.createEncoder({ data, nIdx: p.nIdx, bpc: p.bpc, par: p.par, session: 777, meta: { name: basename(file), mime, size: raw.length, crc: C.crc32(raw), sha, flags } });

const N = enc.spec.N, n = Number(frames), cells = Buffer.alloc(n * N * N);
for (let f = 0; f < n; f++) cells.set(enc.next().cells, f * N * N);
mkdirSync(dirname(out), { recursive: true });
writeFileSync(`${out}.cells`, cells);
writeFileSync(`${out}.data`, Buffer.from(data));
writeFileSync(`${out}.json`, JSON.stringify({ N, frames: n, fps: p.fps, profile: p.label, K: enc.K, B: enc.B, P: enc.spec.P, bytes: data.length }));
console.log(`${p.label}: ${raw.length} B → ${data.length} B on the wire, ${enc.K} packets, ${N}×${N} grid`);
