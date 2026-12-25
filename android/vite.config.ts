import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { fileURLToPath } from 'node:url'
const path = (v: string) => fileURLToPath(new URL(v, import.meta.url))
export default defineConfig({
  root: path('./web'),
  plugins: [react()],
  publicDir: false,
  base: './',
  build: {
    target: 'chrome79',
    outDir: path('../.build/android/ui'),
    emptyOutDir: true,
    sourcemap: false,
    assetsInlineLimit: 0,
  },
})
