// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, beforeAll, afterEach } from 'vitest'

// ---------------------------------------------------------------------------
// Capacitor 插件 mock
// ---------------------------------------------------------------------------

const preferencesStore = new Map()

vi.mock('@capacitor/core', () => ({
  Capacitor: { isNativePlatform: vi.fn(() => false) },
  CapacitorCookies: {
    clearCookies: vi.fn(async () => {}),
    clearAllCookies: vi.fn(async () => {}),
  },
}))

vi.mock('@capacitor/app', () => ({
  App: { addListener: vi.fn(async () => ({ remove: vi.fn() })) },
}))

vi.mock('@capacitor/browser', () => ({
  Browser: { open: vi.fn(async () => {}) },
}))

vi.mock('@capacitor/clipboard', () => ({
  Clipboard: { write: vi.fn(async () => {}) },
}))

vi.mock('@capacitor/filesystem', () => ({
  Directory: { Cache: 'CACHE' },
  Filesystem: { getUri: vi.fn(async () => ({ uri: 'file://cache/attachment.pdf' })) },
}))

vi.mock('@capacitor/file-transfer', () => ({
  FileTransfer: { downloadFile: vi.fn(async () => ({})) },
}))

vi.mock('@capacitor/network', () => ({
  Network: {
    getStatus: vi.fn(async () => ({ connected: true })),
    addListener: vi.fn(async () => ({ remove: vi.fn() })),
  },
}))

vi.mock('@capacitor/preferences', () => ({
  Preferences: {
    get: vi.fn(async ({ key }) => ({
      value: preferencesStore.has(key) ? preferencesStore.get(key) : null,
    })),
    set: vi.fn(async ({ key, value }) => {
      preferencesStore.set(key, value)
    }),
    remove: vi.fn(async ({ key }) => {
      preferencesStore.delete(key)
    }),
  },
}))

vi.mock('@capacitor/share', () => ({
  Share: { share: vi.fn(async () => {}) },
}))

vi.mock('@capacitor/splash-screen', () => ({
  SplashScreen: { hide: vi.fn(async () => {}) },
}))

vi.mock('@capacitor/status-bar', () => ({
  StatusBar: { setStyle: vi.fn(async () => {}) },
  Style: { Dark: 'DARK', Light: 'LIGHT' },
}))

// ---------------------------------------------------------------------------
// 安装 fetch mock（模块初始化时捕获原始 fetch，需在 import 前替换）
// ---------------------------------------------------------------------------

const fetchMock = vi.fn()
globalThis.fetch = fetchMock

const mc = await import('./mobileClient.js')
const { MobileClientError } = mc

function jsonResponse(payload, status = 200) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

afterEach(() => vi.restoreAllMocks())

beforeEach(async () => {
  preferencesStore.clear()
  fetchMock.mockReset()
  vi.clearAllMocks()
  // 清空模块内的服务器地址内存缓存，保证用例隔离
  await mc.forgetServer()
  URL.createObjectURL = vi.fn(() => 'blob:mock-object-url')
  URL.revokeObjectURL = vi.fn()
})

// ---------------------------------------------------------------------------
// URL 规范化
// ---------------------------------------------------------------------------

describe('normalizeServerUrl', () => {
  it('缺省协议补 https，去除尾斜杠与多余空白', () => {
    expect(mc.normalizeServerUrl('mail.example.com')).toBe('https://mail.example.com')
    expect(mc.normalizeServerUrl('https://example.com/')).toBe('https://example.com')
    expect(mc.normalizeServerUrl('  http://example.com:8080/  ')).toBe('http://example.com:8080')
    expect(mc.normalizeServerUrl('http://127.0.0.1:8000/')).toBe('http://127.0.0.1:8000')
  })

  it('拒绝用户名 / 密码', () => {
    expect(() => mc.normalizeServerUrl('https://user:pass@example.com')).toThrow(MobileClientError)
    expect(() => mc.normalizeServerUrl('https://user@example.com')).toThrow(MobileClientError)
  })

  it('拒绝 query / hash', () => {
    expect(() => mc.normalizeServerUrl('https://example.com?x=1')).toThrow(MobileClientError)
    expect(() => mc.normalizeServerUrl('https://example.com#frag')).toThrow(MobileClientError)
  })

  it('拒绝非根路径', () => {
    expect(() => mc.normalizeServerUrl('https://example.com/api')).toThrow(MobileClientError)
    expect(() => mc.normalizeServerUrl('https://example.com/admin/')).toThrow(MobileClientError)
  })

  it('拒绝非 http/https 协议与空值', () => {
    expect(() => mc.normalizeServerUrl('ftp://example.com')).toThrow(MobileClientError)
    expect(() => mc.normalizeServerUrl('')).toThrow(MobileClientError)
    expect(() => mc.normalizeServerUrl(null)).toThrow(MobileClientError)
  })
})

// ---------------------------------------------------------------------------
// API 地址解析与请求头
// ---------------------------------------------------------------------------

describe('apiFetch 地址解析与请求头', () => {
  it('相对路径解析到已保存服务器，并补充统一请求头', async () => {
    await mc.saveServerUrl('https://mail.example.com')
    fetchMock.mockResolvedValue(jsonResponse({ ok: true }))

    await mc.apiFetch('/api/auth/me')

    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('https://mail.example.com/api/auth/me')
    expect(init.method).toBe('GET')
    expect(init.credentials).toBe('include')
    expect(init.headers.get('X-Requested-With')).toBe('PrismMail')
  })

  it('保留 method / body / signal，绝对地址原样转发', async () => {
    await mc.saveServerUrl('https://mail.example.com')
    fetchMock.mockResolvedValue(jsonResponse({ ok: true }))
    const controller = new AbortController()

    await mc.apiFetch('/api/mails', {
      method: 'POST',
      body: '{"draft":true}',
      signal: controller.signal,
    })

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('https://mail.example.com/api/mails')
    expect(init.method).toBe('POST')
    expect(init.body).toBe('{"draft":true}')
    expect(init.signal).toBe(controller.signal)

    fetchMock.mockClear()
    await mc.apiFetch('https://other.example.com/api/ping')
    expect(fetchMock.mock.calls[0][0]).toBe('https://other.example.com/api/ping')
  })

  it('未配置服务器时抛出 SERVER_NOT_CONFIGURED', async () => {
    await expect(mc.apiFetch('/api/auth/me')).rejects.toMatchObject({
      code: 'SERVER_NOT_CONFIGURED',
    })
  })
})

// ---------------------------------------------------------------------------
// 登录成功才保存服务器
// ---------------------------------------------------------------------------

describe('login', () => {
  it('登录成功后才保存服务器地址，并返回 {serverUrl, data}', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ status: 'ok', redirect: '/v2/' }))

    const result = await mc.login({
      serverUrl: 'https://mail.example.com/',
      username: 'owner',
      password: 'secret',
      remember: true,
    })

    expect(result.serverUrl).toBe('https://mail.example.com')
    expect(result.data).toEqual({ status: 'ok', redirect: '/v2/' })
    expect(preferencesStore.get('prism_mobile_server_url')).toBe('https://mail.example.com')

    // 登录请求体携带凭据，但凭据不进入持久化
    const [, init] = fetchMock.mock.calls[0]
    const body = JSON.parse(init.body)
    expect(body.username).toBe('owner')
    expect(body.password).toBe('secret')
    expect([...preferencesStore.values()]).not.toContain('secret')
  })

  it('登录失败不保存服务器地址', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ detail: '用户名或密码不正确' }, 401))

    await expect(
      mc.login({ serverUrl: 'https://mail.example.com', username: 'owner', password: 'bad' }),
    ).rejects.toMatchObject({ code: 'AUTH_FAILED', status: 401 })

    expect(preferencesStore.has('prism_mobile_server_url')).toBe(false)
  })

  it('网络失败不保存服务器地址', async () => {
    fetchMock.mockRejectedValue(new Error('network down'))

    await expect(
      mc.login({ serverUrl: 'https://mail.example.com', username: 'owner', password: 'x' }),
    ).rejects.toMatchObject({ code: 'NETWORK_ERROR' })

    expect(preferencesStore.has('prism_mobile_server_url')).toBe(false)
  })
})

// ---------------------------------------------------------------------------
// 401 事件派发
// ---------------------------------------------------------------------------

describe('401 事件', () => {
  it('非登录 API 401 派发 prism:unauthorized 事件', async () => {
    await mc.saveServerUrl('https://mail.example.com')
    fetchMock.mockResolvedValue(new Response('Unauthorized', { status: 401 }))

    const listener = vi.fn()
    window.addEventListener('prism:unauthorized', listener)

    await mc.apiFetch('/api/auth/me')

    expect(listener).toHaveBeenCalledTimes(1)
    const event = listener.mock.calls[0][0]
    expect(event.detail.status).toBe(401)
    expect(event.detail.url).toBe('https://mail.example.com/api/auth/me')
    window.removeEventListener('prism:unauthorized', listener)
  })

  it('登录接口 401 不派发 unauthorized 事件', async () => {
    await mc.saveServerUrl('https://mail.example.com')
    fetchMock.mockResolvedValue(new Response('Unauthorized', { status: 401 }))

    const listener = vi.fn()
    window.addEventListener('prism:unauthorized', listener)

    await mc.apiFetch('/api/auth/login', { method: 'POST' })

    expect(listener).not.toHaveBeenCalled()
    window.removeEventListener('prism:unauthorized', listener)
  })
})

// ---------------------------------------------------------------------------
// logout 清理 Cookie，保留服务器地址偏好
// ---------------------------------------------------------------------------

describe('logout', () => {
  it('登出后清理该服务器 Cookie，且不删除已保存地址偏好', async () => {
    const { CapacitorCookies } = await import('@capacitor/core')
    await mc.saveServerUrl('https://mail.example.com')
    fetchMock.mockResolvedValue(jsonResponse({ status: 'logged_out' }))

    await mc.logout()

    expect(CapacitorCookies.clearCookies).toHaveBeenCalledWith({ url: 'https://mail.example.com' })
    expect(CapacitorCookies.clearAllCookies).not.toHaveBeenCalled()
    expect(preferencesStore.get('prism_mobile_server_url')).toBe('https://mail.example.com')
  })

  it('按 URL 清理失败时回退到清空全部 Cookie', async () => {
    const { CapacitorCookies } = await import('@capacitor/core')
    await mc.saveServerUrl('https://mail.example.com')
    fetchMock.mockResolvedValue(jsonResponse({ status: 'logged_out' }))
    CapacitorCookies.clearCookies.mockRejectedValueOnce(new Error('clear by url failed'))

    await mc.logout()

    expect(CapacitorCookies.clearCookies).toHaveBeenCalledWith({ url: 'https://mail.example.com' })
    expect(CapacitorCookies.clearAllCookies).toHaveBeenCalledTimes(1)
  })

  it('两级 Cookie 清理都失败时抛出 COOKIE_CLEAR_FAILED', async () => {
    const { CapacitorCookies } = await import('@capacitor/core')
    await mc.saveServerUrl('https://mail.example.com')
    fetchMock.mockResolvedValue(jsonResponse({ status: 'logged_out' }))
    CapacitorCookies.clearCookies.mockRejectedValueOnce(new Error('url failed'))
    CapacitorCookies.clearAllCookies.mockRejectedValueOnce(new Error('all failed'))

    await expect(mc.logout()).rejects.toMatchObject({ code: 'COOKIE_CLEAR_FAILED' })
  })
})

describe('forgetServer', () => {
  it('同时清理 Cookie 与已保存地址', async () => {
    const { CapacitorCookies } = await import('@capacitor/core')
    await mc.saveServerUrl('https://mail.example.com')

    await mc.forgetServer()

    expect(CapacitorCookies.clearCookies).toHaveBeenCalledWith({ url: 'https://mail.example.com' })
    expect(preferencesStore.has('prism_mobile_server_url')).toBe(false)
  })

  it('Cookie 清理失败仍移除服务器偏好，并抛错', async () => {
    const { CapacitorCookies } = await import('@capacitor/core')
    await mc.saveServerUrl('https://mail.example.com')
    CapacitorCookies.clearCookies.mockRejectedValueOnce(new Error('url failed'))
    CapacitorCookies.clearAllCookies.mockRejectedValueOnce(new Error('all failed'))

    await expect(mc.forgetServer()).rejects.toMatchObject({ code: 'COOKIE_CLEAR_FAILED' })
    // 无论 Cookie 结果如何，服务器偏好都已移除
    expect(preferencesStore.has('prism_mobile_server_url')).toBe(false)
  })
})

// ---------------------------------------------------------------------------
// 会话恢复
// ---------------------------------------------------------------------------

describe('resumeSession', () => {
  it('非 ok 响应抛出带 status 的错误', async () => {
    await mc.saveServerUrl('https://mail.example.com')
    fetchMock.mockResolvedValue(new Response('Forbidden', { status: 403 }))

    await expect(mc.resumeSession()).rejects.toMatchObject({ code: 'HTTP_ERROR', status: 403 })
  })

  it('成功时返回 /api/auth/me 的 JSON', async () => {
    await mc.saveServerUrl('https://mail.example.com')
    fetchMock.mockResolvedValue(jsonResponse({ username: 'owner', role: 'admin' }))

    const me = await mc.resumeSession()
    expect(me).toEqual({ username: 'owner', role: 'admin' })
  })
})

// ---------------------------------------------------------------------------
// 附件下载与分享参数
// ---------------------------------------------------------------------------

describe('downloadAndShareAttachment', () => {
  it('解析附件地址、携带鉴权请求头，并清洗文件名', async () => {
    await mc.saveServerUrl('https://mail.example.com')
    const download = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    const blob = new Blob(['pdf-bytes'], { type: 'application/pdf' })
    fetchMock.mockResolvedValue(new Response(blob, { status: 200 }))

    const result = await mc.downloadAndShareAttachment({
      path: '/api/attachments/123',
      filename: '  report final.pdf ',
      mimeType: 'application/pdf',
    })

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('https://mail.example.com/api/attachments/123')
    expect(init.credentials).toBe('include')
    expect(init.headers['X-Requested-With']).toBe('PrismMail')
    expect(result.filename).toBe('report final.pdf')
    expect(download).toHaveBeenCalledOnce()
    expect(download.mock.instances[0].download).toBe(result.filename)
  })

  it('缺少附件路径抛出 INVALID_INPUT', async () => {
    await expect(mc.downloadAndShareAttachment({})).rejects.toMatchObject({
      code: 'INVALID_INPUT',
    })
  })

  it('下载失败抛出 DOWNLOAD_FAILED', async () => {
    await mc.saveServerUrl('https://mail.example.com')
    fetchMock.mockResolvedValue(new Response('NotFound', { status: 404 }))

    await expect(
      mc.downloadAndShareAttachment({ path: '/api/attachments/1' }),
    ).rejects.toMatchObject({ code: 'DOWNLOAD_FAILED', status: 404 })
  })
})

// ---------------------------------------------------------------------------
// 外链与连接快照
// ---------------------------------------------------------------------------

describe('openExternal 与快照', () => {
  it('仅允许 http/https 外链', async () => {
    const open = vi.spyOn(window, 'open').mockReturnValue(null)
    await expect(mc.openExternal('ftp://example.com')).rejects.toMatchObject({
      code: 'INVALID_URL',
    })
    await expect(mc.openExternal('')).rejects.toThrow(MobileClientError)
    expect(open).not.toHaveBeenCalled()
    await expect(mc.openExternal('https://example.com')).resolves.toBeUndefined()
    expect(open).toHaveBeenCalledExactlyOnceWith('https://example.com/', '_blank', 'noopener')
  })

  it('getConnectionSnapshot 返回当前连接状态', async () => {
    await mc.saveServerUrl('https://mail.example.com')
    const snapshot = await mc.getConnectionSnapshot()
    expect(snapshot).toEqual({
      isNative: false,
      serverUrl: 'https://mail.example.com',
      online: true,
    })
  })

  it('initializeMobile 返回可调用的 cleanup', async () => {
    const cleanup = await mc.initializeMobile({ onResume: vi.fn() })
    expect(typeof cleanup).toBe('function')
    await cleanup()
  })
})
