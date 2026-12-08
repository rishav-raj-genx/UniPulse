import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { loadEnv } from 'vite';
import { defineConfig } from 'vitest/config';
import { resolveApiOrigin } from './src/api.ts';
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

export default defineConfig(({ mode, command }) => {
  const origin = resolveApiOrigin(
    loadEnv(mode, process.cwd(), 'VITE_API_BASE_URL').VITE_API_BASE_URL,
    command === 'build' || (mode !== 'development' && mode !== 'test'),
  );
  return {
    plugins: [react(), tailwindcss(), {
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
