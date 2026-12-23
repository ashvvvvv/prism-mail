import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  base: './',
  plugins: [vue()],
  server: {
    port: 5175,
    proxy: {
      '/api': 'http://127.0.0.1:8000'
    }
  },
  build: {
    target: 'es2022',
    sourcemap: false
  },
  test: {
    environment: 'jsdom',
    clearMocks: true,
    restoreMocks: true
  }
})
