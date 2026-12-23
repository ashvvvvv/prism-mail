/**
 * PrismMail Android 客户端 —— 原生连接服务模块。
 *
 * 职责：
 * - 服务器地址的规范化、持久化（唯一持久化的连接配置）；
 * - 相对路径 API 请求解析、统一请求头、401 事件派发；
 * - 登录 / 会话恢复 / 登出 / 忘记服务器；
 * - 生命周期（App resume、网络变化）、状态栏、剪贴板、外链、附件下载与分享。
 *
 * 安全约束：
 * - 不在 Preferences / localStorage 保存用户名、密码或会话令牌；
 * - 不记录任何敏感信息；
 * - 服务端 URL 是唯一持久化的连接配置。
 */

import { Capacitor, CapacitorCookies } from '@capacitor/core'
import { App } from '@capacitor/app'
import { Browser } from '@capacitor/browser'
import { Clipboard } from '@capacitor/clipboard'
import { Directory, Filesystem } from '@capacitor/filesystem'
import { FileTransfer } from '@capacitor/file-transfer'
import { Network } from '@capacitor/network'
import { Preferences } from '@capacitor/preferences'
import { Share } from '@capacitor/share'
import { SplashScreen } from '@capacitor/splash-screen'
import { StatusBar, Style } from '@capacitor/status-bar'

// ---------------------------------------------------------------------------
// 环境探测与原始 fetch 捕获
// ---------------------------------------------------------------------------

/** 是否运行在 Capacitor 原生平台（Android / iOS）。 */
export const isNative =
  typeof Capacitor !== 'undefined' &&
  typeof Capacitor.isNativePlatform === 'function' &&
  Capacitor.isNativePlatform()

/**
 * 模块初始化时捕获原始 fetch。主入口之后会把 window.fetch 包装成对 apiFetch
 * 的转发，apiFetch 内部只能使用该捕获引用，禁止每次动态读取 window.fetch，
 * 否则会造成递归调用。
 */
const nativeFetch =
  typeof globalThis !== 'undefined' && typeof globalThis.fetch === 'function'
    ? globalThis.fetch.bind(globalThis)
    : null

// ---------------------------------------------------------------------------
// 常量与错误类型
// ---------------------------------------------------------------------------

const SERVER_URL_KEY = 'prism_mobile_server_url'
const REQUESTED_WITH_HEADER = 'X-Requested-With'
const REQUESTED_WITH_VALUE = 'PrismMail'

const ALLOWED_PROTOCOLS = new Set(['http:', 'https:'])

/**
 * 供 UI 直接展示的连接错误。
 * @property {number|null} status  HTTP 状态码（网络层错误为 null）
 * @property {string} code         机器可读错误码，便于 UI 分支处理
 * @property {unknown} cause       原始异常（如有）
 */
export class MobileClientError extends Error {
  constructor(message, { status = null, code = 'UNKNOWN', cause = null } = {}) {
    super(message)
    this.name = 'MobileClientError'
    this.status = status
    this.code = code
    this.cause = cause
  }
}

// ---------------------------------------------------------------------------
// 服务器地址规范化
// ---------------------------------------------------------------------------

/**
 * 规范化服务端 URL。
 * - 缺省协议补 https://；
 * - 仅允许 http/https；
 * - 禁止用户名 / 密码 / query / hash / 非根路径；
 * - 返回去除尾斜杠的根地址（origin）。
 * 说明：HTTP 指向非环回 / 私网地址时仍允许通过（自建场景），由 UI 另行警告。
 *
 * @param {string|URL} value
 * @returns {string} 规范化后的根地址
 * @throws {MobileClientError} code=INVALID_SERVER_URL
 */
export function normalizeServerUrl(value) {
  if (value === null || value === undefined) {
    throw new MobileClientError('服务器地址不能为空', { code: 'INVALID_SERVER_URL' })
  }
  let raw = String(value).trim()
  if (!raw) {
    throw new MobileClientError('服务器地址不能为空', { code: 'INVALID_SERVER_URL' })
  }
  if (!/^[a-zA-Z][a-zA-Z0-9+.-]*:\/\//.test(raw)) {
    raw = `https://${raw}`
  }
  let url
  try {
    url = new URL(raw)
  } catch {
    throw new MobileClientError('服务器地址格式不正确', { code: 'INVALID_SERVER_URL' })
  }
  if (!ALLOWED_PROTOCOLS.has(url.protocol)) {
    throw new MobileClientError('仅支持 http/https 服务器地址', { code: 'INVALID_SERVER_URL' })
  }
  if (url.username || url.password) {
    throw new MobileClientError('服务器地址不能包含用户名或密码', { code: 'INVALID_SERVER_URL' })
  }
  if (url.search || url.hash) {
    throw new MobileClientError('服务器地址不能包含查询参数或锚点', { code: 'INVALID_SERVER_URL' })
  }
  const path = url.pathname.replace(/\/+$/, '')
  if (path) {
    throw new MobileClientError('服务器地址只能是根地址，不能包含路径', { code: 'INVALID_SERVER_URL' })
  }
  return url.origin
}

// ---------------------------------------------------------------------------
// 持久化（仅保存服务器地址）
// ---------------------------------------------------------------------------

/** 内存缓存，避免每次请求都异步读取 Preferences。 */
let savedUrlCache = null
let savedUrlLoaded = false

async function loadSavedServerUrl() {
  const { value } = await Preferences.get({ key: SERVER_URL_KEY })
  savedUrlCache = value ? normalizeServerUrl(value) : null
  savedUrlLoaded = true
  return savedUrlCache
}

/**
 * 读取已保存的服务器地址（规范化后）。未配置时返回 null。
 * @returns {Promise<string|null>}
 */
export async function getSavedServerUrl() {
  if (!savedUrlLoaded) return loadSavedServerUrl()
  return savedUrlCache
}

/**
 * 保存服务器地址。
 * @param {string} url
 * @returns {Promise<string>} 规范化后的地址
 */
export async function saveServerUrl(url) {
  const normalized = normalizeServerUrl(url)
  await Preferences.set({ key: SERVER_URL_KEY, value: normalized })
  savedUrlCache = normalized
  savedUrlLoaded = true
  return normalized
}

// ---------------------------------------------------------------------------
// 内部工具
// ---------------------------------------------------------------------------

function isAbsoluteUrl(value) {
  return /^[a-zA-Z][a-zA-Z0-9+.-]*:\/\//.test(value)
}

function resolveAbsoluteUrl(rawUrl, base) {
  if (isAbsoluteUrl(rawUrl)) return rawUrl
  if (!base) {
    throw new MobileClientError('尚未配置服务器地址', { code: 'SERVER_NOT_CONFIGURED' })
  }
  const path = rawUrl.startsWith('/') ? rawUrl : `/${rawUrl}`
  return `${base}${path}`
}

async function readErrorDetail(res) {
  try {
    const data = await res.clone().json()
    if (typeof data?.detail === 'string') return data.detail
    if (Array.isArray(data?.detail) && data.detail[0]?.msg) return data.detail[0].msg
  } catch {
    /* ignore */
  }
  return null
}

/** 读取响应 JSON，失败时返回 null，不抛敏感堆栈。 */
async function readJsonSafe(res) {
  try {
    return await res.clone().json()
  } catch {
    return null
  }
}

// ---------------------------------------------------------------------------
// 核心请求
// ---------------------------------------------------------------------------

/**
 * 统一 API 请求。
 * - 把 /api/... 与 /... 的相对路径解析到已保存（或显式传入）的服务器；
 * - 自动补充 X-Requested-With: PrismMail；
 * - web 端 credentials=include；原生平台由 CapacitorHttp 补丁管理 Cookie；
 * - 非登录 API 返回 401 时派发 window CustomEvent 'prism:unauthorized'；
 * - 保留 Request / Headers / AbortSignal。
 *
 * @param {string|Request} input  请求地址或 Request 对象
 * @param {RequestInit} [init={}]
 * @param {string|null} [explicitServerUrl=null] 显式服务器地址，覆盖已保存地址
 * @returns {Promise<Response>}
 */
export async function apiFetch(input, init = {}, explicitServerUrl = null) {
  const rawUrl = typeof input === 'string' ? input : input?.url
  if (!rawUrl) {
    throw new MobileClientError('请求地址不能为空', { code: 'INVALID_REQUEST' })
  }

  const base = explicitServerUrl
    ? normalizeServerUrl(explicitServerUrl)
    : await getSavedServerUrl()
  const url = resolveAbsoluteUrl(rawUrl, base)

  const sourceHeaders =
    typeof input === 'string' ? init?.headers : input.headers
  const headers = new Headers(sourceHeaders || undefined)
  if (init?.headers) {
    new Headers(init.headers).forEach((value, key) => headers.set(key, value))
  }
  if (!headers.has(REQUESTED_WITH_HEADER)) {
    headers.set(REQUESTED_WITH_HEADER, REQUESTED_WITH_VALUE)
  }

  const method =
    init?.method || (typeof input !== 'string' ? input.method : undefined) || 'GET'
  const body = init?.body !== undefined ? init.body : undefined
  const signal =
    init?.signal ?? (typeof input !== 'string' ? input.signal : undefined)
  const credentials = init?.credentials ?? (isNative ? 'omit' : 'include')

  const fetchInit = {
    method,
    headers,
    body,
    credentials,
    signal,
    mode: init?.mode,
    cache: init?.cache,
    redirect: init?.redirect,
    referrer: init?.referrer,
  }
  Object.keys(fetchInit).forEach((key) => {
    if (fetchInit[key] === undefined) delete fetchInit[key]
  })

  if (!nativeFetch) {
    throw new MobileClientError('当前环境不支持网络请求', { code: 'NOT_SUPPORTED' })
  }

  let res
  try {
    res = await nativeFetch(url, fetchInit)
  } catch (cause) {
    throw new MobileClientError('网络请求失败，请检查网络连接', {
      code: 'NETWORK_ERROR',
      cause,
    })
  }

  if (res.status === 401 && !url.includes('/api/auth/login')) {
    if (typeof window !== 'undefined' && typeof window.dispatchEvent === 'function') {
      window.dispatchEvent(
        new CustomEvent('prism:unauthorized', {
          detail: { status: 401, url },
        }),
      )
    }
  }

  return res
}

// ---------------------------------------------------------------------------
// 认证流程
// ---------------------------------------------------------------------------

/**
 * 登录。只有登录成功后才保存服务器地址；不持久化用户名 / 密码 / 令牌。
 *
 * @param {{serverUrl:string, username:string, password:string, remember?:boolean}} params
 * @returns {Promise<{serverUrl:string, data:unknown}>}
 * @throws {MobileClientError}
 */
export async function login({ serverUrl, username, password, remember = true } = {}) {
  if (!username || !password) {
    throw new MobileClientError('用户名和密码不能为空', { code: 'INVALID_INPUT' })
  }
  const base = normalizeServerUrl(serverUrl)

  let res
  try {
    res = await apiFetch(
      '/api/auth/login',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password, remember }),
      },
      base,
    )
  } catch (cause) {
    if (cause instanceof MobileClientError) throw cause
    throw new MobileClientError('登录请求失败，请检查网络连接', {
      code: 'NETWORK_ERROR',
      cause,
    })
  }

  if (!res.ok) {
    const detail = await readErrorDetail(res)
    throw new MobileClientError(detail || '登录失败，请检查用户名和密码', {
      code: res.status === 401 ? 'AUTH_FAILED' : 'HTTP_ERROR',
      status: res.status,
    })
  }

  const data = await readJsonSafe(res)
  await saveServerUrl(base)
  return { serverUrl: base, data }
}

/**
 * 恢复会话：GET /api/auth/me。非 ok 抛出带 status 的错误。
 *
 * @param {string} [serverUrl] 显式服务器地址，缺省使用已保存地址
 * @returns {Promise<unknown>} /api/auth/me 返回的 JSON
 * @throws {MobileClientError}
 */
export async function resumeSession(serverUrl) {
  const base = serverUrl ? normalizeServerUrl(serverUrl) : await getSavedServerUrl()
  if (!base) {
    throw new MobileClientError('尚未配置服务器地址', { code: 'SERVER_NOT_CONFIGURED' })
  }
  const res = await apiFetch('/api/auth/me', {}, base)
  if (!res.ok) {
    const detail = await readErrorDetail(res)
    throw new MobileClientError(detail || '会话已过期或未登录', {
      code: 'HTTP_ERROR',
      status: res.status,
    })
  }
  return res.json()
}

/**
 * 清理指定服务器 Cookie；按 URL 清理失败时回退到清空全部 Cookie。
 * 两级都失败时抛出 MobileClientError，不得静默宣称清理成功。
 *
 * @param {string} base
 * @throws {MobileClientError} code=COOKIE_CLEAR_FAILED
 */
async function clearStoredCookies(base) {
  try {
    await CapacitorCookies.clearCookies({ url: base })
  } catch (firstCause) {
    try {
      await CapacitorCookies.clearAllCookies()
    } catch (secondCause) {
      throw new MobileClientError('本地 Cookie 清理失败，请重新登录', {
        code: 'COOKIE_CLEAR_FAILED',
        cause: secondCause || firstCause,
      })
    }
  }
}

/**
 * 登出：尽力 POST /api/auth/logout，随后清理该服务器 Cookie；
 * 不清除已保存的服务器地址偏好。Cookie 清理失败会抛错。
 *
 * @param {string} [serverUrl]
 * @throws {MobileClientError}
 */
export async function logout(serverUrl) {
  const base = serverUrl ? normalizeServerUrl(serverUrl) : await getSavedServerUrl()
  if (!base) return
  try {
    await apiFetch('/api/auth/logout', { method: 'POST' }, base)
  } catch {
    /* 登出请求尽力而为，网络失败不阻断本地清理 */
  }
  await clearStoredCookies(base)
}

/**
 * 忘记服务器：清理该服务器 Cookie 与已保存地址偏好。
 * 无论 Cookie 清理结果如何，都会尝试移除服务器偏好；Cookie 彻底清理失败时抛错。
 */
export async function forgetServer() {
  const saved = await getSavedServerUrl()
  let cookieError = null
  if (saved) {
    try {
      await clearStoredCookies(saved)
    } catch (error) {
      cookieError = error
    }
  }
  await Preferences.remove({ key: SERVER_URL_KEY })
  savedUrlCache = null
  savedUrlLoaded = true
  if (cookieError) throw cookieError
}

// ---------------------------------------------------------------------------
// 连接快照与生命周期
// ---------------------------------------------------------------------------

const onlineRef = { current: true }

/**
 * 当前连接快照。异步读取已保存服务器地址，避免启动时内存缓存尚未加载导致丢失。
 * @returns {Promise<{isNative:boolean, serverUrl:string|null, online:boolean}>}
 */
export async function getConnectionSnapshot() {
  const serverUrl = await getSavedServerUrl()
  return {
    isNative,
    serverUrl,
    online: onlineRef.current,
  }
}

/**
 * 初始化移动端：注册 App resume 与网络变化监听；首帧后隐藏 SplashScreen。
 *
 * @param {{onResume?:()=>void, onNetworkChange?:(status:{connected:boolean})=>void}} [callbacks]
 * @returns {Promise<()=>Promise<void>>} 异步 cleanup，调用后移除全部监听
 */
export async function initializeMobile({ onResume, onNetworkChange } = {}) {
  const handles = []

  if (isNative) {
    try {
      handles.push(
        await App.addListener('resume', () => {
          if (typeof onResume === 'function') onResume()
        }),
      )
    } catch {
      /* ignore */
    }
    try {
      handles.push(
        await Network.addListener('networkStatusChange', (status) => {
          onlineRef.current = Boolean(status?.connected)
          if (typeof onNetworkChange === 'function') onNetworkChange(status)
        }),
      )
    } catch {
      /* ignore */
    }
    try {
      const status = await Network.getStatus()
      onlineRef.current = Boolean(status?.connected)
    } catch {
      /* ignore */
    }
    try {
      if (typeof requestAnimationFrame === 'function') {
        requestAnimationFrame(() => {
          SplashScreen.hide({ fadeOutDuration: 200 }).catch(() => {})
        })
      } else {
        SplashScreen.hide({ fadeOutDuration: 200 }).catch(() => {})
      }
    } catch {
      /* ignore */
    }
  } else {
    onlineRef.current = true
  }

  return async () => {
    await Promise.all(
      handles.map((handle) => (handle && typeof handle.remove === 'function' ? handle.remove() : undefined)),
    )
  }
}

// ---------------------------------------------------------------------------
// 设备能力封装
// ---------------------------------------------------------------------------

const PrismSystemBars =
  typeof Capacitor?.registerPlugin === 'function'
    ? Capacitor.registerPlugin('PrismSystemBars')
    : Capacitor?.Plugins?.PrismSystemBars ?? null

/**
 * 设置状态栏与底部导航栏主题及背景色（兼容 Android 14–16 边到边模式）。
 * @param {'dark'|'light'|'system'} mode dark=深色背景（浅色图标），light=浅色背景（深色图标）
 * @param {string|null} [backgroundColor=null]
 */
export async function setStatusBarTheme(mode, backgroundColor = null) {
  if (!isNative) return
  try {
    if (PrismSystemBars && typeof PrismSystemBars.setAppearance === 'function' && backgroundColor) {
      await PrismSystemBars.setAppearance({
        backgroundColor,
        isLight: mode === 'light',
      })
    }
  } catch {
    /* ignore */
  }
  try {
    if (mode === 'dark') {
      await StatusBar.setStyle({ style: Style.Dark })
    } else if (mode === 'light') {
      await StatusBar.setStyle({ style: Style.Light })
    }
    // system：由系统主题决定，原生不做强制切换
  } catch {
    /* ignore */
  }
}

/**
 * 复制文本到剪贴板。
 * @param {string} text
 */
export async function copyText(text) {
  const value = String(text ?? '')
  if (isNative) {
    await Clipboard.write({ string: value })
  } else if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(value)
  } else {
    throw new MobileClientError('当前环境不支持复制', { code: 'NOT_SUPPORTED' })
  }
}

function validateExternalUrl(value) {
  let raw = String(value ?? '').trim()
  if (!raw) {
    throw new MobileClientError('链接不能为空', { code: 'INVALID_URL' })
  }
  if (!isAbsoluteUrl(raw)) raw = `https://${raw}`
  let url
  try {
    url = new URL(raw)
  } catch {
    throw new MobileClientError('链接格式不正确', { code: 'INVALID_URL' })
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') {
    throw new MobileClientError('仅允许打开 http/https 链接', { code: 'INVALID_URL' })
  }
  return url.toString()
}

/**
 * 在外置浏览器打开链接，仅允许 http/https。
 * @param {string} url
 */
export async function openExternal(url) {
  const validated = validateExternalUrl(url)
  if (isNative) {
    await Browser.open({ url: validated })
  } else if (typeof window !== 'undefined') {
    window.open(validated, '_blank', 'noopener')
  }
}

// ---------------------------------------------------------------------------
// 附件下载与分享
// ---------------------------------------------------------------------------

function sanitizeFilename(filename) {
  if (!filename) return ''
  const MAX_LEN = 120
  const cleaned = String(filename)
    .split(/[\\/]/)
    .pop()
    // 控制字符、Android 不友好文件名字符替换为下划线
    .replace(/[\x00-\x1f\x7f:*?"<>|\\]/g, '_')
    .replace(/\s+/g, ' ')
    .trim()
  if (!cleaned) return ''
  if (cleaned.length <= MAX_LEN) return cleaned
  const dot = cleaned.lastIndexOf('.')
  if (dot > 0) {
    const ext = cleaned.slice(dot)
    const base = cleaned.slice(0, dot)
    return `${base.slice(0, Math.max(1, MAX_LEN - ext.length))}${ext}`
  }
  return cleaned.slice(0, MAX_LEN)
}

/**
 * 下载附件并分享。
 * - 原生：FileTransfer 下载到缓存目录，再通过 Share 分享文件 URI；
 * - Web：fetch 读取为 Blob，优先系统分享，否则触发浏览器下载；
 * - 鉴权沿用原生 Cookie（CapacitorHttp 补丁），Web 端携带 credentials=include。
 *
 * @param {{path:string, filename?:string, mimeType?:string}} attachment
 * @returns {Promise<{uri:string, filename:string}>}
 * @throws {MobileClientError} code=DOWNLOAD_FAILED / SHARE_FAILED
 */
export async function downloadAndShareAttachment({ path, filename, mimeType } = {}) {
  if (!path) {
    throw new MobileClientError('附件地址不能为空', { code: 'INVALID_INPUT' })
  }
  const safeName = sanitizeFilename(filename) || 'attachment'
  const base = await getSavedServerUrl()
  const url = resolveAbsoluteUrl(path, base)

  if (isNative) {
    let localUri
    try {
      // FileTransfer 需要完整文件 URI：先经 Filesystem 解析缓存目录下的完整 URI，
      // 再把同一 URI 同时用于下载落盘与系统分享。
      const fileName = `prism-${Date.now()}-${safeName}`
      const uriResult = await Filesystem.getUri({
        path: fileName,
        directory: Directory.Cache,
      })
      localUri = uriResult.uri
      await FileTransfer.downloadFile({
        url,
        path: localUri,
        headers: {
          [REQUESTED_WITH_HEADER]: REQUESTED_WITH_VALUE,
          ...(mimeType ? { Accept: mimeType } : {}),
        },
      })
    } catch (cause) {
      throw new MobileClientError('附件下载失败，请稍后重试', {
        code: 'DOWNLOAD_FAILED',
        cause,
      })
    }
    try {
      await Share.share({ title: safeName, text: safeName, files: [localUri] })
    } catch (cause) {
      throw new MobileClientError('分享附件失败', { code: 'SHARE_FAILED', cause })
    }
    return { uri: localUri, filename: safeName }
  }

  // Web 端：fetch Blob 下载
  let blob
  try {
    if (!nativeFetch) {
      throw new MobileClientError('当前环境不支持下载', { code: 'NOT_SUPPORTED' })
    }
    const res = await nativeFetch(url, {
      credentials: 'include',
      headers: { [REQUESTED_WITH_HEADER]: REQUESTED_WITH_VALUE },
    })
    if (!res.ok) {
      throw new MobileClientError('附件下载失败', {
        code: 'DOWNLOAD_FAILED',
        status: res.status,
      })
    }
    blob = await res.blob()
  } catch (cause) {
    if (cause instanceof MobileClientError) throw cause
    throw new MobileClientError('附件下载失败，请稍后重试', {
      code: 'DOWNLOAD_FAILED',
      cause,
    })
  }

  const objectUrl = URL.createObjectURL(blob)
  try {
    if (typeof navigator !== 'undefined' && typeof navigator.share === 'function') {
      const file = new File([blob], safeName, { type: mimeType || blob.type })
      await navigator.share({ title: safeName, files: [file] })
    } else {
      const anchor = document.createElement('a')
      anchor.href = objectUrl
      anchor.download = safeName
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
    }
  } catch (cause) {
    throw new MobileClientError('分享附件失败', { code: 'SHARE_FAILED', cause })
  }
  return { uri: objectUrl, filename: safeName }
}
