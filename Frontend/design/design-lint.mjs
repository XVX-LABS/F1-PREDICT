#!/usr/bin/env node
// Fails if UI code uses gradients, shadows, blur, soft corners, transparency or raw hex.
// Usage (from Frontend/):  node design/design-lint.mjs   |   add --files to list every hit
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, extname } from 'node:path';

const ROOT = 'src';
const rules = [
  ['gradient',     /bg-gradient-|\b(from|via|to)-[a-z]+(-\d+)?\b(?=[\s"'`])|linear-gradient|radial-gradient|conic-gradient/g],
  ['shadow/glow',  /\b(drop-)?shadow(-[a-z0-9\[\]#,./_-]+)?\b|box-shadow|text-shadow|\bglow\b/gi],
  ['blur',         /backdrop-blur[a-z-]*|\bblur-[a-z0-9]+/g],
  ['soft corners', /\brounded-(md|lg|xl|2xl|3xl|full)\b/g],
  ['transparency', /\b(bg|text|border|ring|fill|stroke|divide|outline)-[a-zA-Z]+(-\d+)?\/\d+\b|\bopacity-\d+\b|rgba?\(|hsla?\(|#[0-9a-fA-F]{8}\b/g],
  ['raw hex',      /#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b(?![0-9a-fA-F])/g],
];

const files = [];
(function walk(d) {
  for (const n of readdirSync(d)) {
    const p = join(d, n);
    if (statSync(p).isDirectory()) walk(p);
    else if (['.ts', '.tsx', '.css'].includes(extname(p))) files.push(p);
  }
})(ROOT);

const totals = Object.fromEntries(rules.map(([n]) => [n, 0]));
const perFile = new Map();
for (const f of files) {
  const src = readFileSync(f, 'utf8');
  for (const [name, re] of rules) {
    const hits = src.match(re)?.length ?? 0;
    if (!hits) continue;
    totals[name] += hits;
    perFile.set(f, (perFile.get(f) ?? 0) + hits);
  }
}

const sum = Object.values(totals).reduce((a, b) => a + b, 0);
console.log('design lint');
for (const [n, c] of Object.entries(totals)) console.log(`  ${n.padEnd(14)} ${c}`);
console.log(`  ${'total'.padEnd(14)} ${sum}`);
const worst = [...perFile].sort((a, b) => b[1] - a[1]);
if (process.argv.includes('--files')) worst.forEach(([f, c]) => console.log(`  ${String(c).padStart(5)}  ${f}`));
else if (worst.length) { console.log('\nworst files (use --files for all):'); worst.slice(0, 8).forEach(([f, c]) => console.log(`  ${String(c).padStart(5)}  ${f}`)); }
process.exit(sum ? 1 : 0);
