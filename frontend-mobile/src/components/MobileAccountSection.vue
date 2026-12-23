<script setup>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { Network } from '@capacitor/network'
import {
  Copy,
  LogOut,
  RefreshCw,
  Smartphone,
  Wifi,
  WifiOff
} from 'lucide-vue-next'
import { useMailStore } from '../stores/mail'
import {
  getConnectionSnapshot,
  logout as mobileLogout,
  copyText
} from '../services/mobileClient'

const emit = defineEmits(['change-server', 'logged-out'])
const store = useMailStore()

const APP_VERSION = '1.0.0'

const serverUrl = ref('')
const online = ref(true)
const loggingOut = ref(false)

let networkListener = null

// 仅保留 origin（protocol//host），剔除账号、密码、路径、查询等敏感信息
const serverOrigin = computed(() => {
  if (!serverUrl.value) return ''
  try {
    const u = new URL(serverUrl.value)
    return `${u.protocol}//${u.host}`
  } catch {
    return ''
  }
})

const serverHost = computed(() => {
  if (!serverUrl.value) return ''
  try {
    return new URL(serverUrl.value).host
  } catch {
    return ''
  }
})

const refreshSnapshot = async () => {
  try {
    const snap = await getConnectionSnapshot()
    serverUrl.value = snap?.serverUrl || ''
    online.value = snap?.online !== false
  } catch {
    // 读取快照失败时保留默认在线状态，避免误报离线
  }
}

const handleNetworkStatus = (status) => {
  if (status && typeof status.connected === 'boolean') {
    online.value = status.connected
  }
}

const copyServer = async () => {
  if (!serverOrigin.value) return
  try {
    await copyText(serverOrigin.value)
    store.notify('已复制服务器地址', 'success')
  } catch {
    store.notify('复制失败，请手动选择', 'error')
  }
}

const onChangeServer = () => {
  emit('change-server')
}

const onLogout = async () => {
  if (loggingOut.value) return
  const confirmed = await store.askConfirm({
    title: '退出登录',
    message: '退出后需要重新验证身份才能访问邮箱。',
    confirmText: '退出登录',
    danger: true
  })
  if (!confirmed) return

  loggingOut.value = true
  let errorMsg = ''
  try {
    await mobileLogout(serverUrl.value)
  } catch (err) {
    errorMsg = err?.message || '退出请求失败，已清理本地会话'
  }

  // 无论远程退出是否成功，都确保本地会话清理并通知上层重置工作区
  serverUrl.value = ''
  if (errorMsg) {
    store.notify(errorMsg, 'error')
  } else {
    store.notify('已退出登录', 'success')
  }
  emit('logged-out')
  loggingOut.value = false
}

onMounted(async () => {
  await refreshSnapshot()
  try {
    networkListener = await Network.addListener('networkStatusChange', handleNetworkStatus)
  } catch {
    networkListener = null
  }
})

onBeforeUnmount(() => {
  networkListener?.remove?.()
  networkListener = null
})
</script>

<template>
  <section class="space-y-3">
    <div class="flex items-center justify-between">
      <span class="text-[12px] font-semibold text-[var(--text-primary)]">账户与连接</span>
    </div>

    <div
      class="rounded-xl bg-[var(--bg-subtle)] border border-[var(--border-hairline)] divide-y divide-[var(--border-hairline)]"
    >
      <!-- 当前服务器（仅展示 origin） -->
      <div class="flex items-center gap-3 px-3.5 py-3 min-h-[52px]">
        <div class="flex-1 min-w-0">
          <div class="text-[11px] text-[var(--text-muted)]">当前服务器</div>
          <div class="text-[13px] font-medium text-[var(--text-primary)] truncate">
            {{ serverHost || '未连接' }}
          </div>
        </div>
        <button
          type="button"
          @click="copyServer"
          :disabled="!serverOrigin"
          class="min-w-[44px] min-h-[44px] flex items-center justify-center rounded-lg text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)] transition disabled:opacity-40"
          title="复制服务器地址"
        >
          <Copy class="w-3.5 h-3.5" />
        </button>
      </div>

      <!-- 网络在线状态 -->
      <div class="flex items-center gap-3 px-3.5 py-3 min-h-[52px]">
        <div class="flex-1 min-w-0">
          <div class="text-[11px] text-[var(--text-muted)]">网络状态</div>
          <div
            class="text-[13px] font-medium"
            :class="online ? 'text-[var(--accent-emerald)]' : 'text-[var(--accent-rose)]'"
          >
            {{ online ? '在线' : '离线' }}
          </div>
        </div>
        <component
          :is="online ? Wifi : WifiOff"
          class="w-4 h-4"
          :class="online ? 'text-[var(--accent-emerald)]' : 'text-[var(--accent-rose)]'"
        />
      </div>

      <!-- 应用版本 -->
      <div class="flex items-center gap-3 px-3.5 py-3 min-h-[52px]">
        <div class="flex-1 min-w-0">
          <div class="text-[11px] text-[var(--text-muted)]">应用版本</div>
          <div class="text-[13px] font-medium text-[var(--text-primary)]">{{ APP_VERSION }}</div>
        </div>
        <Smartphone class="w-4 h-4 text-[var(--text-muted)]" />
      </div>
    </div>

    <!-- 更换服务器 -->
    <button
      type="button"
      @click="onChangeServer"
      class="w-full min-h-[44px] inline-flex items-center justify-center gap-1.5 rounded-xl bg-[var(--bg-hover)] hover:bg-[var(--bg-active)] border border-[var(--border-hairline)] text-[12.5px] font-medium text-[var(--text-primary)] transition"
    >
      <RefreshCw class="w-3.5 h-3.5" />
      <span>更换服务器</span>
    </button>

    <!-- 退出登录 -->
    <button
      type="button"
      @click="onLogout"
      :disabled="loggingOut"
      class="w-full min-h-[44px] inline-flex items-center justify-center gap-1.5 rounded-xl bg-transparent border border-[var(--border-hairline)] text-[12.5px] font-medium text-[var(--accent-rose)] hover:bg-[var(--bg-hover)] transition disabled:opacity-40"
    >
      <LogOut class="w-3.5 h-3.5" />
      <span>{{ loggingOut ? '退出中…' : '退出登录' }}</span>
    </button>
  </section>
</template>
