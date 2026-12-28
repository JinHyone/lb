import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  base: '/dashboard-assets/',
  build: { outDir: '../linebot_app/web/dist', emptyOutDir: true },
  server: { proxy: { '/api': 'http://127.0.0.1:8000', '/admin': 'http://127.0.0.1:8000', '/health': 'http://127.0.0.1:8000' } }
})
