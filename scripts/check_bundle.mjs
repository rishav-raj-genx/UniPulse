import { readFile, readdir, stat } from 'node:fs/promises';
import { resolve, relative, isAbsolute, extname } from 'node:path';
import { gzipSync } from 'node:zlib';

const folder = resolve(process.argv[2] ?? 'web/dist');
const manifest = JSON.parse(await readFile(resolve(folder, '.vite/manifest.json'), 'utf8'));
const isObject = (value) => typeof value === 'object' && value !== null && !Array.isArray(value);
const strings = (value) => Array.isArray(value) && value.every((item) => typeof item === 'string');
if (!isObject(manifest)) throw new Error('Invalid Vite manifest');
for (const entry of Object.values(manifest)) {
  if (!isObject(entry) || typeof entry.file !== 'string' ||
      ['imports', 'dynamicImports', 'css'].some((key) => entry[key] !== undefined && !strings(entry[key]))) throw new Error('Invalid Vite asset entry');
}
function asset(path) {
  const target = resolve(folder, path);
  const contained = relative(folder, target);
  if (isAbsolute(path) || contained.startsWith('..') || isAbsolute(contained)) throw new Error('Asset escaped build directory');
  return target;
}
function closure(keys, seen = new Set()) {
  for (const key of keys) {
    if (seen.has(key)) continue;
    const entry = manifest[key];
    if (!entry) throw new Error(`Missing manifest dependency: ${key}`);
    seen.add(key);
    closure(entry.imports ?? [], seen);
  }
  return seen;
}
const entries = Object.keys(manifest).filter((key) => manifest[key].isEntry === true);
if (entries.length !== 1 || entries[0] !== 'index.html') throw new Error('Expected one SPA entry');
const initial = closure(entries);
const chat = Object.keys(manifest).find((key) => key.endsWith('/ChatPanel.tsx'));
const drawer = Object.keys(manifest).find((key) => key.endsWith('/CitationDrawer.tsx'));
if (!chat || !drawer || initial.has(chat) || initial.has(drawer) || manifest[chat].file === manifest[drawer].file ||
    !manifest['index.html'].dynamicImports?.includes(chat) || !manifest[chat].dynamicImports?.includes(drawer)) throw new Error('Chat and drawer must be separate real dynamic imports');
const files = new Set();
async function scan(path) {
  for (const entry of await readdir(path, { withFileTypes: true })) {
    const target = resolve(path, entry.name);
    if (entry.isSymbolicLink()) throw new Error('Symlink in build output');
    if (entry.isDirectory()) await scan(target);
    else if (['.js', '.css'].includes(extname(target))) files.add(relative(folder, target));
  }
}
await scan(resolve(folder, 'assets'));
for (const entry of Object.values(manifest)) {
  if (!files.has(entry.file) || !(await stat(asset(entry.file))).isFile()) throw new Error(`Missing emitted asset ${entry.file}`);
  for (const css of entry.css ?? []) if (!files.has(css)) throw new Error(`Missing CSS asset ${css}`);
}
const sizes = new Map();
for (const file of files) {
  const bytes = await readFile(asset(file));
  sizes.set(file, { raw: bytes.length, gzip: gzipSync(bytes, { level: 9 }).length });
}
const initialFiles = new Set([...initial].map((key) => manifest[key].file));
const initialBytes = [...initialFiles].reduce((sum, file) => sum + sizes.get(file).gzip, 0);
const cssBytes = [...sizes].filter(([file]) => file.endsWith('.css')).reduce((sum, [, size]) => sum + size.gzip, 0);
const limits = { initialJS: 180 * 1024, lazyChunk: 160 * 1024, css: 40 * 1024 };
const failures = [];
if (initialBytes > limits.initialJS) failures.push('Initial JS exceeds 180 KiB');
if (cssBytes > limits.css) failures.push('CSS exceeds 40 KiB');
for (const [file, size] of sizes) if (file.endsWith('.js') && !initialFiles.has(file) && size.gzip > limits.lazyChunk) failures.push(`${file} exceeds 160 KiB`);
process.stdout.write(`${JSON.stringify({ limits, initialJS: initialBytes, css: cssBytes, assets: Object.fromEntries(sizes), lazy: { chat: manifest[chat].file, drawer: manifest[drawer].file }, failures }, null, 2)}\n`);
if (failures.length) process.exitCode = 1;
