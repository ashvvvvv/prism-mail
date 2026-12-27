import { defineStore } from 'pinia'
import { copyText, formatExpiry } from '../utils/tempMailbox.js'
import {
  THEME_EDITIONS,
  getThemeMeta,
  normalizeColorMode,
  normalizeEdition,
  resolveThemeVariant
} from '../utils/themes.js'

let toastSeq = 1
let mailRequestSeq = 0
let schemeMediaBound = false

function formatApiDetail(detail, fallbackMsg = '请求失败') {
  if (typeof detail === 'string' && detail) return detail
  if (Array.isArray(detail) && detail.length > 0) return detail[0]?.msg || fallbackMsg
  return fallbackMsg
}

async function assertOkJson(res, fallbackMsg = '请求失败') {
  let data = null
  try {
    data = await res.json()
  } catch {}
  if (!res.ok) {
    throw new Error(formatApiDetail(data?.detail, fallbackMsg))
  }
  return data
}

function savedAppearance() {
  const uiEdition = normalizeEdition(localStorage.getItem('prism_ui_edition'))
  const colorMode = normalizeColorMode(localStorage.getItem('prism_color_mode'))
  return { uiEdition, colorMode, theme: resolveThemeVariant(uiEdition, colorMode) }
}

// Before /api/auth/me answers we stay conservative: only reading is assumed.
const DEFAULT_CAPABILITIES = {
  can_manage_users: false,
  can_manage_domains: false,
  can_create_permanent_mailbox: false,
  can_create_temp_mailbox: false,
  can_send: false,
  can_add_external: false
}
// Older single-user backends without /api/auth/me: the only user is the owner.
const LEGACY_CAPABILITIES = {
  can_manage_users: false,
  can_manage_domains: true,
  can_create_permanent_mailbox: true,
  can_create_temp_mailbox: false,
  can_send: true,
  can_add_external: true
}
let nowTimer = null

export const useMailStore = defineStore('mail', {
  state: () => ({
    ...savedAppearance(),
    user: null,
    branding: null,
    domains: [],
    selectedDomainId: null,
    selectedMailboxId: null,
    groupingMode: 'tags',
    groupedData: null,
    selectedLabelId: null,
    selectedSmartFilter: null,
    selectedGroupId: null,
    selectedRole: null,
    mailboxLabels: [],
    folders: [],
    selectedFolder: 'inbox',
    tags: [],
    selectedTag: null,

    mails: [],
    totalMails: 0,
    selectedMail: null,
    selectedMailDetail: null,
    isLoadingMails: false,
    mailRequest: 0,
    mailListKey: '',
    mailListError: null,
    isMailActionsOpen: false,
    isLoadingDetail: false,
    searchQuery: '',
    streamUnreadOnly: false,
    folderCounts: {},

    // Modals & Overlays
    isMobileNavOpen: false,
    isCommandOpen: false,
    isComposeOpen: false,
    composePreset: null,
    isDomainModalOpen: false,
    activeDomainDns: null,
    isExternalModalOpen: false,
    editingExternalMailbox: null,
    isSettingsOpen: false,

    // Identity, role capabilities & temp mailbox lifecycle
    authMe: null,
    authLoaded: false,
    capabilities: { ...DEFAULT_CAPABILITIES },
    tempGrants: [],
    tempUsage: { active_count: 0, quota: 0 },
    adminCap: null,
    isTempModalOpen: false,
    tempModalPreset: null,
    renewingMailboxId: null,
    nowTick: Date.now(),

    // Custom Toasts & Confirm Dialog
    isBulkOperating: false,
    toasts: [],
    confirmState: null
  }),

  getters: {
    themeMeta(state) {
      return getThemeMeta(state.theme)
    },

    isDarkTheme(state) {
      return getThemeMeta(state.theme).isDark
    },

    allMailboxes(state) {
      const list = []
      for (const d of state.domains) {
        if (d.mailboxes) {
          for (const m of d.mailboxes) {
            list.push({ ...m, domain_name: d.name })
          }
        }
      }
      return list
    },

    displayedMails(state) {
      if (!state.streamUnreadOnly) return state.mails
      return state.mails.filter(m => !m.is_read)
    },

    currentDomain(state) {
      return (state.selectedDomainId && state.domains.find(d => d.id === state.selectedDomainId)) || null
    },

    currentMailbox(state) {
      if (!state.selectedMailboxId) return null
      for (const d of state.domains) {
        const m = d.mailboxes?.find(item => item.id === state.selectedMailboxId)
        if (m) return { ...m, domain_name: d.name }
      }
      return null
    },

    isAdmin(state) {
      return Boolean(state.authMe?.is_admin)
    },

    canSend(state) {
      return Boolean(state.capabilities?.can_send)
    },

    canCreateTemp(state) {
      return Boolean(state.capabilities?.can_create_temp_mailbox) && state.tempGrants.length > 0
    },

    tempQuotaLeft(state) {
      const quota = Number(state.tempUsage?.quota) || 0
      const used = Number(state.tempUsage?.active_count) || 0
      return Math.max(0, quota - used)
    },

    identityLabel(state) {
      const me = state.authMe
      if (!me) return state.user?.display_name || state.user?.username || ''
      return me.display_name || me.username || ''
    },

    /** Whether the current user may delete this mailbox (members: only own temp + external). */
    canDeleteMailbox(state) {
      return (mb) => {
        if (!mb) return false
        if (state.capabilities?.can_create_permanent_mailbox) return true
        return Boolean(mb.is_temp || mb.is_external)
      }
    },

    hasActiveScope(state) {
      return Boolean(
        state.selectedMailboxId ||
        state.selectedSmartFilter ||
        (state.selectedLabelId !== null && state.selectedLabelId !== undefined) ||
        state.selectedGroupId ||
        state.selectedRole ||
        state.selectedDomainId ||
        state.selectedTag
      )
    },

    scopeLabel(state) {
      if (state.selectedMailboxId) {
        const mb = this.currentMailbox
        return mb ? mb.address : ''
      }
      if (state.selectedSmartFilter === 'unread') return '未读筛选'
      if (state.selectedSmartFilter === 'vip') return 'VIP'
      if (state.selectedLabelId !== null && state.selectedLabelId !== undefined) {
        if (state.selectedLabelId === 0) return '未分组'
        const g = state.groupedData?.groups?.find(
          item => item.label_id === state.selectedLabelId || item.group_id === state.selectedLabelId
        )
        return g ? g.name : ''
      }
      if (state.selectedGroupId) {
        const g = state.groupedData?.groups?.find(
          item => item.group_id === `group_${state.selectedGroupId}` || item.group_id === state.selectedGroupId
        )
        return g ? g.name : ''
      }
      if (state.selectedRole) return state.selectedRole
      if (state.selectedDomainId) {
        const d = this.currentDomain
        return d ? `@${d.name}` : ''
      }
      if (state.selectedTag) return `#${state.selectedTag}`
      return ''
    }
  },

  actions: {
    applyAppearance({ edition = this.uiEdition, colorMode = this.colorMode, syncServer = true, persistLocal = true } = {}) {
      const normEdition = normalizeEdition(edition)
      const normMode = normalizeColorMode(colorMode)
      const resolved = resolveThemeVariant(normEdition, normMode)
      const meta = getThemeMeta(resolved)
      this.uiEdition = normEdition
      this.colorMode = normMode
      this.theme = resolved
      if (persistLocal) {
        localStorage.setItem('prism_ui_edition', normEdition)
        localStorage.setItem('prism_color_mode', normMode)
      }
      localStorage.setItem('prism_v2_theme', resolved)
      document.documentElement.setAttribute('data-edition', normEdition)
      document.documentElement.setAttribute('data-theme', resolved)
      const themeColorMeta = document.querySelector('meta[name="theme-color"]')
      if (themeColorMeta) {
        themeColorMeta.setAttribute('content', meta.barColor)
      }
      if (syncServer) {
        fetch('/api/settings/ui', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            ui_edition: normEdition,
            color_mode: normMode,
            variant_edition: normEdition,
            variant: resolved
          })
        }).catch(() => {})
      }
    },

    applyColorMode(mode, { syncServer = true } = {}) {
      this.applyAppearance({ edition: this.uiEdition, colorMode: mode, syncServer })
    },

    setUiEdition(edition) {
      const normalized = normalizeEdition(edition)
      this.applyAppearance({ edition: normalized, colorMode: this.colorMode, syncServer: true })
      const label = THEME_EDITIONS.find((item) => item.id === normalized)?.name || normalized
      this.notify(`已切换为「${label}」主题`)
    },

    setColorMode(mode) {
      const normalized = normalizeColorMode(mode)
      this.applyColorMode(normalized)
      const msg =
        normalized === 'system'
          ? '外观已设为跟随系统'
          : normalized === 'dark'
            ? '已切换为深色外观'
            : '已切换为浅色外观'
      this.notify(msg)
    },

    toggleTheme() {
      const nextMode = this.isDarkTheme ? 'light' : 'dark'
      this.setColorMode(nextMode)
    },

    notify(message, type = 'info') {
      const id = toastSeq++
      this.toasts.push({ id, message, type })
      setTimeout(() => {
        this.toasts = this.toasts.filter(t => t.id !== id)
      }, 2800)
    },

    askConfirm({ title = '确认操作', message = '', confirmText = '确认', danger = false }) {
      return new Promise((resolve) => {
        this.confirmState = {
          title,
          message,
          confirmText,
          danger,
          onConfirm: () => {
            this.confirmState = null
            resolve(true)
          },
          onCancel: () => {
            this.confirmState = null
            resolve(false)
          }
        }
      })
    },

    async init() {
      this.applyAppearance({ edition: this.uiEdition, colorMode: this.colorMode, syncServer: false, persistLocal: false })
      if (!schemeMediaBound && typeof window !== 'undefined' && window.matchMedia) {
        schemeMediaBound = true
        const mql = window.matchMedia('(prefers-color-scheme: dark)')
        const onSchemeChange = () => {
          if (this.colorMode === 'system') {
            this.applyColorMode('system', { syncServer: false })
          }
        }
        if (mql.addEventListener) mql.addEventListener('change', onSchemeChange)
        else if (mql.addListener) mql.addListener(onSchemeChange)
      }
      if (!nowTimer && typeof window !== 'undefined') {
        nowTimer = window.setInterval(() => {
          this.nowTick = Date.now()
        }, 30000)
      }
      await Promise.all([
        this.refreshAuthMe(),
        this.fetchBranding(),
        this.fetchProfile(),
        this.fetchDomains(),
        this.fetchMailboxLabels(),
        this.fetchGroupedMailboxes(),
        this.fetchFolders(),
        this.fetchTags()
      ])
      await this.fetchMails()
      await this.fetchCounts()
      // Auto-select first mail on wide desktop if none selected
      if (!this.selectedMail && this.mails.length > 0 && window.innerWidth >= 1024) {
        // Select silently without marking unread mail read on initial boot!
        // Only load preview if it's already read, otherwise wait for user click.
        const firstRead = this.mails.find(m => m.is_read)
        if (firstRead) {
          this.selectMail(firstRead)
        }
      }
    },

    closeMail() {
      this.selectedMail = null
      this.selectedMailDetail = null
      this.isLoadingDetail = false
    },

    async refreshAuthMe() {
      try {
        const res = await fetch('/api/auth/me', { cache: 'no-store' })
        if (res.status === 404) {
          this.capabilities = { ...LEGACY_CAPABILITIES }
          return null
        }
        if (!res.ok) return null
        const me = await res.json()
        this.authMe = me
        this.capabilities = { ...DEFAULT_CAPABILITIES, ...(me.capabilities || {}) }
        this.tempGrants = Array.isArray(me.temp_grants) ? me.temp_grants.filter(g => g.allow_temp !== false) : []
        this.tempUsage = me.temp_usage || { active_count: 0, quota: 0 }
        this.adminCap = me.admin_cap || null
        // Adopt the server's preferred theme on first mobile launch without overwriting local picks.
        const hasLocalEdition = Boolean(localStorage.getItem('prism_ui_edition'))
        const hasLocalMode = Boolean(localStorage.getItem('prism_color_mode'))
        if (!hasLocalEdition || !hasLocalMode) {
          const nextEdition = !hasLocalEdition && me.ui_edition ? normalizeEdition(me.ui_edition) : this.uiEdition
          const serverMode = me.color_mode || me.variants?.color_mode
          const nextMode = !hasLocalMode && serverMode ? normalizeColorMode(serverMode) : this.colorMode
          if (nextEdition !== this.uiEdition || nextMode !== this.colorMode) {
            this.applyAppearance({ edition: nextEdition, colorMode: nextMode, syncServer: false, persistLocal: false })
          }
        }
        return me
      } catch {
        return null
      } finally {
        this.authLoaded = true
      }
    },

    openTempModal(preset = null) {
      if (!this.canCreateTemp) {
        this.notify('当前账户未开通临时邮箱权限', 'error')
        return
      }
      this.isMobileNavOpen = false
      this.tempModalPreset = preset
      this.isTempModalOpen = true
    },

    closeTempModal() {
      this.isTempModalOpen = false
      this.tempModalPreset = null
    },

    async createTempMailbox({ domain_id = null, prefix = '', name = '', ttl_hours = null } = {}) {
      const body = {}
      if (domain_id) body.domain_id = domain_id
      if (prefix && String(prefix).trim()) body.prefix = String(prefix).trim()
      if (name && String(name).trim()) body.name = String(name).trim()
      if (ttl_hours) body.ttl_hours = Number(ttl_hours)
      const res = await fetch('/api/temp-mailboxes', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
      })
      const data = await assertOkJson(res, '创建临时邮箱失败')
      await Promise.all([this.fetchDomains(), this.fetchGroupedMailboxes(), this.refreshAuthMe()])
      this.selectScope({ domainId: data.domain_id || null, mailboxId: data.id })
      return data
    },

    async renewTempMailbox(mailboxId, ttlHours = null) {
      if (!mailboxId || this.renewingMailboxId) return null
      this.renewingMailboxId = mailboxId
      try {
        const res = await fetch(`/api/mailboxes/${mailboxId}/renew`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(ttlHours ? { ttl_hours: Number(ttlHours) } : {})
        })
        const data = await assertOkJson(res, '续期失败')
        await Promise.all([this.fetchDomains(), this.fetchGroupedMailboxes()])
        this.nowTick = Date.now()
        this.notify(`已续期至 ${formatExpiry(data.expires_at)}`, 'success')
        return data
      } catch (err) {
        this.notify(err.message || '续期失败', 'error')
        throw err
      } finally {
        this.renewingMailboxId = null
      }
    },

    async copyAddress(address) {
      const ok = await copyText(address)
      this.notify(ok ? `已复制 ${address}` : '复制失败，请手动选择地址', ok ? 'success' : 'error')
      return ok
    },

    openCompose(preset = null) {
      if (!this.capabilities?.can_send) {
        this.notify('当前账户未开通发信权限', 'error')
        return
      }
      this.isMobileNavOpen = false
      this.composePreset = preset
      this.isComposeOpen = true
    },

    openExternalModal(mailbox = null) {
      if (!mailbox && !this.capabilities?.can_add_external) {
        this.notify('当前账户未开通外部邮箱接入权限', 'error')
        return
      }
      this.isMobileNavOpen = false
      this.editingExternalMailbox = mailbox
      this.isExternalModalOpen = true
    },

    async testExternalMailbox(payload) {
      const res = await fetch('/api/external-mailboxes/test', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      })
      return await assertOkJson(res, '连接测试失败')
    },

    async saveExternalMailbox(payload) {
      const res = await fetch('/api/external-mailboxes', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      })
      const data = await assertOkJson(res, '接入外部邮箱失败')
      await Promise.all([
        this.fetchDomains(),
        this.fetchGroupedMailboxes(),
        this.fetchMails(),
        this.fetchCounts()
      ])
      this.notify(data.message || `已接入 ${payload.address}`, 'success')
      return data
    },

    async syncExternalMailbox(mailboxId) {
      const res = await fetch(`/api/external-mailboxes/${mailboxId}/sync`, {
        method: 'POST'
      })
      let data = null
      try {
        data = await res.json()
      } catch {}
      const syncStatus = String(data?.sync_status || '')
      const isSyncError = !res.ok || data?.status === 'error' || syncStatus.startsWith('error')
      if (res.ok) {
        await Promise.all([
          this.fetchDomains(),
          this.fetchGroupedMailboxes(),
          this.fetchMails(),
          this.fetchCounts()
        ])
      }
      if (isSyncError) {
        const rawDetail =
          data?.detail ||
          data?.error ||
          (syncStatus.startsWith('error') ? syncStatus.replace(/^error:\s*/i, '') : '')
        throw new Error(formatApiDetail(rawDetail, '同步失败'))
      }
      return data
    },

    async fetchMailboxLabels() {
      try {
        const res = await fetch('/api/mailbox-labels', { cache: 'no-store' })
        if (!res.ok) return
        this.mailboxLabels = await res.json()
      } catch (e) {
        console.error('Failed to fetch mailbox labels', e)
      }
    },

    async createMailboxLabel(name, description = '', color = '#3b82f6') {
      try {
        const res = await fetch('/api/mailbox-labels', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name, description, color })
        })
        const data = await assertOkJson(res, '创建分组失败')
        await this.fetchMailboxLabels()
        await this.fetchGroupedMailboxes()
        this.notify(`已创建分组「${name}」`, 'success')
        return data
      } catch (err) {
        this.notify(err.message || '创建分组失败', 'error')
        throw err
      }
    },

    async deleteMailboxLabel(labelId) {
      try {
        const res = await fetch(`/api/mailbox-labels/${labelId}`, { method: 'DELETE' })
        await assertOkJson(res, '移除分组失败')
        if (Number(this.selectedLabelId) === Number(labelId)) {
          this.selectedLabelId = null
        }
        this.mailboxLabels = (this.mailboxLabels || []).filter(l => Number(l.id) !== Number(labelId))
        if (this.groupedData && Array.isArray(this.groupedData.groups)) {
          this.groupedData.groups = this.groupedData.groups.filter(
            g => Number(g.label_id) !== Number(labelId)
          )
        }
        await Promise.all([
          this.fetchMailboxLabels(),
          this.fetchGroupedMailboxes(),
          this.fetchDomains()
        ])
        await this.fetchMails()
        await this.fetchCounts()
        this.notify('分组已移除')
      } catch (err) {
        this.notify(err.message || '移除分组失败', 'error')
        throw err
      }
    },

    async reorderMailboxLabels(orderedLabelIds) {
      if (this.groupedData && Array.isArray(this.groupedData.groups)) {
        const groupMap = new Map()
        const unassignedGroups = []
        for (const g of this.groupedData.groups) {
          if (g.label_id && g.label_id !== 0) {
            groupMap.set(g.label_id, g)
          } else {
            unassignedGroups.push(g)
          }
        }
        const reordered = []
        for (const id of orderedLabelIds) {
          if (groupMap.has(id)) {
            reordered.push(groupMap.get(id))
            groupMap.delete(id)
          }
        }
        for (const leftover of groupMap.values()) {
          reordered.push(leftover)
        }
        this.groupedData.groups = [...reordered, ...unassignedGroups]
      }
      try {
        await fetch('/api/mailbox-labels/reorder', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ label_ids: orderedLabelIds })
        })
        await this.fetchMailboxLabels()
        await this.fetchGroupedMailboxes()
      } catch (e) {
        console.error('Failed to reorder mailbox labels', e)
      }
    },

    async reorderGroupMailboxes({ groupId, labelId = null, domainId = null, mailboxIds = [] }) {
      if (!Array.isArray(mailboxIds) || mailboxIds.length === 0) return
      const reorderList = (list) => {
        if (!Array.isArray(list)) return list
        const byId = new Map(list.map(item => [item.id, item]))
        const next = []
        for (const id of mailboxIds) {
          if (byId.has(id)) {
            next.push(byId.get(id))
            byId.delete(id)
          }
        }
        for (const rest of byId.values()) next.push(rest)
        return next
      }
      if (this.groupedData && Array.isArray(this.groupedData.groups)) {
        const target = this.groupedData.groups.find(g => g.group_id === groupId)
        if (target && Array.isArray(target.mailboxes)) {
          target.mailboxes = reorderList(target.mailboxes)
        }
      }
      if (domainId && Array.isArray(this.domains)) {
        const dom = this.domains.find(d => d.id === domainId)
        if (dom && Array.isArray(dom.mailboxes)) {
          dom.mailboxes = reorderList(dom.mailboxes)
        }
      }
      try {
        await fetch('/api/mailboxes/reorder', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            mailbox_ids: mailboxIds,
            label_id: labelId,
            domain_id: domainId
          })
        })
        await this.fetchGroupedMailboxes()
        if (domainId) await this.fetchDomains()
      } catch (e) {
        console.error('Failed to reorder mailboxes', e)
      }
    },

    async fetchGroupedMailboxes(mode = this.groupingMode) {
      this.groupingMode = mode
      try {
        const res = await fetch(`/api/mailboxes/grouped?mode=${mode}`, { cache: 'no-store' })
        if (!res.ok) return
        this.groupedData = await res.json()
      } catch (e) {
        console.error('Failed to fetch grouped mailboxes', e)
      }
    },

    async switchGroupingMode(mode) {
      this.groupingMode = mode
      await this.fetchGroupedMailboxes(mode)
      try {
        await fetch('/api/user/settings', {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ sidebar_grouping_mode: mode })
        })
      } catch {}
    },

    async updateMailboxMetadata(mailboxId, metadata) {
      try {
        const res = await fetch(`/api/mailboxes/${mailboxId}/metadata`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(metadata)
        })
        const data = await assertOkJson(res, '更新邮箱设置失败')
        await this.fetchGroupedMailboxes()
        await this.fetchDomains()
        return data
      } catch (err) {
        this.notify(err.message || '更新邮箱设置失败', 'error')
        throw err
      }
    },

    async fetchBranding() {
      try {
        const res = await fetch('/api/org/branding')
        if (!res.ok) return
        this.branding = await res.json()
      } catch {}
    },

    async fetchProfile() {
      try {
        const res = await fetch('/api/user/profile')
        if (!res.ok) return
        this.user = await res.json()
      } catch {}
    },

    async fetchDomains() {
      try {
        const res = await fetch('/api/domains')
        if (!res.ok) return
        this.domains = await res.json()
      } catch {}
    },

    async createDomain(name, description) {
      try {
        const res = await fetch('/api/domains', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name, description })
        })
        const data = await assertOkJson(res, '添加域名失败')
        await this.fetchDomains()
        await this.fetchGroupedMailboxes()
        this.notify(`域名 @${name} 已添加`, 'success')
        return data
      } catch (err) {
        this.notify(err.message || '添加域名失败', 'error')
        throw err
      }
    },

    async deleteDomain(domainId) {
      try {
        const res = await fetch(`/api/domains/${domainId}`, { method: 'DELETE' })
        await assertOkJson(res, '移除域名失败')
        if (this.selectedDomainId === domainId) {
          this.selectedDomainId = null
          this.selectedMailboxId = null
        }
        await this.fetchDomains()
        await this.fetchGroupedMailboxes()
        await this.fetchMails()
        await this.fetchCounts()
        this.notify('域名已移除')
      } catch (err) {
        this.notify(err.message || '移除域名失败', 'error')
        throw err
      }
    },

    async createMailbox(domainId, prefix, name) {
      try {
        const res = await fetch(`/api/domains/${domainId}/mailboxes`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ prefix, name })
        })
        const data = await assertOkJson(res, '开通邮箱失败')
        await this.fetchDomains()
        await this.fetchGroupedMailboxes()
        this.notify('邮箱已开通', 'success')
        return data
      } catch (err) {
        this.notify(err.message || '开通邮箱失败', 'error')
        throw err
      }
    },

    async deleteMailbox(mailboxId) {
      try {
        const res = await fetch(`/api/mailboxes/${mailboxId}`, { method: 'DELETE' })
        await assertOkJson(res, '删除邮箱失败')
        if (this.selectedMailboxId === mailboxId) {
          this.selectedMailboxId = null
        }
        await this.fetchDomains()
        await this.fetchGroupedMailboxes()
        await this.fetchMails()
        await this.fetchCounts()
        await this.refreshAuthMe()
        this.notify('邮箱已删除')
      } catch (err) {
        this.notify(err.message || '删除邮箱失败', 'error')
        throw err
      }
    },

    async fetchFolders() {
      try {
        const res = await fetch('/api/folders')
        this.folders = await res.json()
      } catch {}
    },

    async fetchTags() {
      try {
        const res = await fetch('/api/tags')
        this.tags = await res.json()
      } catch {}
    },

    appendScopeParams(params) {
      if (this.selectedMailboxId) {
        params.append('mailbox_id', this.selectedMailboxId)
      } else if (this.selectedLabelId !== null && this.selectedLabelId !== undefined) {
        params.append('label_id', this.selectedLabelId)
      } else if (this.selectedSmartFilter) {
        params.append('smart_filter', this.selectedSmartFilter)
      } else if (this.selectedGroupId) {
        params.append('group_id', this.selectedGroupId)
      } else if (this.selectedDomainId) {
        params.append('domain_id', this.selectedDomainId)
      } else if (this.selectedRole) {
        params.append('role', this.selectedRole)
      }
      if (this.selectedTag) {
        params.append('tag', this.selectedTag)
      }
    },

    async fetchCounts() {
      try {
        const params = new URLSearchParams()
        this.appendScopeParams(params)
        const res = await fetch(`/api/mails/counts?${params.toString()}`)
        this.folderCounts = await res.json()
      } catch {}
    },

    selectFolder(folderId) {
      this.isMobileNavOpen = false
      this.isMailActionsOpen = false
      if (window.innerWidth < 1024) this.closeMail()
      if (this.selectedFolder === folderId && folderId === 'inbox' && this.hasActiveScope) {
        return this.selectScope()
      }
      this.selectedFolder = folderId
      return this.fetchMails()
    },

    async fetchMails(forceSync = false, append = false) {
      if (append && (this.isLoadingMails || this.mails.length >= this.totalMails)) return
      const params = new URLSearchParams({ folder: this.selectedFolder })
      this.appendScopeParams(params)
      if (this.searchQuery) params.set('search', this.searchQuery)
      const key = params.toString()
      if (key !== this.mailListKey) {
        this.closeMail()
        this.mails = []
        this.totalMails = 0
        this.mailListKey = key
        append = false
        this.isMailActionsOpen = false
      }
      // A slow previous folder/search response must never replace the visible scope.
      const request = ++mailRequestSeq
      this.mailRequest = request
      this.mailListError = null
      this.isLoadingMails = true
      try {
        params.set('limit', '100')
        params.set('offset', append ? String(this.mails.length) : '0')
        if (forceSync === true) params.set('force_sync', 'true')
        const res = await fetch(`/api/mails?${params.toString()}`)
        const data = await assertOkJson(res, '邮件加载失败')
        if (request !== this.mailRequest) return
        const page = data.items || []
        if (append) {
          const seen = new Set(this.mails.map(m => m.id))
          for (const mail of page) {
            if (seen.has(mail.id)) continue
            this.mails.push(mail)
            seen.add(mail.id)
          }
        } else {
          this.mails = page
        }
        this.totalMails = data.total || 0

        if (this.selectedMail) {
          const updated = this.mails.find(m => m.id === this.selectedMail.id)
          if (updated) {
            this.selectedMail = updated
          } else if (this.totalMails <= this.mails.length) {
            this.selectedMail = null
            this.selectedMailDetail = null
          }
        }
        if (forceSync === true) {
          this.notify('收件箱已同步', 'success')
        }
      } catch (e) {
        if (request === this.mailRequest) this.mailListError = { forceSync, append }
      } finally {
        if (request === this.mailRequest) this.isLoadingMails = false
      }
    },

    async selectMail(mail) {
      if (!mail) return
      this.isMobileNavOpen = false
      const wasUnread = !mail.is_read
      this.selectedMail = mail
      if (!this.selectedMailDetail || this.selectedMailDetail.id !== mail.id) {
        this.selectedMailDetail = null
      }
      this.isLoadingDetail = true
      try {
        const res = await fetch(`/api/mails/${mail.id}`)
        if (!res.ok) return
        const detail = await res.json()
        if (this.selectedMail?.id === mail.id) {
          this.selectedMailDetail = detail
        }
        mail.is_read = true
        if (wasUnread) {
          this.fetchCounts()
          this.fetchGroupedMailboxes()
          this.fetchDomains()
        }
      } catch (e) {
        console.error('Failed to get mail detail', e)
      } finally {
        if (this.selectedMail?.id === mail.id) {
          this.isLoadingDetail = false
        }
      }
    },

    selectAdjacentMail(delta) {
      const list = this.displayedMails
      if (!list.length) return
      if (!this.selectedMail) {
        this.selectMail(list[0])
        return
      }
      const idx = list.findIndex(m => m.id === this.selectedMail.id)
      const nextIdx = Math.min(Math.max(0, idx + delta), list.length - 1)
      if (list[nextIdx] && list[nextIdx].id !== this.selectedMail.id) {
        this.selectMail(list[nextIdx])
      }
    },

    selectScope(scope = null, mailboxId = null) {
      this.isMobileNavOpen = false
      if (typeof window !== 'undefined' && window.innerWidth < 1024) {
        this.closeMail()
      }
      if (typeof scope === 'object' && scope !== null) {
        this.selectedDomainId = scope.domainId ?? null
        this.selectedMailboxId = scope.mailboxId ?? null
        this.selectedLabelId = scope.labelId ?? null
        this.selectedSmartFilter = scope.smartFilter ?? null
        this.selectedGroupId = scope.groupId ?? null
        this.selectedRole = scope.role ?? null
        this.selectedTag = scope.tag ?? null
      } else {
        this.selectedDomainId = scope
        this.selectedMailboxId = mailboxId
        this.selectedLabelId = null
        this.selectedSmartFilter = null
        this.selectedGroupId = null
        this.selectedRole = null
        this.selectedTag = null
      }
      this.fetchMails()
      this.fetchCounts()
    },

    async sendMail(payload) {
      const res = await fetch('/api/mails', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      })
      const data = await assertOkJson(res, '发送失败')
      await this.fetchMails()
      await this.fetchCounts()
      this.notify('邮件已发出', 'success')
      return data
    },

    async updateMailStatus(mailId, updates) {
      try {
        const res = await fetch(`/api/mails/${mailId}`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(updates)
        })
        await assertOkJson(res, '更新邮件状态失败')
        const inList = this.mails.find(m => m.id === mailId)
        if (inList) Object.assign(inList, updates)
        if (this.selectedMail && this.selectedMail.id === mailId) {
          Object.assign(this.selectedMail, updates)
          if (this.selectedMailDetail) {
            Object.assign(this.selectedMailDetail, updates)
          }
        }
        this.fetchCounts()
      } catch (err) {
        this.notify(err.message || '更新邮件状态失败', 'error')
        throw err
      }
    },

    async deleteMail(mailId) {
      try {
        const idx = this.mails.findIndex(m => m.id === mailId)
        const res = await fetch(`/api/mails/${mailId}`, { method: 'DELETE' })
        await assertOkJson(res, '删除邮件失败')
        this.mails = this.mails.filter(m => m.id !== mailId)
        this.totalMails = Math.max(0, this.totalMails - 1)
        if (this.selectedMail && this.selectedMail.id === mailId) {
          const nextMail = this.mails[idx] || this.mails[idx - 1] || null
          if (nextMail && (typeof window === 'undefined' || window.innerWidth >= 1024)) {
            this.selectMail(nextMail)
          } else {
            this.closeMail()
          }
        }
        this.fetchCounts()
        this.fetchGroupedMailboxes()
        this.notify('已移至废纸篓')
      } catch (err) {
        this.notify(err.message || '删除邮件失败', 'error')
        throw err
      }
    },

    buildBulkScopePayload(extra = {}) {
      const payload = {
        folder: this.selectedFolder || 'inbox',
        unread_only: Boolean(this.streamUnreadOnly),
        ...extra
      }
      if (this.selectedMailboxId) {
        payload.mailbox_id = this.selectedMailboxId
      } else if (this.selectedLabelId !== null && this.selectedLabelId !== undefined) {
        payload.label_id = this.selectedLabelId
      } else if (this.selectedSmartFilter) {
        payload.smart_filter = this.selectedSmartFilter
      } else if (this.selectedGroupId) {
        payload.group_id = this.selectedGroupId
      } else if (this.selectedDomainId) {
        payload.domain_id = this.selectedDomainId
      } else if (this.selectedRole) {
        payload.role = this.selectedRole
      }
      if (this.selectedTag) {
        payload.tag = this.selectedTag
      }
      if (this.searchQuery && this.searchQuery.trim()) {
        payload.search = this.searchQuery.trim()
      }
      return payload
    },

    async markScopeRead() {
      if (this.isBulkOperating) return
      this.isBulkOperating = true
      try {
        const res = await fetch('/api/mails/bulk-read', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(this.buildBulkScopePayload())
        })
        const data = await assertOkJson(res, '一键已读失败')
        const updated = Number(data.updated_count || 0)
        this.mails.forEach(m => {
          m.is_read = true
        })
        if (this.selectedMail) this.selectedMail.is_read = true
        if (this.selectedMailDetail) this.selectedMailDetail.is_read = true
        await Promise.all([
          this.fetchCounts(),
          this.fetchGroupedMailboxes(),
          this.fetchDomains(),
          ...(this.streamUnreadOnly || this.selectedSmartFilter === 'unread' ? [this.fetchMails()] : [])
        ])
        this.notify(updated > 0 ? `已将 ${updated} 封邮件标为已读` : '当前范围已全部已读', 'success')
        return data
      } catch (err) {
        this.notify(err.message || '一键已读失败', 'error')
        throw err
      } finally {
        this.isBulkOperating = false
      }
    },

    async deleteScopeMails({ permanent = false } = {}) {
      if (this.isBulkOperating) return
      this.isBulkOperating = true
      try {
        const res = await fetch('/api/mails/bulk-delete', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(this.buildBulkScopePayload({ permanent }))
        })
        const data = await assertOkJson(res, '一键删除失败')
        const deleted = Number(data.deleted_count || 0)
        this.closeMail()
        await Promise.all([
          this.fetchMails(),
          this.fetchCounts(),
          this.fetchGroupedMailboxes(),
          this.fetchDomains()
        ])
        if (deleted === 0) {
          this.notify('当前范围没有可删除的邮件')
        } else if (data.permanent) {
          this.notify(`已永久清空 ${deleted} 封邮件`, 'success')
        } else {
          this.notify(`已将 ${deleted} 封邮件移入废纸篓`, 'success')
        }
        return data
      } catch (err) {
        this.notify(err.message || '一键删除失败', 'error')
        throw err
      } finally {
        this.isBulkOperating = false
      }
    }
  }
})
