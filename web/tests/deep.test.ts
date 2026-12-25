// Checks deep.bin against stars whose places are well known.
// Run: npx tsx tests/deep.test.ts
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const file = readFileSync(new URL("../public/data/deep.bin", import.meta.url));
const buffer = file.buffer.slice(file.byteOffset, file.byteOffset + file.length) as ArrayBuffer;
const n = buffer.byteLength / 14;
const at = new Int16Array(buffer, 0, n * 3), move = new Int16Array(buffer, n * 6, n * 3), mag = new Uint8Array(buffer, n * 12, n);
assert.ok(Number.isInteger(n) && n > 300000, `${n} stars`);

const known: [string, number, number, number, number][] = [
  // name, right ascension and declination in degrees (J2000), magnitude, motion in arc seconds a year (SIMBAD)
  ["Barnard's Star", 269.4521, 4.6934, 9.5, 10.39],
  ["Lacaille 9352", 346.4668, -35.8531, 7.3, 6.9],
  ["Lalande 21185", 165.8341, 35.9699, 7.5, 4.81],
];
for (const [name, ra, dec, m, motion] of known) {
  const a = (ra * Math.PI) / 180, d = (dec * Math.PI) / 180, u = [Math.cos(d) * Math.cos(a), Math.cos(d) * Math.sin(a), Math.sin(d)];
  let best = 0, near = 9;
  for (let i = 0; i < n; i++) {
    const gap = Math.hypot(...u.map((v, k) => v - at[i * 3 + k] / 32767));
    if (gap < near) [near, best] = [gap, i];
  }
  const speed = (Math.hypot(...[0, 1, 2].map((k) => (move[best * 3 + k] / 32767) * 5e-5)) * 180 * 3600) / Math.PI;
  assert.ok((near * 180 * 3600) / Math.PI < 60, `${name}: ${((near * 180 * 3600) / Math.PI).toFixed(0)}″ off`);
  assert.ok(Math.abs(mag[best] / 25 - m) < 0.3, `${name}: magnitude ${mag[best] / 25}`);
  assert.ok(Math.abs(speed / motion - 1) < 0.03, `${name}: moves ${speed.toFixed(2)}″ a year`);
  console.log(`${name}: ${((near * 180 * 3600) / Math.PI).toFixed(0)}″ off, magnitude ${(mag[best] / 25).toFixed(1)}, ${speed.toFixed(2)}″ a year`);
}
console.log(`${n.toLocaleString("en-US")} stars`);
