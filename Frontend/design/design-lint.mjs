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
  ['transparency', /\b(bg|text|border|ring|fill|stroke|divide|outline)-[a-zA-Z]+(-\d+)?\/\d+\b|\bopacity-\d+\b|\btransparent\b|\bopacity\s*:\s*(?!1(?:\.0+)?\s*(?:;|}))[^;}]+;|rgba?\(|hsla?\(|#[0-9a-fA-F]{8}\b/g],
  ['raw hex',      /#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b(?![0-9a-fA-F])/g],
  ['CSS corners',  /border-radius\s*:\s*(?!\s*(?:0|[12]px)(?:\s+(?:0|[12]px)){0,3}\s*(?:;|}))[^;}]+;|rounded-\[(?:2\.[1-9]|[3-9](?:\.\d+)?|[1-9]\d+(?:\.\d+)?)px\]/g],
  ['motion styles',/(?:^|[;{\s])(?:animation|transition)\s*:\s*(?!none\b)[^;}]+|\b(?:animate|transition)-[a-z][\w-]*/g],
  ['all-caps labels',/className=["'][^"']*\b(?:eyebrow|section-label)[^"']*["'][^>]*>\s*[A-Z][A-Z\s&·-]{2,}<|<h[1-6][^>]*>\s*[A-Z][A-Z\s&·-]{2,}</g],
  ['numeric table cells',/numeric-cell/g],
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
    // Palette definitions belong in tokens.css; components may only reference the variables.
    if (name === 'raw hex' && f.replaceAll('\\', '/').endsWith('/design/tokens.css')) continue;
    const checked = name === 'motion styles'
      ? src.replace(/@media\s*\(prefers-reduced-motion:\s*reduce\)[\s\S]*?\}/g, '')
      : src;
    let hits = checked.match(re)?.length ?? 0;
    if (name === 'numeric table cells') {
      hits = 0;
      const cells = /<(?:td|th)\b([^>]*)>\s*\{([^}]+)\}/g;
      for (const match of src.matchAll(cells)) {
        const [, attrs, expression] = match;
        const numeric = /\b(?:season|round|position|starts|wins|podiums|averageFinish|length|lap|speed|gapToLeader|expected_position|probability|spearman|races|Top3|Spearman|hit_rate|log_loss|brier_score)\b|(?:decimal|percent)\(|\.toFixed\(/i.test(expression);
        if (numeric && !/className=["'][^"']*\bnum\b/.test(attrs)) hits += 1;
      }
    }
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
const tokens = readFileSync('src/design/tokens.css', 'utf8');
const requiredTokens = ['--ink:', '--red:', '--text:', '--muted:', 'prefers-reduced-motion: reduce'];
const missingTokens = requiredTokens.filter((token) => !tokens.includes(token));
if (missingTokens.length) console.log(`  missing requirements: ${missingTokens.join(', ')}`);
process.exit(sum || missingTokens.length ? 1 : 0);
