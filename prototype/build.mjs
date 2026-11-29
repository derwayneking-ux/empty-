// Bundles src/ + three.js into web/game.js (no CDN needed) and writes web/play.html,
// a full HTML document for local testing (the published page gets its wrapper from the host).
import { build } from 'esbuild';
import { readFileSync, writeFileSync } from 'fs';
await build({ entryPoints: ['src/main.js'], bundle: true, format: 'iife', minify: process.argv.includes('--min'), target: 'es2020', outfile: 'web/game.js', logLevel: 'warning' });
const page = readFileSync('web/index.html', 'utf8').replace(/<link[^>]*fonts[^>]*>\n?/g, '');
const head = '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"></head><body>\n';
writeFileSync('web/play.html', head + page + '\n</body></html>');
console.log('built');
