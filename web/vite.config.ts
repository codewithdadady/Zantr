import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// `npm run dev` expects `zantr serve` to be running beside it. ZANTR_PORT picks which one (8420 real, 8421 test workspace).
const api = `http://localhost:${process.env.ZANTR_PORT ?? 8420}`;

export default defineConfig({
  plugins: [react()],
  server: { port: 5273, strictPort: true, proxy: { '/api': { target: api, changeOrigin: true } } },
  build: { outDir: 'dist', sourcemap: false, chunkSizeWarningLimit: 900, assetsInlineLimit: 0 },
});
