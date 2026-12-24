// Temp mailbox lifecycle helpers shared by sidebar badges, context strip and create sheet.

const HOUR = 3600 * 1000
const DAY = 24 * HOUR

export function parseServerTime(iso) {
  if (!iso) return null
  const s = String(iso)
  const withZone = /[zZ]|[+-]\d\d:?\d\d$/.test(s) ? s : `${s}Z`
  const t = Date.parse(withZone)
  return Number.isFinite(t) ? t : null
}

/**
 * Compact remaining-time descriptor for a temp mailbox.
 * Returns null for non-temp / no-expiry mailboxes.
 *   { text: '6天' | '4小时' | '32分' | '已到期', urgent: <24h, expired, ms }
 */
export function remainingInfo(expiresAt, now = Date.now()) {
  const t = parseServerTime(expiresAt)
  if (t === null) return null
  const ms = t - now
  if (ms <= 0) return { text: '已到期', urgent: true, expired: true, ms: 0 }
  let text
  if (ms >= DAY) text = `${Math.floor(ms / DAY)}天`
  else if (ms >= HOUR) text = `${Math.floor(ms / HOUR)}小时`
  else text = `${Math.max(1, Math.floor(ms / 60000))}分`
  return { text, urgent: ms < DAY, expired: false, ms }
}

/** Long-form remaining description, e.g. "还剩 6 天 4 小时" */
export function remainingLong(expiresAt, now = Date.now()) {
  const t = parseServerTime(expiresAt)
  if (t === null) return ''
  const ms = t - now
  if (ms <= 0) return '已到期，等待回收'
  const d = Math.floor(ms / DAY)
  const h = Math.floor((ms % DAY) / HOUR)
  const m = Math.floor((ms % HOUR) / 60000)
  if (d > 0) return h > 0 ? `还剩 ${d} 天 ${h} 小时` : `还剩 ${d} 天`
  if (h > 0) return m > 0 ? `还剩 ${h} 小时 ${m} 分` : `还剩 ${h} 小时`
  return `还剩 ${Math.max(1, m)} 分钟`
}

function pad(n) {
  return String(n).padStart(2, '0')
}

/** Local absolute expiry, e.g. "12月25日 周五 14:30" (+ year when not current). */
export function formatExpiry(iso, { withYear = false } = {}) {
  const t = parseServerTime(iso)
  if (t === null) return ''
  const d = new Date(t)
  const week = ['日', '一', '二', '三', '四', '五', '六'][d.getDay()]
  const sameYear = d.getFullYear() === new Date().getFullYear()
  const datePart = `${d.getMonth() + 1}月${d.getDate()}日`
  const yearPart = withYear || !sameYear ? `${d.getFullYear()}年` : ''
  return `${yearPart}${datePart} 周${week} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

/** Expiry timestamp `hours` from now, formatted for previews. */
export function formatExpiryFromNow(hours, now = Date.now()) {
  const h = Number(hours)
  if (!Number.isFinite(h) || h <= 0) return ''
  return formatExpiry(new Date(now + h * HOUR).toISOString())
}

export function formatTtl(hours) {
  const h = Number(hours) || 0
  if (h >= 24 && h % 24 === 0) return `${h / 24} 天`
  return `${h} 小时`
}

const BASE_PRESETS = [
  { hours: 24, label: '24 小时' },
  { hours: 168, label: '7 天' },
  { hours: 720, label: '30 天' }
]

/** TTL quick choices filtered by `max_temp_ttl_hours`; when few survive, the max itself is offered. */
export function ttlPresets(maxHours = 720) {
  const max = Math.max(1, Number(maxHours) || 720)
  const list = BASE_PRESETS.filter(p => p.hours <= max)
  if (list.length < 3 && !list.some(p => p.hours === max)) {
    list.push({ hours: max, label: formatTtl(max) })
  }
  return list
}

export function defaultTtl(adminCap) {
  const max = Number(adminCap?.max_temp_ttl_hours) || 720
  const def = Number(adminCap?.default_temp_ttl_hours) || 168
  return Math.min(def, max)
}

/** Normalise a user tag the same way the backend does for namespaced_custom. */
export function normalizeTag(raw) {
  return String(raw || '')
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, '-')
    .replace(/-{2,}/g, '-')
    .replace(/^[-_]+|[-_]+$/g, '')
    .slice(0, 20)
}

/**
 * Address preview pieces for a grant.
 *   random_only       → { head: 't-', mask: '••••••••••', domain }
 *   namespaced_custom → { head: 'ns-tag-', mask: '••••', domain } (tag empty → 'ns-', 8 mask)
 */
export function addressPreview(grant, tag = '') {
  if (!grant) return { head: '', mask: '', domain: '', mode: 'random_only' }
  const domain = grant.domain_name || ''
  if (grant.prefix_mode === 'namespaced_custom') {
    const ns = grant.namespace || 'me'
    const clean = normalizeTag(tag)
    if (clean) return { head: `${ns}-${clean}-`, mask: '••••', domain, mode: grant.prefix_mode, tag: clean }
    return { head: `${ns}-`, mask: '••••••••', domain, mode: grant.prefix_mode, tag: '' }
  }
  return { head: 't-', mask: '••••••••••', domain, mode: 'random_only', tag: '' }
}

export async function copyText(text) {
  if (!text) return false
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text)
      return true
    }
  } catch {}
  try {
    const ta = document.createElement('textarea')
    ta.value = text
    ta.setAttribute('readonly', '')
    ta.style.position = 'fixed'
    ta.style.opacity = '0'
    document.body.appendChild(ta)
    ta.select()
    const ok = document.execCommand('copy')
    document.body.removeChild(ta)
    return ok
  } catch {
    return false
  }
}
