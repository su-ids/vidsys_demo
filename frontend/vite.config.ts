import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': 'http://localhost:8000',
    },
    // cloudflared quick tunnels use a random *.trycloudflare.com subdomain
    // each run -- allow the whole subdomain instead of one specific host.
    allowedHosts: ['.trycloudflare.com'],
  },
})
