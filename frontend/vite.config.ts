import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  base: './',
  // Meant for the web: here the list of cities is read from the disk, and only when it is needed.
  build: { chunkSizeWarningLimit: 1500 },
  plugins: [react()],
  test: {
    environment: 'jsdom',
    setupFiles: './src/test/setup.ts',
    clearMocks: true,
    // Reading every page for the first time takes a while on a busy computer.
    hookTimeout: 30_000,
    exclude: ['tests/**', 'node_modules/**', 'dist/**'],
  },
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
  },
})
