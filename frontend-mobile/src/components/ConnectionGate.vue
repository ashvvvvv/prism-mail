<script>
/**
 * 纯逻辑辅助函数（与组件解耦，便于在缺少组件测试工具时直接单测）。
 * 注意：本文件不直接持久化密码，“记住登录”仅作为参数交由 service 层处理。
 */

/**
 * 分类登录失败错误。
 * 401/403 → 凭据错误；连接拒绝、DNS、证书、超时等 → 网络错误；其余回退到原始信息。
 * @param {any} err
 * @returns {{ kind: 'credentials' | 'network' | 'unknown', message: string }}
 */
export function classifyAuthError(err) {
  const status = err?.status ?? err?.statusCode ?? err?.response?.status
  const code = String(err?.code || '')
  const rawMessage = String(err?.message || err?.detail || err?.error || '')
  if (
    status === 401 ||
    status === 403 ||
    code === 'AUTH_FAILED' ||
    /\b401\b|\b403\b|unauthorized|forbidden/i.test(rawMessage)
  ) {
    return { kind: 'credentials', message: '用户名或密码错误，请检查后重试' }
  }
  if (
    code === 'NETWORK_ERROR' ||
    code === 'NOT_SUPPORTED' ||
    /certificate|证书|unable to verify|self-signed|ECONN|ENOTFOUND|EHOSTUNREACH|ECONNREFUSED|ETIMEDOUT|EAI_AGAIN|network|timeout|timed? ?out|fetch failed|NetworkError|无法连接|连接失败|连接被拒绝|超时|DNS|网络/i.test(
      rawMessage
    )
  ) {
    return { kind: 'network', message: '无法连接到服务器，请检查网络、服务器地址与证书有效性' }
  }
  return { kind: 'unknown', message: rawMessage || '登录失败，请稍后重试' }
}

/**
 * 判断地址是否为未加密的明文 HTTP 地址。
 * @param {string} url
 * @returns {boolean}
 */
export function isInsecureHttpUrl(url) {
  return /^http:\/\//i.test(String(url || '').trim())
}

/**
 * 提取服务器地址校验失败的具体提示（service 抛出的错误信息优先）。
 * @param {any} err
 * @returns {string}
 */
export function classifyServerError(err) {
  const rawMessage = String(err?.message || err?.detail || err?.error || '')
  return rawMessage || '服务器地址格式不正确，请输入域名或完整 URL'
}
</script>

<script setup>
import { ref, computed, watch, onMounted, nextTick } from 'vue'
import { normalizeServerUrl, login, resumeSession } from '../services/mobileClient.js'
import PrismWordmark from './PrismWordmark.vue'
import {
  Server,
  User,
  Lock,
  Eye,
  EyeOff,
  Loader2,
  ArrowLeft,
  ShieldAlert,
  WifiOff,
  AlertTriangle
} from 'lucide-vue-next'

const props = defineProps({
  /** 已有服务器地址；非空时默认进入登录表单 */
  initialServer: { type: String, default: '' },
  /** 是否在线；离线时禁用登录提交 */
  online: { type: Boolean, default: true },
  /** 上次会话恢复失败原因，进入登录表单时展示 */
  resumeError: { type: String, default: '' }
})

const emit = defineEmits(['authenticated', 'server-change'])

const mode = ref(props.initialServer && props.initialServer.trim() ? 'login' : 'server')
const serverInput = ref(props.initialServer || '')
const confirmedServer = ref(props.initialServer || '')
const username = ref('')
const password = ref('')
const showPassword = ref(false)
const remember = ref(true)
const loading = ref(false)
const serverError = ref('')
const loginError = ref(props.resumeError || '')

watch(
  () => props.resumeError,
  (value) => {
    loginError.value = value || ''
  }
)

/** 调用 service 规范化地址；非法地址返回 null，不回退原始字符串 */
const safeNormalize = (raw) => {
  try {
    const normalized = normalizeServerUrl(raw)
    return normalized == null ? null : String(normalized).trim()
  } catch {
    return null
  }
}

const insecureWarning = computed(() => isInsecureHttpUrl(confirmedServer.value || serverInput.value))

// Keep invalid non-empty input submittable so the user receives a concrete
// validation error instead of an unexplained disabled button.
const canSubmitServer = computed(() => serverInput.value.trim().length > 0 && !loading.value)
const canSubmitLogin = computed(
  () => username.value.trim().length > 0 && password.value.length > 0 && !loading.value && props.online
)

const focusServerInput = () => {
  nextTick(() => {
    document.getElementById('pg-server')?.focus()
  })
}

/** 服务器步骤：提交时真正校验并规范化；非法则提示具体错误并停留本步骤 */
const confirmServer = async () => {
  if (loading.value) return
  const raw = serverInput.value.trim()
  if (!raw) {
    serverError.value = '请输入有效的服务器地址（域名或完整 URL）'
    return
  }
  let normalized
  try {
    normalized = normalizeServerUrl(raw)
  } catch (err) {
    serverError.value = classifyServerError(err)
    return
  }
  if (!normalized || !String(normalized).trim()) {
    serverError.value = '请输入有效的服务器地址（域名或完整 URL）'
    return
  }
  normalized = String(normalized).trim()
  serverError.value = ''
  confirmedServer.value = normalized
  serverInput.value = normalized
  emit('server-change', normalized)
  mode.value = 'login'
  loginError.value = props.resumeError || ''
}

/** 失焦仅在地址合法时规范化；非法地址保留原值，等待提交校验 */
const handleServerBlur = () => {
  if (!serverInput.value.trim()) return
  const normalized = safeNormalize(serverInput.value)
  if (normalized) serverInput.value = normalized
}

/** 返回服务器配置步骤；不清空用户名，密码不在本机保留 */
const goToServer = () => {
  if (loading.value) return
  mode.value = 'server'
  password.value = ''
  showPassword.value = false
  loginError.value = ''
  serverInput.value = confirmedServer.value
  focusServerInput()
}

const handleLogin = async () => {
  if (loading.value || !props.online) return
  const account = username.value.trim()
  if (!account || !password.value) {
    loginError.value = '请输入用户名和密码'
    return
  }
  loading.value = true
  loginError.value = ''
  try {
    const result = await login({
      serverUrl: confirmedServer.value,
      username: account,
      password: password.value,
      remember: remember.value
    })
    const session = await resumeSession(result?.serverUrl || confirmedServer.value)
    emit('authenticated', session ?? result?.data ?? result)
  } catch (err) {
    loginError.value = classifyAuthError(err).message
    password.value = ''
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  const normalized = safeNormalize(props.initialServer)
  if (normalized) {
    confirmedServer.value = normalized
    serverInput.value = normalized
  }
})
</script>

<template>
  <div class="gate-shell app-viewport flex overflow-y-auto bg-[var(--bg-canvas)] text-[var(--text-primary)]">
    <div class="m-auto w-full max-w-[420px] space-y-6 px-5">
      <header class="space-y-4">
        <PrismWordmark class="h-5 w-auto" aria-label="PrismMail" />
        <div class="steps" aria-hidden="true"><span /><span :class="{ active: mode !== 'server' }" /></div>
        <h1 class="text-[26px] font-semibold tracking-tight">{{ mode === 'server' ? '连接你的邮局' : '登录邮箱' }}</h1>
        <p class="text-[14px] text-[var(--text-secondary)]">
          {{ mode === 'server' ? '输入 PrismMail 所在的域名，默认使用 HTTPS。' : '请使用这个邮局的用户名和密码。' }}
        </p>
      </header>

      <form class="pm-sheet rounded-2xl p-5 space-y-4" novalidate @submit.prevent="mode === 'server' ? confirmServer() : handleLogin()">
        <!-- 步骤一：服务器地址 -->
        <template v-if="mode === 'server'">
          <div class="space-y-1.5">
            <label for="pg-server" class="block text-[12px] font-medium text-[var(--text-secondary)]">
              服务器地址
            </label>
            <div class="relative">
              <Server class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--text-muted)]" />
              <input
                id="pg-server"
                v-model="serverInput"
                type="text"
                inputmode="url"
                autocomplete="url"
                spellcheck="false"
                placeholder="mail.example.com"
                :aria-invalid="Boolean(serverError)"
                :aria-describedby="serverError ? 'pg-server-error' : undefined"
                class="w-full min-h-[44px] bg-[var(--bg-input)] border border-[var(--border-hairline)] focus:border-[var(--border-focus)] rounded-xl pl-9 pr-3 py-2.5 text-[13px] font-mono text-[var(--text-primary)] placeholder-[var(--text-muted)] focus:outline-none transition"
                @blur="handleServerBlur"
              />
            </div>
            <p
              v-if="insecureWarning"
              id="pg-server-warn"
              class="flex items-start gap-1.5 text-[11.5px] leading-relaxed text-[var(--accent-amber)]"
            >
              <AlertTriangle class="w-3.5 h-3.5 mt-0.5 flex-shrink-0" />
              当前为未加密的 HTTP 地址，登录信息将明文传输。请改用 HTTPS。仅调试版允许通过 HTTP 连接 localhost、127.0.0.1 或 10.0.2.2。
            </p>
            <p v-if="serverError" id="pg-server-error" role="alert" class="text-[11.5px] text-[var(--accent-rose)]">
              {{ serverError }}
            </p>
          </div>

          <button
            type="submit"
            :disabled="!canSubmitServer"
            :aria-busy="loading"
            class="pm-btn-primary w-full min-h-[44px] rounded-xl text-[13px] font-medium disabled:opacity-40 disabled:cursor-not-allowed inline-flex items-center justify-center gap-2"
          >
            <Loader2 v-if="loading" class="w-4 h-4 animate-spin" />
            继续
          </button>
        </template>

        <!-- 步骤二：登录表单 -->
        <template v-else>
          <div class="flex items-center justify-between gap-2">
            <div class="min-w-0 flex items-center gap-1.5 text-[12.5px] text-[var(--text-secondary)]">
              <Server class="w-3.5 h-3.5 flex-shrink-0 text-[var(--text-muted)]" />
              <span class="truncate font-mono">{{ confirmedServer }}</span>
            </div>
            <button
              type="button"
              class="flex-shrink-0 inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-[12px] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] transition"
              @click="goToServer"
            >
              <ArrowLeft class="w-3.5 h-3.5" />
              更换服务器
            </button>
          </div>

          <div class="space-y-1.5">
            <label for="pg-username" class="block text-[12px] font-medium text-[var(--text-secondary)]">
              用户名
            </label>
            <div class="relative">
              <User class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--text-muted)]" />
              <input
                id="pg-username"
                v-model="username"
                type="text"
                autocomplete="username"
                spellcheck="false"
                placeholder="请输入用户名"
                :aria-invalid="Boolean(loginError)"
                class="w-full min-h-[44px] bg-[var(--bg-input)] border border-[var(--border-hairline)] focus:border-[var(--border-focus)] rounded-xl pl-9 pr-3 py-2.5 text-[13px] text-[var(--text-primary)] placeholder-[var(--text-muted)] focus:outline-none transition"
              />
            </div>
          </div>

          <div class="space-y-1.5">
            <label for="pg-password" class="block text-[12px] font-medium text-[var(--text-secondary)]">
              密码
            </label>
            <div class="relative">
              <Lock class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[var(--text-muted)]" />
              <input
                id="pg-password"
                v-model="password"
                :type="showPassword ? 'text' : 'password'"
                autocomplete="current-password"
                placeholder="请输入密码"
                :aria-invalid="Boolean(loginError)"
                :aria-describedby="loginError ? 'pg-login-error' : undefined"
                class="w-full min-h-[44px] bg-[var(--bg-input)] border border-[var(--border-hairline)] focus:border-[var(--border-focus)] rounded-xl pl-9 pr-10 py-2.5 text-[13px] font-mono text-[var(--text-primary)] placeholder-[var(--text-muted)] focus:outline-none transition"
              />
              <button
                type="button"
                :aria-label="showPassword ? '隐藏密码' : '显示密码'"
                :title="showPassword ? '隐藏密码' : '显示密码'"
                class="absolute right-2.5 top-1/2 -translate-y-1/2 p-1.5 text-[var(--text-muted)] hover:text-[var(--text-primary)] transition"
                @click="showPassword = !showPassword"
              >
                <EyeOff v-if="showPassword" class="w-4 h-4" />
                <Eye v-else class="w-4 h-4" />
              </button>
            </div>
          </div>

          <label class="flex items-center gap-2 text-[12px] text-[var(--text-secondary)] select-none cursor-pointer">
            <input
              v-model="remember"
              type="checkbox"
              class="w-4 h-4 accent-[var(--btn-primary-bg)]"
            />
            记住登录
          </label>

          <p
            v-if="insecureWarning"
            class="flex items-start gap-1.5 text-[11.5px] leading-relaxed text-[var(--accent-amber)]"
          >
            <ShieldAlert class="w-3.5 h-3.5 mt-0.5 flex-shrink-0" />
            当前为未加密的 HTTP 地址，登录信息将明文传输。请改用 HTTPS。仅调试版允许通过 HTTP 连接 localhost、127.0.0.1 或 10.0.2.2。
          </p>

          <p
            v-if="!online"
            class="flex items-start gap-1.5 text-[11.5px] leading-relaxed text-[var(--accent-amber)]"
          >
            <WifiOff class="w-3.5 h-3.5 mt-0.5 flex-shrink-0" />
            当前处于离线状态，请连接网络后再登录。
          </p>

          <p v-if="loginError" id="pg-login-error" role="alert" class="text-[11.5px] text-[var(--accent-rose)]">
            {{ loginError }}
          </p>

          <button
            type="submit"
            :disabled="!canSubmitLogin"
            :aria-busy="loading"
            class="pm-btn-primary w-full min-h-[44px] rounded-xl text-[13px] font-medium disabled:opacity-40 disabled:cursor-not-allowed inline-flex items-center justify-center gap-2"
          >
            <Loader2 v-if="loading" class="w-4 h-4 animate-spin" />
            {{ loading ? '正在登录…' : '登录' }}
          </button>
        </template>
      </form>

      <p class="text-[13px] leading-relaxed text-[var(--text-secondary)]">
        客户端只保存服务器地址和登录会话，不保存密码。
      </p>
    </div>
  </div>
</template>

<style scoped>
.steps { display: flex; gap: 5px; }
.steps span { width: 32px; height: 3px; border-radius: 2px; background: var(--border-strong); }
.steps span:first-child, .steps .active { background: var(--accent-blue); }
.gate-shell h1 + p { margin-top: 6px; }
.gate-shell form label { font-size: 14px; }
.gate-shell form input:not([type="checkbox"]), .gate-shell button[type="submit"] { min-height: 48px; }
.gate-shell button[type="submit"] { font-size: 15px; }
html[data-edition="editorial"] .gate-shell :is(form, button, input) { border-radius: 4px; }
.gate-shell {
  padding-top: calc(1.25rem + env(safe-area-inset-top, 0px));
  padding-bottom: calc(1.25rem + env(safe-area-inset-bottom, 0px));
  padding-left: env(safe-area-inset-left, 0px);
  padding-right: env(safe-area-inset-right, 0px);
}
</style>
