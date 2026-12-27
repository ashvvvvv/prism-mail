import { afterAll, afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createApp, nextTick } from 'vue'
import { createPinia, setActivePinia } from 'pinia'
import { useMailStore } from '../stores/mail'
import { copyText } from '../services/mobileClient'
import MailStream from './MailStream.vue'
import ComposeSheet from './ComposeSheet.vue'
import SettingsSheet from './SettingsSheet.vue'

// The store reads saved appearance settings at initialization. Node 26 can expose
// an unavailable native localStorage even with the jsdom test environment.
vi.hoisted(() => vi.stubGlobal('localStorage', { getItem: () => null, setItem: vi.fn() }))
vi.mock('../services/mobileClient', () => ({
  copyText: vi.fn().mockResolvedValue(undefined),
  getConnectionSnapshot: async () => ({ serverUrl: 'https://mail.example.org', online: true })
}))
vi.mock('@capacitor/network', () => ({ Network: { addListener: vi.fn() } }))

let pinia, store, root, app
const mailbox = { id: 17, address: 'demo@example.org' }
const mail = { id: 11, sender: 'Test <sender@example.com>', subject: '验证码 421903', is_read: false }
const page = (items, total = items.length) => ({ ok: true, json: async () => ({ items, total }) })
function mount(component) {
  app = createApp(component)
  return app.use(pinia).mount(root)
}
function input(selector, value) {
  const field = root.querySelector(selector)
  field.value = value
  field.dispatchEvent(new Event('input', { bubbles: true }))
}

beforeEach(() => {
  vi.clearAllMocks()
  pinia = createPinia()
  setActivePinia(pinia)
  store = useMailStore()
  store.domains = [{ id: 1, name: 'example.org', mailboxes: [mailbox] }]
  root = document.createElement('div')
  document.body.appendChild(root)
  vi.stubGlobal('innerWidth', 360)
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(page([])))
})

afterEach(() => {
  app?.unmount()
  app = null
  root.remove()
})
afterAll(() => vi.unstubAllGlobals())

describe('mobile appearance and MCP', () => {
  it('adopts the saved mail theme without posting a default and copies just the public address', async () => {
    const resource = 'https://mail.example.org/mcp'
    fetch.mockResolvedValueOnce({ ok: true, json: async () => ({
      ui_edition: 'editorial', variants: { color_mode: 'dark' },
      mcp_oauth_resource: resource, gemini_send_available: true, api_key_masked: '••••'
    }) })
    mount(SettingsSheet)
    store.isSettingsOpen = true
    await vi.waitFor(() => expect(root.querySelector('#mobile-mcp')).not.toBeNull())
    expect(store.theme).toBe('espresso')
    expect(root.textContent).toContain('Gemini 直发')
    root.querySelector('[aria-label="复制 MCP 地址"]').click()
    expect(copyText).toHaveBeenCalledExactlyOnceWith(resource)
    expect(fetch).toHaveBeenCalledTimes(1)
    expect(fetch).toHaveBeenCalledWith('/api/auth/me', { cache: 'no-store' })
    store.authMe.gemini_send_available = false
    await nextTick()
    expect(root.textContent).not.toContain('Gemini 直发')
  })

  it('omits MCP on older servers or when given a credential-bearing address', async () => {
    mount(SettingsSheet)
    store.isSettingsOpen = true
    await vi.waitFor(() => expect(store.authLoaded).toBe(true))
    for (const value of [null, 'https://user@example.org/mcp', 'https://example.org/mcp?key=example', 'http://example.org/mcp']) {
      store.authMe = { mcp_oauth_resource: value }
      await nextTick()
      expect(root.querySelector('#mobile-mcp')).toBeNull()
    }
    expect(copyText).not.toHaveBeenCalled()
  })
})

describe('mobile inbox', () => {
  it('keeps the active mailbox and search when changing folders', async () => {
    store.selectedMailboxId = mailbox.id
    store.searchQuery = 'project'
    store.isMailActionsOpen = true
    mount(MailStream)
    const star = Array.from(root.querySelectorAll('nav button')).find(el => el.textContent.trim() === '星标')
    star.click()
    await nextTick()
    const url = new URL(fetch.mock.calls[0][0], 'https://mail.example.org')
    expect(Object.fromEntries(url.searchParams)).toMatchObject({ folder: 'starred', mailbox_id: '17', search: 'project' })
    expect(star.getAttribute('aria-current')).toBe('page')
    expect(store.isMailActionsOpen).toBe(false)
  })

  it('keeps the compose action out of read-only accounts and separates copying from opening', async () => {
    store.mails = [mail]
    store.totalMails = 1
    mount(MailStream)
    expect(root.querySelector('.write')).toBeNull()
    expect(root.querySelector('#bulk-actions')).toBeNull()
    root.querySelector('.otp').click()
    expect(copyText).toHaveBeenCalledWith('421903')
    expect(store.selectedMail).toBeNull()
    expect(fetch).not.toHaveBeenCalled()
    store.capabilities.can_send = true
    await nextTick()
    root.querySelector('.write').click()
    expect(store.isComposeOpen).toBe(true)
  })

  it('does not replace a newer folder with a slow inbox result', async () => {
    let finish
    fetch.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    const old = store.fetchMails()
    fetch.mockResolvedValueOnce(page([{ id: 22 }]))
    await store.selectFolder('sent')
    finish(page([mail]))
    await old
    expect(store.mails.map(m => m.id)).toEqual([22])
    expect(store.isLoadingMails).toBe(false)
  })

  it('pages within a scope, deduplicates rows and preserves the list on failure', async () => {
    fetch.mockResolvedValueOnce(page([mail], 3))
    await store.fetchMails()
    fetch.mockResolvedValueOnce(page([mail, { id: 12 }, { id: 12 }], 3))
    await store.fetchMails(false, true)
    expect(fetch.mock.calls[1][0]).toContain('offset=1')
    expect(store.mails.map(m => m.id)).toEqual([11, 12])
    fetch.mockRejectedValueOnce(new Error('offline'))
    await store.fetchMails(false, true)
    expect(store.mailListError).toEqual({ forceSync: false, append: true })
    expect(store.mails).toHaveLength(2)
    await store.selectFolder('drafts')
    expect(store.mails).toEqual([])
    expect(store.mailListError).toBeNull()
  })

  it('retries a failed refresh from the beginning even if more pages are available', async () => {
    fetch.mockResolvedValueOnce(page([mail], 3))
    await store.fetchMails()
    mount(MailStream)
    fetch.mockRejectedValueOnce(new Error('offline'))
    await store.fetchMails(true)
    await nextTick()
    root.querySelector('.retry button').click()
    expect(fetch.mock.calls[2][0]).toBe(fetch.mock.calls[1][0])
    expect(fetch.mock.calls[2][0]).toContain('force_sync=true')
  })
})

describe('mobile compose', () => {
  const preset = { mailboxId: 17, recipient: 'reader@example.org', subject: 'Re: Meeting', body: 'Hello' }
  beforeEach(() => { store.capabilities.can_send = true })

  it('closes unchanged drafts without a prompt or a server write', async () => {
    const sheet = mount(ComposeSheet)
    store.openCompose({ ...preset, draftMailId: 21 })
    await nextTick()
    await sheet.closeCompose()
    expect(store.confirmState).toBeNull()
    expect(store.isComposeOpen).toBe(false)
    expect(fetch).not.toHaveBeenCalled()
  })

  it('guards Android back and the close button with the same discard prompt', async () => {
    const sheet = mount(ComposeSheet)
    store.openCompose(preset)
    await nextTick()
    input('textarea', 'Edited text')
    const closing = sheet.closeCompose()
    expect(store.confirmState.danger).toBe(true)
    store.confirmState.onCancel()
    await closing
    expect(store.isComposeOpen).toBe(true)
    expect(root.querySelector('textarea').value).toBe('Edited text')
    root.querySelector('.close').click()
    store.confirmState.onConfirm()
    await vi.waitFor(() => expect(store.isComposeOpen).toBe(false))
    expect(fetch).not.toHaveBeenCalled()
  })

  it('does not send from an unavailable mailbox or after permission is revoked', async () => {
    mount(ComposeSheet)
    store.openCompose({ ...preset, mailboxId: 999 })
    await nextTick()
    expect(root.querySelector('.send').disabled).toBe(true)
    store.capabilities.can_send = false
    store.domains[0].mailboxes.push({ id: 999, address: 'other@example.org' })
    await nextTick()
    expect(root.querySelector('.send').disabled).toBe(true)
    expect(fetch).not.toHaveBeenCalled()
  })

  it('blocks accidental double submission and back while sending', async () => {
    let finish
    const send = vi.spyOn(store, 'sendMail').mockImplementation(() => new Promise(resolve => { finish = resolve }))
    const sheet = mount(ComposeSheet)
    store.openCompose(preset)
    await nextTick()
    root.querySelector('.send').click()
    root.querySelector('.send').click()
    await sheet.closeCompose()
    expect(send).toHaveBeenCalledTimes(1)
    expect(store.isComposeOpen).toBe(true)
    finish({})
    await vi.waitFor(() => expect(store.isComposeOpen).toBe(false))
  })
})
