import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  server: {
    strictPort: true,
    watch: { usePolling: true },
    proxy: { '/api': 'http://api:8000' },
  },
})
