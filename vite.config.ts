import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { fileURLToPath } from 'node:url'

export default defineConfig({
  plugins: [tailwindcss(), react()],
  publicDir: 'public/reelink',
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  base: './',
  build: {
    target: 'es2022',
    assetsDir: 'app',
    sourcemap: false,
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (/node_modules[\\/](motion|framer-motion|motion-dom|motion-utils)[\\/]/.test(id)) return 'motion'
        },
      },
    },
  },
  clearScreen: false,
  server: {
    host: '127.0.0.1',
    port: 5184,
    strictPort: true,
    watch: {
      ignored: ['**/src-tauri/**', '**/.build/**', '**/.toolchain/**', '**/.venv/**', '**/release/**'],
    },
  },
})
