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
  },
  server: {
    port: 3000,
  },
  test: {
    environment: 'jsdom',
    // odin-react imports CSS from its bundle, so must be processed by vite rather than node
    server: { deps: { inline: ['@dssg/odin-react'] } },
  },
});
