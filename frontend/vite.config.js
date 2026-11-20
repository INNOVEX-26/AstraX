import path from 'node:path'
import { fileURLToPath } from 'node:url'

import react from '@vitejs/plugin-react'
import { loadEnv } from 'vite'
import { defineConfig } from 'vitest/config'

const frontendRoot = path.dirname(fileURLToPath(import.meta.url))

export default defineConfig(({ mode }) => {
  // Load VITE_* values from the current mode's .env files.
  const env = loadEnv(mode, frontendRoot, '')
  const port = Number(env.VITE_PORT) || 5173

  return {
    root: frontendRoot,
    plugins: [react()],

    resolve: {
      alias: {
        '@': path.resolve(frontendRoot, 'src'),
      },
    },

    server: {
      host: '127.0.0.1',
      port,
    },

    preview: {
      host: '127.0.0.1',
      port,
    },

    build: {
      outDir: path.resolve(frontendRoot, 'dist'),
      emptyOutDir: true,
    },

    test: {
      environment: 'jsdom',
      setupFiles: ['./src/testSetup.js'],
      restoreMocks: true,
    },
  }
})
