import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { loadEnv } from 'vite';
import type { Plugin, ResolvedConfig } from 'vite';
import { defineConfig } from 'vitest/config';
import { resolveApiOrigin } from './src/api.ts';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

export function renderPagesHeaders(template: string, origin: string, assets: readonly string[]): string {
  const destination = origin === 'local-loopback' ? "'self'" : resolveApiOrigin(origin, true);
  const policies = template.match(/^ {2}Content-Security-Policy: .+$/gm);
  if (policies?.length !== 1 || policies[0].includes('connect-src')) throw new Error('Expected one static CSP without connect-src.');
  const paths = [...new Set(assets)].filter((file) => /^assets\/[A-Za-z0-9_-]+-[A-Za-z0-9_-]+\.(?:js|css)$/.test(file)).sort();
  if (!paths.length) throw new Error('Expected emitted hashed SPA assets.');
  const headers = template.replace(/^ {2}Content-Security-Policy: .+$/m, (line) => `${line}; connect-src ${destination}`).trimEnd() + '\n' +
    paths.map((file) => `\n/${file}\n  ! Cache-Control\n  Cache-Control: public,max-age=31536000,immutable\n`).join('');
  if (headers.split('\n').some((line) => line.length > 2000) || headers.split('\n').filter((line) => line.startsWith('/')).length > 100) {
    throw new Error('Generated Pages policy exceeds platform limits.');
  }
  return headers;
}

function pagesPolicy(origin: string): Plugin {
  let config: ResolvedConfig | null = null;
  return {
    name: 'pages-static-policy',
    apply: 'build',
    configResolved(resolved) { config = resolved; },
    writeBundle(_options, bundle) {
      if (!config) throw new Error('Missing build configuration.');
      const output = resolve(config.root, config.build.outDir);
      const template = readFileSync(join(config.publicDir, '_headers'), 'utf8');
      writeFileSync(join(output, '_headers'), renderPagesHeaders(template, origin, Object.keys(bundle)));
      for (const prefix of ['assets', 'api', 'mcp', 'webhooks', 'health']) {
        const folder = join(output, prefix);
        mkdirSync(folder, { recursive: true });
        writeFileSync(join(folder, '404.html'), '<!doctype html><meta charset="utf-8"><title>Not found</title><p>Not found.</p>\n');
      }
    },
  };
}

export default defineConfig(({ mode, command }) => {
  const origin = resolveApiOrigin(
    loadEnv(mode, process.cwd(), 'VITE_API_BASE_URL').VITE_API_BASE_URL,
    command === 'build' || (mode !== 'development' && mode !== 'test'),
  );
  return {
    plugins: [react(), tailwindcss(), pagesPolicy(origin), {
      name: 'preview-cache-policy',
      configurePreviewServer(server) {
        server.middlewares.use((request, response, next) => {
          const path = new URL(request.url ?? '/', 'http://localhost').pathname;
          if (path.startsWith('/api/') || path.startsWith('/health/')) { next(); return; }
          const hashedAsset = /^\/assets\/[A-Za-z0-9_-]+-[A-Za-z0-9_-]+\.(?:js|css)$/.test(path) &&
            existsSync(join(server.config.root, server.config.build.outDir, path.slice(1)));
          response.setHeader('Cache-Control', hashedAsset ? 'public,max-age=31536000,immutable' : 'no-cache');
          next();
        });
      },
    }],
    envDir: false,
    envPrefix: [],
    define: { 'import.meta.env.VITE_API_BASE_URL': JSON.stringify(origin) },
    server: { port: 5173, strictPort: true },
    preview: {
      port: 4173, strictPort: true,
      ...(process.env.UNIPULSE_E2E_CERT_DIR ? {
        https: {
          key: readFileSync(join(process.env.UNIPULSE_E2E_CERT_DIR, 'key.pem')),
          cert: readFileSync(join(process.env.UNIPULSE_E2E_CERT_DIR, 'cert.pem')),
        },
        proxy: { '/api': 'http://127.0.0.1:4174', '/health': 'http://127.0.0.1:4174' },
      } : {}),
    },
    build: { manifest: true },
    test: {
      include: ['src/tests/**/*.test.{ts,tsx}'],
      environment: 'jsdom',
      setupFiles: ['./src/tests/setup.ts'],
      clearMocks: true,
      restoreMocks: true,
      unstubGlobals: true,
      unstubEnvs: true,
    },
  };
});
