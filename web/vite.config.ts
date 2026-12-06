import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { loadEnv } from 'vite';
import { defineConfig } from 'vitest/config';
import { resolveApiOrigin } from './src/api.ts';

export default defineConfig(({ mode, command }) => {
  const origin = resolveApiOrigin(
    loadEnv(mode, process.cwd(), 'VITE_API_BASE_URL').VITE_API_BASE_URL,
    command === 'build' || (mode !== 'development' && mode !== 'test'),
  );
  return {
    plugins: [react(), tailwindcss()],
    envDir: false,
    envPrefix: [],
    define: { 'import.meta.env.VITE_API_BASE_URL': JSON.stringify(origin) },
    server: { port: 5173, strictPort: true },
    preview: { port: 4173, strictPort: true },
    build: { manifest: true },
    test: {
      environment: 'jsdom',
      setupFiles: ['./src/tests/setup.ts'],
      clearMocks: true,
      restoreMocks: true,
      unstubGlobals: true,
      unstubEnvs: true,
    },
  };
});
