import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

const maxArchiveBytes = 10 * 1024 * 1024

export default defineConfig({
  plugins: [
    vue(),
    {
      name: 'repolith-upload-limit',
      configureServer(server) {
        server.middlewares.use((request, response, next) => {
          const path = request.url?.split('?', 1)[0]
          const size = Number(request.headers['content-length'])
          if (request.method !== 'POST' || path !== '/api/projects' || !(size > maxArchiveBytes)) {
            return next()
          }

          response.writeHead(413, { 'Content-Type': 'application/json', Connection: 'close' })
          response.end(JSON.stringify({ detail: 'Размер ZIP превышает 10 МиБ.' }))
        })
      },
    },
  ],
  server: {
    strictPort: true,
    watch: { usePolling: true },
    proxy: { '/api': 'http://api:8000' },
  },
})
