<script setup>
import { ref, computed, watch, nextTick } from 'vue'
import { useMailStore } from '../stores/mail'
import {
  X, Copy, Eye, RotateCw, Sun, Moon, Monitor, Check
} from 'lucide-vue-next'
import MobileAccountSection from './MobileAccountSection.vue'
import { copyText } from '../services/mobileClient'
import { THEME_EDITIONS } from '../utils/themes'

const emit = defineEmits(['change-server', 'logged-out'])

const store = useMailStore()

const modeOptions = [
  { id: 'light', label: '浅色', icon: Sun },
  { id: 'dark', label: '深色', icon: Moon },
  { id: 'system', label: '跟随系统', icon: Monitor }
]

const username = ref('admin')
const currentPassword = ref('')
const newPassword = ref('')
const apiKey = ref('')
const showRevealPrompt = ref(false)
const revealPassword = ref('')
const revealingKey = ref(false)
const revealInputRef = ref(null)
const statusMsg = ref('')
const statusError = ref(false)

const isApiKeyMasked = computed(() => Boolean(apiKey.value && apiKey.value.includes('•')))
const mcpResource = computed(() => {
  const resource = store.authMe?.mcp_oauth_resource
  if (!resource) return ''
  try {
    const url = new URL(resource)
    // Only show the public OAuth resource. Never copy credentials, query strings or fragments.
    if (url.protocol === 'https:' && url.pathname === '/mcp' &&
        !url.username && !url.password && !url.search && !url.hash) {
      return url.origin + '/mcp'
    }
  } catch {}
  return ''
})

const copyMcpResource = async () => {
  if (!mcpResource.value) return
  try {
    await copyText(mcpResource.value)
    store.notify('已复制 MCP 地址', 'success')
  } catch {
    store.notify('复制失败，请长按地址手动复制', 'error')
  }
}

const extractDetailMsg = (detail, fallback) => {
  if (typeof detail === 'string' && detail) return detail
  if (Array.isArray(detail) && detail.length > 0) return detail[0]?.msg || fallback
  return fallback
}

const flash = (msg, isErr = false) => {
  statusMsg.value = msg
  statusError.value = isErr
}

const loadAccount = async () => {
  statusMsg.value = ''
  showRevealPrompt.value = false
  revealPassword.value = ''
  revealingKey.value = false
  const data = await store.refreshAuthMe()
  if (!data || !store.isSettingsOpen) return
  username.value = data.username || 'admin'
  apiKey.value = data.api_key || data.api_key_masked || ''
}

watch(
  () => store.isSettingsOpen,
  (open) => {
    if (open) return loadAccount()
    currentPassword.value = ''
    newPassword.value = ''
    apiKey.value = ''
    revealPassword.value = ''
  }
)

const savePassword = async () => {
  if (!currentPassword.value || !newPassword.value) return
  try {
    const res = await fetch('/api/auth/password', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        new_username: username.value.trim(),
        current_password: currentPassword.value,
        new_password: newPassword.value
      })
    })
    const data = await res.json()
    if (!res.ok) {
      const errMsg = typeof data.detail === 'string' ? data.detail : (Array.isArray(data.detail) ? (data.detail[0]?.msg || '修改失败') : '修改失败')
      flash(errMsg, true)
      return
    }
    currentPassword.value = ''
    newPassword.value = ''
    flash('密码已更新')
  } catch (e) {
    flash(e.message || '网络请求失败', true)
  }
}

const toggleRevealPrompt = async () => {
  showRevealPrompt.value = !showRevealPrompt.value
  revealPassword.value = ''
  if (showRevealPrompt.value) {
    await nextTick()
    revealInputRef.value?.focus()
  }
}

const revealKey = async () => {
  if (!revealPassword.value || revealingKey.value) return
  revealingKey.value = true
  try {
    const res = await fetch('/api/auth/reveal-api-key', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ current_password: revealPassword.value })
    })
    let data = null
    try {
      data = await res.json()
    } catch {}
    if (!res.ok) {
      store.notify(extractDetailMsg(data?.detail, '密码验证未通过'), 'error')
      return
    }
    if (data?.api_key) {
      apiKey.value = data.api_key
      revealPassword.value = ''
      showRevealPrompt.value = false
      store.notify('已解锁完整密钥', 'success')
    }
  } catch (e) {
    store.notify(e.message || '解锁密钥失败', 'error')
  } finally {
    revealingKey.value = false
  }
}

const copyKey = async () => {
  if (!apiKey.value) return
  if (isApiKeyMasked.value) {
    showRevealPrompt.value = true
    await nextTick()
    revealInputRef.value?.focus()
    store.notify('请先输入当前密码解锁完整密钥后再复制')
    return
  }
  try {
    await copyText(apiKey.value)
    store.notify('已复制密钥', 'success')
  } catch {
    store.notify('复制失败，请手动选中复制', 'error')
  }
}

const rotateKey = async () => {
  const ok = await store.askConfirm({
    title: '重置 API 密钥',
    message: '重置后原密钥将立即失效，确定继续吗？',
    confirmText: '重置',
    danger: true
  })
  if (!ok) return
  try {
    const res = await fetch('/api/auth/rotate-api-key', { method: 'POST' })
    let data = null
    try {
      data = await res.json()
    } catch {}
    if (!res.ok) {
      store.notify(extractDetailMsg(data?.detail, '重置密钥失败'), 'error')
      return
    }
    if (data?.api_key) {
      apiKey.value = data.api_key
      showRevealPrompt.value = false
      revealPassword.value = ''
      store.notify('API 密钥已更新', 'success')
    }
  } catch (e) {
    store.notify(e.message || '重置密钥失败', 'error')
  }
}

const close = () => {
  store.isSettingsOpen = false
}
</script>

<template>
  <Transition name="fade-scale">
    <div
      v-if="store.isSettingsOpen"
      class="fixed inset-0 pm-backdrop z-50 flex items-end sm:items-center justify-center p-0 sm:p-4 select-none"
      @click.self="close"
    >
      <div class="pm-modal rounded-t-2xl sm:rounded-2xl w-full max-w-[520px] max-h-[90dvh] flex flex-col overflow-hidden">
        <!-- Header -->
        <div class="px-4 sm:px-5 py-3.5 border-b border-[var(--border-hairline)] flex items-center justify-between flex-shrink-0">
          <h2 class="text-[14.5px] font-semibold text-[var(--text-primary)]">设置</h2>
          <button
            aria-label="关闭设置"
            @click="close"
            class="min-w-[44px] min-h-[44px] p-1.5 rounded-lg text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)] transition"
          >
            <X class="w-4 h-4 mx-auto" />
          </button>
        </div>

        <!-- Scrollable Body -->
        <div class="p-4 sm:p-5 overflow-y-auto space-y-5 pb-safe-compact">
          <!-- Mobile account & connection -->
          <MobileAccountSection
            @change-server="emit('change-server')"
            @logged-out="emit('logged-out')"
          />

          <!-- Appearance -->
          <section class="space-y-3 pt-4 border-t border-[var(--border-hairline)]">
            <span class="text-[12px] font-semibold text-[var(--text-primary)]">界面外观</span>

            <div class="grid grid-cols-2 sm:grid-cols-4 gap-2">
              <button
                v-for="ed in THEME_EDITIONS"
                :key="ed.id"
                type="button"
                @click="store.setUiEdition(ed.id)"
                :aria-pressed="store.uiEdition === ed.id"
                :class="[
                  'relative flex flex-col items-start gap-2 p-2.5 rounded-xl border text-left transition',
                  store.uiEdition === ed.id
                    ? 'bg-[var(--bg-active)] border-[var(--border-focus)] shadow-sm'
                    : 'bg-[var(--bg-subtle)] border-[var(--border-hairline)] hover:bg-[var(--bg-hover)]'
                ]"
              >
                <div class="w-full flex items-center justify-between gap-1">
                  <div
                    class="w-10 h-6 rounded-md overflow-hidden border border-black/10 flex flex-shrink-0"
                    :style="{ backgroundColor: (store.isDarkTheme ? ed.darkSwatch : ed.lightSwatch).bg }"
                  >
                    <span
                      class="w-3 h-full block opacity-85"
                      :style="{ backgroundColor: (store.isDarkTheme ? ed.darkSwatch : ed.lightSwatch).bg }"
                    />
                    <span
                      class="flex-1 h-full flex items-center justify-end pr-1"
                      :style="{ backgroundColor: (store.isDarkTheme ? ed.darkSwatch : ed.lightSwatch).sheet }"
                    >
                      <span
                        class="w-2 h-2 rounded-full block"
                        :style="{ backgroundColor: (store.isDarkTheme ? ed.darkSwatch : ed.lightSwatch).accent }"
                      />
                    </span>
                  </div>
                  <Check
                    v-if="store.uiEdition === ed.id"
                    class="w-3.5 h-3.5 text-[var(--accent-blue)] flex-shrink-0"
                  />
                </div>
                <div class="min-w-0 w-full">
                  <div class="text-[12.5px] font-semibold text-[var(--text-primary)] leading-tight truncate">
                    {{ ed.name }}
                  </div>
                  <div class="text-[10.5px] text-[var(--text-muted)] leading-tight mt-0.5 truncate">
                    {{ ed.subtitle }}
                  </div>
                </div>
              </button>
            </div>

            <div class="flex items-center justify-between flex-wrap gap-2 px-3.5 py-2.5 rounded-xl bg-[var(--bg-subtle)] border border-[var(--border-hairline)]">
              <span class="text-[12px] font-medium text-[var(--text-primary)]">外观模式</span>
              <div class="inline-flex items-center p-0.5 rounded-lg bg-[var(--bg-input)] border border-[var(--border-hairline)]">
                <button
                  v-for="opt in modeOptions"
                  :key="opt.id"
                  type="button"
                  @click="store.setColorMode(opt.id)"
                  :aria-pressed="store.colorMode === opt.id"
                  :class="[
                    'pm-compact-btn min-h-[32px] px-2.5 rounded-md text-[11.5px] flex items-center gap-1.5 transition',
                    store.colorMode === opt.id
                      ? 'bg-[var(--bg-active)] text-[var(--text-primary)] font-medium shadow-sm'
                      : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                  ]"
                >
                  <component :is="opt.icon" class="w-3.5 h-3.5" />
                  <span>{{ opt.label }}</span>
                </button>
              </div>
            </div>
          </section>

          <section v-if="mcpResource" aria-labelledby="mobile-mcp" class="space-y-2 pt-4 border-t border-[var(--border-hairline)]">
            <div class="flex items-center justify-between gap-3">
              <h3 id="mobile-mcp" class="text-[13px] font-semibold text-[var(--text-primary)]">MCP 接入</h3>
              <button type="button" aria-label="复制 MCP 地址" @click="copyMcpResource"
                class="pm-btn-primary inline-flex items-center gap-1.5 px-3 min-h-[44px] rounded-xl text-[13px] font-medium">
                <Copy class="w-4 h-4" aria-hidden="true" />复制地址
              </button>
            </div>
            <code dir="ltr" class="block select-text break-all rounded-xl bg-[var(--bg-input)] px-3 py-2.5 text-[13px] text-[var(--text-primary)]">{{ mcpResource }}</code>
            <p class="text-[13px] leading-relaxed text-[var(--text-secondary)]">
              将地址粘贴到支持 OAuth 的客户端，在邮局确认权限。默认只读，无需 API 密钥。
              <span v-if="store.authMe.gemini_send_available">如需 Gemini 直发，请在授权页单独勾选。</span>
            </p>
          </section>

          <!-- Account Security -->
          <section class="space-y-3 pt-4 border-t border-[var(--border-hairline)]">
            <span class="text-[12px] font-semibold text-[var(--text-primary)]">账户安全</span>
            <form @submit.prevent="savePassword" class="space-y-2.5">
              <div class="grid grid-cols-1 sm:grid-cols-3 gap-2">
                <input
                  v-model="username"
                  type="text"
                  placeholder="用户名"
                  required
                  class="bg-[var(--bg-input)] border border-[var(--border-hairline)] focus:border-[var(--border-focus)] rounded-xl px-3 py-2 text-[12.5px] text-[var(--text-primary)] focus:outline-none"
                />
                <input
                  v-model="currentPassword"
                  type="password"
                  placeholder="当前密码"
                  required
                  class="bg-[var(--bg-input)] border border-[var(--border-hairline)] focus:border-[var(--border-focus)] rounded-xl px-3 py-2 text-[12.5px] text-[var(--text-primary)] focus:outline-none"
                />
                <input
                  v-model="newPassword"
                  type="password"
                  placeholder="新密码（至少 10 位）"
                  minlength="10"
                  required
                  class="bg-[var(--bg-input)] border border-[var(--border-hairline)] focus:border-[var(--border-focus)] rounded-xl px-3 py-2 text-[12.5px] text-[var(--text-primary)] focus:outline-none"
                />
              </div>
              <div class="flex items-center justify-between min-h-[28px]">
                <span
                  v-if="statusMsg"
                  :class="['text-[11.5px]', statusError ? 'text-[var(--accent-rose)]' : 'text-[var(--accent-emerald)]']"
                >
                  {{ statusMsg }}
                </span>
                <span v-else />
                <button
                  type="submit"
                  class="pm-btn-primary px-3.5 py-1.5 min-h-[40px] rounded-lg text-[12px] font-medium"
                >
                  保存修改
                </button>
              </div>
            </form>
          </section>

          <!-- API Key -->
          <section class="space-y-3 pt-4 border-t border-[var(--border-hairline)]">
            <span class="text-[12px] font-semibold text-[var(--text-primary)]">API 密钥</span>

            <div class="flex items-center gap-2 flex-wrap sm:flex-nowrap">
              <input
                :value="apiKey"
                readonly
                type="text"
                class="flex-1 min-w-[160px] bg-[var(--bg-input)] border border-[var(--border-hairline)] rounded-xl px-3 py-2 text-[11.5px] font-mono text-[var(--text-secondary)] focus:outline-none"
              />
              <button
                v-if="isApiKeyMasked"
                type="button"
                @click="toggleRevealPrompt"
                class="min-h-[40px] px-3 rounded-xl bg-[var(--bg-subtle)] hover:bg-[var(--bg-hover)] border border-[var(--border-hairline)] text-[12px] text-[var(--text-primary)] flex items-center gap-1.5 transition"
              >
                <Eye class="w-3.5 h-3.5" />
                <span>查看</span>
              </button>
              <button
                type="button"
                @click="copyKey"
                class="min-h-[40px] px-3 rounded-xl bg-[var(--bg-hover)] hover:bg-[var(--bg-active)] border border-[var(--border-hairline)] text-[12px] text-[var(--text-primary)] flex items-center gap-1.5 transition"
              >
                <Copy class="w-3.5 h-3.5" />
                <span>复制</span>
              </button>
              <button
                type="button"
                @click="rotateKey"
                class="min-h-[40px] px-3 rounded-xl bg-[var(--bg-subtle)] hover:bg-[var(--bg-hover)] border border-[var(--border-hairline)] text-[12px] text-[var(--text-secondary)] flex items-center gap-1.5 transition"
                title="重置密钥"
              >
                <RotateCw class="w-3.5 h-3.5" />
                <span>重置</span>
              </button>
            </div>

            <form
              v-if="showRevealPrompt && isApiKeyMasked"
              @submit.prevent="revealKey"
              class="flex items-center gap-2 pt-1"
            >
              <input
                ref="revealInputRef"
                v-model="revealPassword"
                type="password"
                placeholder="输入当前登录密码以查看完整密钥"
                required
                class="flex-1 min-w-0 bg-[var(--bg-input)] border border-[var(--border-hairline)] focus:border-[var(--border-focus)] rounded-xl px-3 py-1.5 text-[12px] text-[var(--text-primary)] focus:outline-none"
              />
              <button
                type="submit"
                :disabled="!revealPassword || revealingKey"
                class="pm-btn-primary px-3 py-1.5 min-h-[40px] rounded-lg text-[12px] font-medium disabled:opacity-40 flex-shrink-0"
              >
                {{ revealingKey ? '验证中…' : '确认查看' }}
              </button>
              <button
                type="button"
                @click="showRevealPrompt = false"
                class="px-2.5 py-1.5 min-h-[40px] rounded-lg text-[12px] text-[var(--text-muted)] hover:text-[var(--text-primary)] transition flex-shrink-0"
              >
                取消
              </button>
            </form>
          </section>
        </div>

        <!-- Footer -->
        <div class="px-4 sm:px-5 pt-3.5 pb-safe-footer border-t border-[var(--border-hairline)] bg-[var(--bg-subtle)] flex items-center justify-end flex-shrink-0">
          <button
            type="button"
            @click="close"
            class="min-h-[44px] px-4 rounded-lg bg-[var(--bg-hover)] hover:bg-[var(--bg-active)] text-[12px] text-[var(--text-primary)] font-medium transition"
          >
            完成
          </button>
        </div>
      </div>
    </div>
  </Transition>
</template>
