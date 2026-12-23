import { createApp } from 'vue'
import { createPinia } from 'pinia'
import './style.css'
import MobileRoot from './MobileRoot.vue'
import { apiFetch } from './services/mobileClient'

const originalFetch = window.fetch.bind(window)

// Reuse the existing API-oriented store without rerouting assets or external content.
window.fetch = async (input, init = {}) => {
  const url = typeof input === 'string' ? input : input?.url || ''
  const isApi =
    url.startsWith('/api/') ||
    url.startsWith(`${window.location.origin}/api/`) ||
    /^https?:\/\/[^/]+\/api\//i.test(url)

  if (isApi) return apiFetch(input, init)
  return originalFetch(input, init)
}

createApp(MobileRoot).use(createPinia()).mount('#app')
