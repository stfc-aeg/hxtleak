/// <reference types="vitest/config" />
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  // Use relative asset paths so the app can be served from any odin-control static path
  base: './',
  build: {
    // The release workflow and deployment expect the built app in build/app
    outDir: 'build/app',
    emptyOutDir: true,
    rollupOptions: {
      output: {
        // Split vendor code from the app into separately cached chunks, keeping each chunk under
        // the 500 kB warning limit. Most of odin-react's size is inlined base64 PNG logos.
        manualChunks(id) {
          if (!id.includes('/node_modules/')) {
            return undefined;
          }
          if (id.includes('/node_modules/@dssg/odin-react/')) {
            return 'odin-react';
          }
          if (/\/node_modules\/(react|react-dom|scheduler)\//.test(id)) {
            return 'react';
          }
          return 'vendor';
        },
      },
    },
  },
  server: {
    port: 3000,
    // Forward API requests to the hxtleak odin-control server, so the development server works
    // without CORS when VITE_ENDPOINT_URL is not set. Set HXTLEAK_URL to use another server.
    proxy: {
      '/api': process.env.HXTLEAK_URL ?? 'http://localhost:8888',
    },
  },
  test: {
    environment: 'jsdom',
    // odin-react imports CSS from its bundle, so must be processed by vite rather than node
    server: { deps: { inline: ['@dssg/odin-react'] } },
  },
});
