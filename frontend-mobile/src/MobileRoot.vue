<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { App as NativeApp } from '@capacitor/app'
import { Loader2, WifiOff } from 'lucide-vue-next'
import App from './App.vue'
import ConnectionGate from './components/ConnectionGate.vue'
import PrismWordmark from './components/PrismWordmark.vue'
import { useMailStore } from './stores/mail'
import { getThemeMeta } from './utils/themes'
import {
  forgetServer,
  getConnectionSnapshot,
  initializeMobile,
  resumeSession,
  setStatusBarTheme
} from './services/mobileClient'

const store = useMailStore()
const phase = ref('booting')
const workspace = ref(null)
const initialServer = ref('')
const online = ref(true)
const resumeError = ref('')
let platformCleanup = null
let backListener = null
let sessionGeneration = 0

const resetWorkspace = () => {
  store.$reset()
  store.toasts = []
  store.confirmState = null
}

const showLogin = (message = '') => {
  sessionGeneration += 1
  resetWorkspace()
  resumeError.value = message
  phase.value = 'login'
}

const handleAuthenticated = async () => {
  const snapshot = await getConnectionSnapshot()
  initialServer.value = snapshot.serverUrl || initialServer.value
  online.value = snapshot.online
  resumeError.value = ''
  sessionGeneration += 1
  phase.value = 'app'
}

const handleUnauthorized = async () => {
  if (phase.value !== 'app') return
  const snapshot = await getConnectionSnapshot()
  initialServer.value = snapshot.serverUrl || initialServer.value
  showLogin('登录会话已过期，请重新登录')
}

const handleChangeServer = async () => {
  await forgetServer().catch(() => {})
  initialServer.value = ''
  showLogin('')
}

const handleGateServerChange = (serverUrl) => {
  initialServer.value = serverUrl || ''
}

const handleLoggedOut = () => {
  showLogin('已安全退出当前账号')
}

const refreshAfterResume = () => {
  if (phase.value !== 'app') return
  Promise.allSettled([
    store.refreshAuthMe(),
    store.fetchDomains(),
    store.fetchMails(),
    store.fetchCounts()
  ])
}

const closeTopmostOrExit = async () => {
  if (phase.value !== 'app') {
    await NativeApp.exitApp()
    return
  }
  if (store.confirmState) {
    store.confirmState.onCancel?.()
    return
  }
  if (store.isCommandOpen) {
    store.isCommandOpen = false
    return
  }
  if (store.isComposeOpen) {
    await workspace.value?.closeCompose()
    return
  }
  const modalFlags = [
    'isDomainModalOpen',
    'isExternalModalOpen',
    'isSettingsOpen',
    'isTempModalOpen'
  ]
  const openFlag = modalFlags.find((key) => store[key])
  if (openFlag) {
    store[openFlag] = false
    return
  }
  if (store.activeDomainDns) {
    store.activeDomainDns = null
    return
  }
  if (store.isMobileNavOpen) {
    store.isMobileNavOpen = false
    return
  }
  if (store.selectedMail) {
    store.closeMail()
    return
  }
  if (store.isMailActionsOpen) {
    store.isMailActionsOpen = false
    return
  }
  await NativeApp.exitApp()
}

watch(
  () => store.theme,
  (theme) => {
    const meta = getThemeMeta(theme)
    setStatusBarTheme(meta.isDark ? 'dark' : 'light', meta.barColor).catch(() => {})
  },
  { immediate: true }
)

onMounted(async () => {
  window.addEventListener('prism:unauthorized', handleUnauthorized)
  backListener = await NativeApp.addListener('backButton', closeTopmostOrExit)
  platformCleanup = await initializeMobile({
    onResume: refreshAfterResume,
    onNetworkChange: (status) => {
      online.value = status.connected
    }
  })

  const generation = ++sessionGeneration
  try {
    const snapshot = await getConnectionSnapshot()
    initialServer.value = snapshot.serverUrl || ''
    online.value = snapshot.online
    if (snapshot.serverUrl) {
      try {
        await resumeSession(snapshot.serverUrl)
        if (generation !== sessionGeneration) return
        resumeError.value = ''
        phase.value = 'app'
      } catch (error) {
        if (generation !== sessionGeneration) return
        const message = error?.status === 401
          ? '登录会话已过期，请重新登录'
          : '暂时无法恢复会话，请检查网络、服务器地址和 HTTPS 证书'
        showLogin(message)
      }
    } else {
      phase.value = 'login'
    }
  } catch {
    if (generation === sessionGeneration) showLogin('客户端初始化失败，请重试')
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('prism:unauthorized', handleUnauthorized)
  backListener?.remove()
  platformCleanup?.()
})
</script>

<template>
  <div class="app-viewport bg-[var(--bg-canvas)] text-[var(--text-primary)]">
    <div
      v-if="phase === 'booting'"
      class="h-full flex flex-col items-center justify-center gap-5"
      aria-live="polite"
    >
      <PrismWordmark class="h-6 w-auto text-[var(--text-primary)]" />
      <Loader2 class="w-5 h-5 animate-spin text-[var(--text-muted)]" />
      <span class="text-[12px] text-[var(--text-muted)]">正在安全恢复会话…</span>
    </div>

    <ConnectionGate
      v-else-if="phase === 'login'"
      :initial-server="initialServer"
      :online="online"
      :resume-error="resumeError"
      @authenticated="handleAuthenticated"
      @server-change="handleGateServerChange"
    />

    <template v-else>
      <div
        v-if="!online"
        class="fixed top-0 inset-x-0 z-[70] flex min-h-8 items-center justify-center gap-2 px-4 pt-[env(safe-area-inset-top)] bg-amber-500 text-[11px] font-medium text-black"
        role="status"
      >
        <WifiOff class="w-3.5 h-3.5" />
        <span>当前离线，邮件操作将在网络恢复后可用</span>
      </div>
      <App
        ref="workspace"
        :online="online"
        @change-server="handleChangeServer"
        @logged-out="handleLoggedOut"
      />
    </template>
  </div>
</template>
