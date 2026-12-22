import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

// `npm run dev` proxies the API to the Python server (python server.py, port 8765);
// `npm run dev -- --mode live` proxies it to the deployed site instead, to check the UI against real data.
export default defineConfig(({ mode }) => ({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: { '/api': mode === 'live' ? { target: 'https://sprinto-agent-two.vercel.app', changeOrigin: true } : 'http://127.0.0.1:8765' },
  },
  build: { outDir: 'dist', emptyOutDir: true, chunkSizeWarningLimit: 700 },
  test: { environment: 'node', include: ['src/**/*.test.ts'] },
}));
