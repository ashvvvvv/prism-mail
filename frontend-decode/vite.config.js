import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  base: '/decode/',
  plugins: [vue()],
  server: {
    port: 5177,
    proxy: {
      '/api': 'http://127.0.0.1:8000'
    }
  }
})
