// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach } from 'vitest'

// ---------------------------------------------------------------------------
// Capacitor 插件 mock（原生平台：isNativePlatform = true）
// ---------------------------------------------------------------------------

const preferencesStore = new Map()

vi.mock('@capacitor/core', () => ({
  Capacitor: { isNativePlatform: vi.fn(() => true) },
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
  Filesystem: { getUri: vi.fn(async () => ({ uri: 'file:///data/cache/prism-attachment.bin' })) },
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

globalThis.fetch = vi.fn()
const mc = await import('./mobileClient.js')
const { Filesystem } = await import('@capacitor/filesystem')
const { FileTransfer } = await import('@capacitor/file-transfer')
const { Share } = await import('@capacitor/share')

beforeEach(() => {
  preferencesStore.clear()
  vi.clearAllMocks()
})

describe('原生（Android）附件下载与分享', () => {
  it('快照标记 isNative=true', async () => {
    const snapshot = await mc.getConnectionSnapshot()
    expect(snapshot.isNative).toBe(true)
  })

  it('使用 getUri 解析的完整 URI 落盘，并把同一 URI 交给系统分享', async () => {
    await mc.saveServerUrl('https://mail.example.com')
    Filesystem.getUri.mockResolvedValueOnce({
      uri: 'file:///data/cache/prism-1700000000000-report.pdf',
    })

    const result = await mc.downloadAndShareAttachment({
      path: '/api/attachments/123',
      filename: 'report.pdf',
      mimeType: 'application/pdf',
    })

    // 先解析缓存目录下的完整 URI
    expect(Filesystem.getUri).toHaveBeenCalledTimes(1)
    expect(Filesystem.getUri).toHaveBeenCalledWith({
      path: expect.stringMatching(/^prism-\d+-report\.pdf$/),
      directory: 'CACHE',
    })

    // 下载落盘使用同一完整 URI
    expect(FileTransfer.downloadFile).toHaveBeenCalledTimes(1)
    const downloadOptions = FileTransfer.downloadFile.mock.calls[0][0]
    expect(downloadOptions.url).toBe('https://mail.example.com/api/attachments/123')
    expect(downloadOptions.path).toBe('file:///data/cache/prism-1700000000000-report.pdf')
    expect(downloadOptions.headers['X-Requested-With']).toBe('PrismMail')
    expect(downloadOptions.headers.Accept).toBe('application/pdf')

    // 系统分享使用同一 URI
    expect(Share.share).toHaveBeenCalledTimes(1)
    const shareOptions = Share.share.mock.calls[0][0]
    expect(shareOptions.files).toEqual(['file:///data/cache/prism-1700000000000-report.pdf'])
    expect(result.uri).toBe('file:///data/cache/prism-1700000000000-report.pdf')
    expect(result.filename).toBe('report.pdf')
  })

  it('清洗文件名中的控制字符与 Android 不友好字符', async () => {
    await mc.saveServerUrl('https://mail.example.com')
    Filesystem.getUri.mockResolvedValueOnce({
      uri: 'file:///data/cache/prism-1700000000000-clean.bin',
    })

    const result = await mc.downloadAndShareAttachment({
      path: '/api/attachments/124',
      // 含路径分隔符、通配符、引号、尖括号与控制字符
      filename: 'bad/name*?"<>_\x01file.bin',
    })

    const downloadOptions = FileTransfer.downloadFile.mock.calls[0][0]
    expect(downloadOptions.path).toBe('file:///data/cache/prism-1700000000000-clean.bin')
    expect(result.filename).not.toMatch(/[*?"<>|\\/\x00-\x1f]/)
    expect(result.filename).toMatch(/\.bin$/)
  })
})
